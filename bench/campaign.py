"""Generate selected outputs in fixed blocks with per-job resumable checkpoints."""

import argparse
import hashlib
import itertools
import json
import os
import platform
import random
import subprocess
import time
from pathlib import Path

from freerun.ledger import digest

from .runner import ARMS, BUDGETS, job

BASE = Path(__file__).resolve().parent
REV = "a5e3ebefb17393649549ff855551e4fd74bccadc"
TIERS = ("medium", "large", "qwen")
ROUTES = ("native", "adaptive", "retry", "branch", "prefix", "salvage")


def read(p):
    return json.loads(Path(p).read_bytes())


def hashfile(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fingerprint():
    files = [
        BASE / (name + ".py")
        for name in (
            "__init__",
            "model",
            "domain",
            "runner",
            "campaign",
            "upstream",
            "freehand_run",
            "score_qwen",
        )
    ]
    files += [
        BASE.parent / "src" / "freerun" / (name + ".py")
        for name in ("__init__", "core", "ledger")
    ]
    files.append(BASE / "greedy.cpp")
    return {str(p.relative_to(BASE.parent)): hashfile(p) for p in sorted(files)}


def write_record(file, record):
    raw = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
    with file.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def key(t, tier, arm, seed, cap):
    return f"{t['id']}.{tier}.{arm}.{seed}.{cap}"


def plan(tasks, arms, seeds, tiers=TIERS):
    combos = list(itertools.product(tasks, tiers, arms, seeds, BUDGETS))
    random.Random(8037).shuffle(combos)
    return combos


def expected_lock():
    data = BASE / "data"
    return {
        "code": fingerprint(),
        "tasks": read(data / "commitments.json")["tasks"],
        "commitments": hashfile(data / "commitments.json"),
        "selector": read(data / "selector.json"),
        "freehand": REV,
        "protocol": hashfile(BASE.parent / "docs" / "protocol.md"),
        "weights": {k: hashfile(data / f"{k}.json") for k in TIERS[:2]},
        "arms": list(ARMS),
        "budgets": list(BUDGETS),
        "seeds": [31, 53, 89],
        "tiers": list(TIERS),
    }


def validate_protocol(meta):
    pinned = read(BASE / "data" / "freeze.json")
    if expected_lock() != pinned:
        raise RuntimeError("frozen sources changed")
    for field in ("code", "freehand", "tasks", "selector", "arms", "budgets", "seeds"):
        if meta[field] != pinned[field]:
            raise RuntimeError(f"frozen {field} changed")
    for tier, value in meta["weights"].items():
        expected = (
            read(BASE / "data" / "qwen-pin.json")["sha256"]
            if tier == "qwen"
            else pinned["weights"][tier]
        )
        if value != expected:
            raise RuntimeError(f"frozen weight changed for {tier}")


def bind(out, meta):
    # All shards in the directory must use exactly the same inputs and partition.
    manifest = out / "contract.json"
    if not manifest.exists():
        if any(out.iterdir()):
            raise RuntimeError("unbound files in output directory")
        write_record(manifest, meta)
    if read(manifest) != meta:
        raise RuntimeError("job contract changed")
    return digest(meta)


def check_record(row, name, contract):
    if row.get("contract") != contract:
        raise RuntimeError("row contract changed")
    actual = key({"id": row["task"]}, row["tier"], row["arm"], row["seed"], row["cap"])
    if actual != name or row["seal"] != digest(
        {k: v for k, v in row.items() if k != "seal"}
    ):
        raise RuntimeError("wrong or damaged existing row")


def main():
    from freehand.runtime import agent

    p = argparse.ArgumentParser()
    p.add_argument("tasks", type=Path)
    p.add_argument("out", type=Path)
    kind = p.add_mutually_exclusive_group()
    kind.add_argument("--dev", action="store_true")
    kind.add_argument(
        "--replica", action="store_true", help="custom public tasks, no sealed claims"
    )
    p.add_argument("--part", type=int, default=0)
    p.add_argument("--parts", type=int, default=1)
    p.add_argument("--limit", type=int)
    p.add_argument("--selector", type=Path, default=BASE / "data" / "selector.json")
    p.add_argument("--tier", action="append", choices=TIERS)
    args = p.parse_args()
    tiers = tuple(args.tier or (TIERS[:2] if args.dev else TIERS))
    if len(set(tiers)) != len(tiers):
        p.error("duplicate tier")
    if not 0 <= args.part < args.parts:
        p.error("invalid shard")
    up = Path(agent.__file__).resolve().parents[1]
    rev = subprocess.check_output(
        ["git", "-C", up, "rev-parse", "HEAD"], text=True
    ).strip()
    if rev != REV or subprocess.call(
        ["git", "-C", up, "diff", "--quiet", "HEAD", "--", "."]
    ):
        raise RuntimeError("expected clean pinned Freehand")
    tasks = read(args.tasks)
    if len({t["id"] for t in tasks}) != len(tasks) or any(
        not t["id"].replace("-", "").isalnum() or len(t["slots"]) != 4 for t in tasks
    ):
        raise ValueError("invalid or duplicate task")
    arms = ROUTES if args.dev else ARMS
    seeds = [17] if args.dev else [31, 53, 89]
    weights = {tier: read(BASE / "data" / f"{tier}.json") for tier in tiers}
    if "qwen" in weights:
        weights["qwen"]["scorer"] = "qwen3"
    selector = None if args.dev else read(args.selector)
    jobs = plan(tasks, arms, seeds, tiers)[args.part :: args.parts][: args.limit]
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    meta = {
        "code": fingerprint(),
        "python": platform.python_version(),
        "freehand": rev,
        "tasks": hashfile(args.tasks),
        "weights": {tier: hashfile(BASE / "data" / f"{tier}.json") for tier in tiers},
        "seeds": seeds,
        "arms": list(arms),
        "selector": selector,
        "budgets": list(BUDGETS),
        "shards": args.parts,
        "limit": args.limit,
    }
    meta["stage"] = (
        "development" if args.dev else ("replica" if args.replica else "heldout")
    )
    if meta["stage"] == "heldout":
        validate_protocol(meta)
    contract = bind(out, meta)
    print("jobs", len(jobs), flush=True)
    print("start_ns", time.time_ns(), flush=True)
    t0 = time.perf_counter()
    for i, (task, tier, arm, seed, cap) in enumerate(jobs):
        name = key(task, tier, arm, seed, cap)
        rec = out / (name + ".json")
        if rec.exists():
            row = read(rec)
            check_record(row, name, contract)
            continue
        path = out / name
        if path.exists():
            raise RuntimeError(
                f"incomplete job {name}, inspect partial work before retry"
            )
        row = job(path, task, tier, weights[tier], arm, seed, cap, selector)
        row["contract"] = contract
        row["seal"] = digest(row)
        write_record(rec, row)
        if i % 10 == 0 or i == len(jobs) - 1:
            print(
                i + 1,
                len(jobs),
                name,
                row["spent"],
                round(time.perf_counter() - t0, 3),
                flush=True,
            )

    print("end_ns", time.time_ns(), flush=True)


if __name__ == "__main__":
    main()
