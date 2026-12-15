"""Recheck source commitments, terminal selection, charges and sweep counterfactuals."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path

from bench.campaign import (
    BASE,
    TIERS,
    check_record,
    hashfile,
    key,
    plan,
    read,
    validate_protocol,
)
from bench.runner import ARMS, COMPILER, build, verify
from freerun.ledger import digest, encode


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def artifact_oracle(tasks):
    hashes = {name: digest(task) for name, task in tasks.items()}
    contract = COMPILER.spec()

    @cache
    def run(task, i, code):
        src = {"task": tasks[task]}
        args = {"slot": i, "code": code}
        value = build(src, args, {})
        if not verify(src, args, {}, value):
            return None
        return digest(
            {
                "tool": "compile",
                "contract": contract,
                "args": args,
                "value": value,
                "dependencies": {"task": hashes[task]},
                "parents": {},
            }
        )

    return run


def audit_attempt(run, name, program, arm):
    """Replay a compact trace independently of SQLite. An import must come from a failed branch."""
    active = "main"
    branches = {"main": {}}
    failed = set()
    checks = {}
    saved = {}
    pending = None
    validation = None
    stopped = False
    spent = turns = 0
    proposals = []
    charged = Counter()
    for kind, branch, fee, detail in run["log"]:
        need(not stopped and branch == active, "wrong branch or event after finish")
        need(type(fee) is int and fee >= 0, "invalid charge")
        spent += fee
        charged[branch] += fee
        if pending is not None:
            need(kind in ("verified", "rejected"), "missing dispatch outcome")
        if validation is not None:
            need(kind in ("reuse", "finish"), "missing validation outcome")
        if kind == "checkpoint":
            need(fee == 1 and detail not in checks, "invalid checkpoint")
            checks[detail] = branches[active].copy()
        elif kind == "fork":
            point, child = detail
            need(fee == 1 and point in checks and child not in branches, "invalid fork")
            branches[child] = checks[point].copy()
            active = child
            proposals.append([])
        elif kind == "dispatch":
            i, code = detail
            need(fee == 4 and i not in branches[active], "incorrect build")
            pending = (i, code, program(name, i, code))
        elif kind in ("verified", "rejected"):
            need(fee == 0 and pending is not None, "unexpected response")
            i, code, aid = pending
            if aid is not None:
                need(kind == "verified" and aid == detail, "wrong receipt")
                branches[active][i] = code
                saved[aid] = (i, code, active)
            else:
                need(
                    kind == "rejected" and detail == "verification failed",
                    "spurious rejection",
                )
            if active != "main":
                proposals[-1].append((i, code, aid is not None))
            pending = None
        elif kind == "validation":
            need(fee == detail + 1 and 1 <= detail <= 4, "incorrect validation tariff")
            validation = detail
        elif kind == "reuse":
            label, aid = detail
            i, code, origin = saved[aid]
            need(
                fee == 0 and validation == 1 and label == f"f{i}" and origin in failed,
                "unverified transfer",
            )
            need(
                i not in branches[active] and program(name, i, code) == aid,
                "invalid import",
            )
            branches[active][i] = code
            proposals[-1].append((i, code, True))
            validation = None
        elif kind == "fail":
            need(fee == 1 and active != "main", "bad failure debit")
            failed.add(active)
            active = "main"
        elif kind == "finish":
            need(
                fee == int(not detail) and (validation or 0) == len(detail),
                "wrong export charge",
            )
            export = {int(label[1:]) for label in detail}
            need(
                len(export) == len(detail) and export <= branches[active].keys(),
                "unbound selection",
            )
            selected = [
                branches[active].get(i) if i in export else None for i in range(4)
            ]
            need(selected == run["selected"], "export and selection differ")
            validation = None
            stopped = True
        else:
            raise ValueError(f"unexpected event {kind}")
        turns += int(
            kind in {"dispatch", "checkpoint", "fork", "fail", "reuse", "finish"}
        )
    need(pending is None and validation is None, "unresolved call")
    if not stopped:
        need(
            run["terminal"] in ("expired", "failed") and run["selected"] == [None] * 4,
            "nonterminal trace",
        )
    else:
        need(run["terminal"] == "finished", "status mismatch")
    need(
        spent == run["spent"] <= run["cap"] and turns == run["turns"], "budget mismatch"
    )
    need(len(run["head"]) == 64, "missing local chain head")
    if arm in ("freehand", "repeated"):
        upstream = run["freehand"]
        need(
            upstream
            == {
                "turns": turns,
                "model_calls": turns,
                "status": "done",
                "tools": turns - 1,
            },
            "upstream accounting mismatch",
        )
    else:
        need(run["freehand"] is None, "unexpected upstream billing")
    return proposals


def reprice(proposals, cap, price):
    """Admission for the same sweeps with checked import priced at 2, 3 or 4."""
    used = 1  # base checkpoint
    solved = {}
    n = 0
    for sweep in proposals:
        bill = 1 + 4 * (4 - len(solved)) + price * len(solved)
        if used + bill + 5 > cap:
            break
        need([i for i, _, _ in sweep] == list(range(4)), "incomplete sweep")
        n += 1
        used += bill
        for i, code, ok in sweep:
            if i in solved:
                need(ok and solved[i] == code, "proposal changed after acceptance")
            if ok:
                solved[i] = code
        if len(solved) == 4:
            return n, used + 5, [solved[i] for i in range(4)]
        used += 1
    need(
        used + 1 + 4 * (4 - len(solved)) + price * len(solved) + 5 > cap,
        "missing affordable sweep",
    )
    return n, used + 1, [None] * 4


def audit_block(rows, program, selector):
    need(set(rows) == set(ARMS), "incomplete block")
    proposals = {}
    for arm, row in rows.items():
        runs = row["attempts"]
        n = 2 if arm == "repeated" else 1
        need(
            len(runs) == n and sum(r["cap"] for r in runs) == row["cap"],
            "inconsistent cap",
        )
        need(row["spent"] == sum(r["spent"] for r in runs), "discarded cost")
        need(
            row["human"] == row["fees_usd"] == 0 and row["elapsed_ns"] > 0,
            "intervention or clock mismatch",
        )
        for r in runs:
            need(r["cap"] == row["cap"] // n, "unequal split")
            need(
                r["route"]
                == (
                    arm if arm != "choice" else selector[f"{row['cap']}/{r['stratum']}"]
                ),
                "selector drift",
            )
            proposals[arm] = audit_attempt(r, row["task"], program, arm)
        winner = max(
            range(n), key=lambda i: sum(v is not None for v in runs[i]["selected"])
        )
        need(
            winner == row["chosen"] and row["programs"] == runs[winner]["selected"],
            "selection leakage",
        )
    for alias, control in [
        ("freehand", "native"),
        ("choice", rows["choice"]["attempts"][0]["route"]),
    ]:
        need(
            rows[alias]["attempts"][0]["log"] == rows[control]["attempts"][0]["log"],
            "control parity failed",
        )
    branch, salvage = rows["branch"], rows["salvage"]
    cap = branch["cap"]
    a, b = proposals["branch"], proposals["salvage"]
    need(a == b[: len(a)], "different proposals in paired sweeps")
    need(
        reprice(b, cap, 4) == (len(a), branch["spent"], branch["programs"]),
        "full-price counterfactual failed",
    )
    need(
        reprice(b, cap, 2) == (len(b), salvage["spent"], salvage["programs"]),
        "import tariff mismatch",
    )
    if None not in branch["programs"]:
        need(branch["programs"] == salvage["programs"], "reverse discordance")
    if cap == 48 and len(b) > len(a):
        need(
            len(b) == 3 and sum(ok for _, _, ok in b[0]) == 3,
            "unexpected low-cap extension",
        )
    return reprice(b, cap, 3)[2]


def record_id(row):
    return digest([row[k] for k in ("task", "tier", "arm", "seed", "cap", "programs")])


def checked_rows(rows, contracts, tasks, *, complete=True):
    frozen = read(BASE / "data" / "freeze.json")
    groups = defaultdict(dict)
    program = artifact_oracle(tasks)
    for label, meta in contracts.items():
        need(
            label == digest(meta) and meta["stage"] == "heldout",
            "unrecognized manifest",
        )
        validate_protocol(meta)
    for r in rows:
        name, tier, seed, cap, arm = (
            r[k] for k in ("task", "tier", "seed", "cap", "arm")
        )
        task = tasks[name]
        need(
            r["domain"] == task["domain"]
            and tier in contracts[r["contract"]]["weights"],
            "block metadata mismatch",
        )
        check_record(r, key(task, tier, arm, seed, cap), r["contract"])
        block = groups[(name, tier, seed, cap)]
        need(arm not in block, "duplicate job")
        block[arm] = r
    if complete:
        expected = {
            (t["id"], tier, s, c)
            for t, tier, _, s, c in plan(
                tasks.values(), ["native"], frozen["seeds"], TIERS
            )
        }
        need(set(groups) == expected and len(expected) == 2160, "incomplete trial grid")
    for idx, block in sorted(groups.items()):
        middle = audit_block(block, program, frozen["selector"])
        yield idx, block, middle


def files(dirs):
    for d in dirs:
        records = {f.stem: f for f in d.glob("*.json") if f.name != "contract.json"}
        need(
            set(records) == {p.name for p in d.iterdir() if p.is_dir()},
            "unreconciled partial jobs",
        )
        for _, p in sorted(records.items()):
            yield read(p)


def pack(dirs, destination):
    tasks = {t["id"]: t for t in read(BASE / "data" / "test.json")}
    need(
        hashfile(BASE / "data" / "test.json")
        == read(BASE / "data" / "freeze.json")["tasks"],
        "wrong tasks",
    )
    metas = [read(d / "contract.json") for d in dirs]
    contracts = {digest(m): m for m in metas}
    counts = Counter()
    unique = set()
    destination.mkdir(exist_ok=True, parents=True)
    path = destination / "selections.jsonl.gz"
    with (
        path.open("xb") as fh,
        gzip.GzipFile(
            filename="", fileobj=fh, mode="wb", mtime=0, compresslevel=6
        ) as out,
    ):
        for _, block, _ in checked_rows(files(dirs), contracts, tasks):
            for arm, row in sorted(block.items()):
                uid = record_id(row)
                need(uid not in unique, "duplicate submission")
                unique.add(uid)
                counts[arm] += 1
                out.write((encode(row) + "\n").encode())
            if len(unique) % 900 == 0:
                print("validated", len(unique), flush=True)
    need(len(unique) == 19440, "wrong grid cardinality")
    info = {
        "contracts": contracts,
        "sha256": hashfile(path),
        "jobs": len(unique),
        "by_arm": counts,
        "freeze": hashfile(BASE / "data" / "freeze.json"),
        "qwen_pin": hashfile(BASE / "data" / "qwen-pin.json"),
    }
    with (destination / "selection-lock.json").open("x") as out:
        out.write(json.dumps(info, indent=2, sort_keys=True) + "\n")
    print(info["sha256"], counts)


def load_locked(base):
    lock = read(base / "selection-lock.json")
    path = base / "selections.jsonl.gz"
    need(hashfile(path) == lock["sha256"], "selection lock mismatch")
    need(hashfile(BASE / "data" / "freeze.json") == lock["freeze"], "wrong freeze")
    need(
        hashfile(BASE / "data" / "qwen-pin.json") == lock["qwen_pin"], "wrong Qwen pin"
    )
    tasks = {t["id"]: t for t in read(BASE / "data" / "test.json")}
    need(
        hashfile(BASE / "data" / "test.json")
        == read(BASE / "data" / "freeze.json")["tasks"],
        "wrong tasks",
    )
    with gzip.open(path, "rt") as rows:
        yield from checked_rows(
            (json.loads(line) for line in rows), lock["contracts"], tasks
        )


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("output", type=Path)
    args.add_argument("campaign", type=Path, nargs="*")
    opts = args.parse_args()
    if opts.campaign:
        pack(opts.campaign, opts.output)
    else:
        print("complete blocks", sum(1 for _ in load_locked(opts.output)))
