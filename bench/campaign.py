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

from .freehand_run import REV
from .runner import ARMS, BUDGETS, job

BASE = Path(__file__).resolve().parent
TIERS = ("medium", "large")
ROUTES = ("native", "adaptive", "retry", "branch", "prefix", "salvage")


def read(p):
    return json.loads(Path(p).read_bytes())


def hashfile(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fingerprint():
    files = [*BASE.glob("*.py"), *(BASE.parent / "src" / "freerun").glob("*.py")]
    return {str(p.relative_to(BASE.parent)): hashfile(p) for p in sorted(files)}


def write_record(file, record):
    raw = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
    with file.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def key(t, tier, arm, seed, cap):
    return f"{t['id']}.{tier}.{arm}.{seed}.{cap}"


def plan(tasks, arms, seeds):
    combos = list(itertools.product(tasks, TIERS, arms, seeds, BUDGETS))
    random.Random(8037).shuffle(combos)
    return combos


def main():
    from freehand.runtime import agent

    p = argparse.ArgumentParser()
    p.add_argument("tasks", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--dev", action="store_true")
    p.add_argument("--part", type=int, default=0)
    p.add_argument("--parts", type=int, default=1)
    p.add_argument("--limit", type=int)
    p.add_argument("--selector", type=Path, default=BASE / "data" / "selector.json")
    args = p.parse_args()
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
    arms = ROUTES if args.dev else ARMS
    seeds = [17] if args.dev else [31, 53, 89]
    weights = {tier: read(BASE / "data" / f"{tier}.json") for tier in TIERS}
    selector = None if args.dev else read(args.selector)
    jobs = plan(tasks, arms, seeds)[args.part :: args.parts][: args.limit]
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    meta = {
        "code": fingerprint(),
        "python": platform.python_version(),
        "freehand": rev,
        "tasks": hashfile(args.tasks),
        "weights": {tier: hashfile(BASE / "data" / f"{tier}.json") for tier in TIERS},
        "seeds": seeds,
        "arms": list(arms),
        "selector": selector,
        "budgets": list(BUDGETS),
        "shards": args.parts,
        "limit": args.limit,
    }
    manifest = out / f"manifest-{args.part}.json"
    if manifest.exists():
        if read(manifest) != meta:
            raise RuntimeError("job contract changed")
    else:
        write_record(manifest, meta)
    print("jobs", len(jobs), flush=True)
    t0 = time.perf_counter()
    for i, (task, tier, arm, seed, cap) in enumerate(jobs):
        name = key(task, tier, arm, seed, cap)
        rec = out / (name + ".json")
        if rec.exists():
            row = read(rec)
            if (row["task"], row["tier"], row["arm"], row["seed"], row["cap"]) != (
                task["id"],
                tier,
                arm,
                seed,
                cap,
            ):
                raise RuntimeError("wrong existing row")
            continue
        path = out / name
        if path.exists():
            raise RuntimeError(
                f"incomplete job {name}, inspect partial work before retry"
            )
        row = job(path, task, tier, weights[tier], arm, seed, cap, selector)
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


if __name__ == "__main__":
    main()
