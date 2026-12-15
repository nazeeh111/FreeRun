"""Explain one locked pair without running a model or accessing the private grader."""

import argparse
import gzip
import json
from pathlib import Path

from bench.campaign import ARMS, BASE, TIERS, check_record, hashfile, key, read
from freerun.ledger import digest

from .audit import artifact_oracle, audit_attempt, need, record_id


def describe(row, grade):
    lines = [
        (
            f"{row['arm']}  |  {'pass' if grade else 'fail'}  |  "
            f"{row['spent']}/{row['cap']} units  |  {row['elapsed_ns'] / 1e9:.3f} s"
        )
    ]
    for index, run in enumerate(row["attempts"]):
        note = "selected" if index == row["chosen"] else "discarded"
        lines.append(
            f"  Attempt {index + 1} ({note}, {run['spent']} units, {run['route']})"
        )
        pending = None
        totals = 0
        for kind, branch, cost, detail in run["log"]:
            totals += cost
            msg = None
            if kind == "dispatch":
                pending = detail
            elif kind in ("verified", "rejected"):
                msg = f"build f{pending[0]} = {pending[1]:02}   " + (
                    "passed public checks" if kind == "verified" else "rejected"
                )
            elif kind == "reuse":
                msg = f"import {detail[0]}   {detail[1][:12]}"
            elif kind == "fail":
                msg = "branch closed after failure"
            elif kind == "fork":
                msg = f"fork {detail[1]} from {detail[0]}"
            elif kind == "checkpoint":
                msg = f"save {detail}"
            elif kind == "finish":
                msg = "export " + (", ".join(detail) if detail else "nothing")
            if msg:
                lines.append(f"    {totals:3d}   {branch:6}  {msg}")
        lines.append(f"  Programs {run['selected']}")
    return "\n".join(lines)


def pair(base, task, tier, seed, cap, arms):
    meta = read(base / "selection-lock.json")
    need(
        meta["sha256"] == hashfile(base / "selections.jsonl.gz"),
        "changed selection lock",
    )
    need(
        read(base / "grading.json")["sha256"] == hashfile(base / "grades.json"),
        "changed grades",
    )
    grades = read(base / "grades.json")
    tasks = {t["id"]: t for t in read(BASE / "data" / "test.json")}
    program = artifact_oracle(tasks)
    result = {}
    with gzip.open(base / "selections.jsonl.gz", "rt") as stream:
        for line in stream:
            row = json.loads(line)
            if (row["task"], row["tier"], row["seed"], row["cap"]) != (
                task,
                tier,
                seed,
                cap,
            ):
                continue
            arm = row["arm"]
            if arm not in arms:
                continue
            meta_id = row["contract"]
            need(meta_id == digest(meta["contracts"][meta_id]), "unverified manifest")
            check_record(row, key(tasks[task], tier, arm, seed, cap), meta_id)
            for run in row["attempts"]:
                audit_attempt(run, task, program, arm)
            result[arm] = describe(row, grades[record_id(row)])
            if len(result) == len(arms):
                break
    need(set(arms) == set(result), "no such pair")
    print(task, tier, "seed", seed, "cap", cap)
    for i, slot in enumerate(tasks[task]["slots"]):
        print(f"  f{i}  {slot['spec']}")
    for arm in arms:
        print()
        print(result[arm])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("left", choices=ARMS)
    parser.add_argument("right", choices=ARMS)
    parser.add_argument("--task")
    parser.add_argument("--cap", type=int, choices=(48, 96), default=48)
    parser.add_argument("--seed", type=int, choices=(31, 53, 89), default=31)
    parser.add_argument("--tier", choices=TIERS, default="medium")
    parser.add_argument("--results", type=Path, default=BASE.parent / "results")
    args = parser.parse_args()
    if args.left == args.right:
        parser.error("choose two different arms")
    block = {"task": args.task, "tier": args.tier, "seed": args.seed, "cap": args.cap}
    if not args.task:
        label = f"{args.left}>{args.right}"
        block = read(args.results / "summary.json")["examples"].get(label)
        if not block:
            parser.error("no catalogued example, supply an explicit task")
    pair(
        args.results / "run",
        block["task"],
        block["tier"],
        block["seed"],
        block["cap"],
        [args.left, args.right],
    )


if __name__ == "__main__":
    main()
