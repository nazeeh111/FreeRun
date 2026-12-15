"""Bind a portable transfer example to an actual selection in the published lock."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

from bench.campaign import BASE, check_record, hashfile, key, read
from bench.runner import history
from freerun.ledger import digest
from freerun.portable import read_record, snapshot

from .audit import artifact_oracle, audit_attempt, need, record_id


def find_pair(root):
    folder = root / "run"
    manifest = read(folder / "selection-lock.json")
    source = folder / "selections.jsonl.gz"
    need(hashfile(source) == manifest["sha256"], "changed archive")
    need(
        read(folder / "grading.json")["sha256"] == hashfile(folder / "grades.json"),
        "changed grade file",
    )
    grades = read(folder / "grades.json")
    tasks = {t["id"]: t for t in read(BASE / "data" / "test.json")}
    verify = artifact_oracle(tasks)
    # The archive is sorted by block. Use the first paired gain, never a
    # privately scored alternative to the submission the policy selected.
    control = None
    with gzip.open(source, "rt") as f:
        for line in f:
            r = json.loads(line)
            if r["arm"] == "branch":
                control = r
            if r["arm"] != "salvage":
                continue
            need(
                all(control[k] == r[k] for k in ("task", "tier", "seed", "cap")),
                "unpaired control",
            )
            if grades[record_id(r)] and not grades[record_id(control)]:
                task = tasks[r["task"]]
                for s in (control, r):
                    name = key(task, s["tier"], s["arm"], s["seed"], s["cap"])
                    need(
                        digest(manifest["contracts"][s["contract"]]) == s["contract"],
                        "contract mismatch",
                    )
                    check_record(s, name, s["contract"])
                    audit_attempt(s["attempts"][0], s["task"], verify, s["arm"])
                return task, control, r
    raise ValueError("no example of a paired gain")


def inspect(record, task, row):
    trial = row["attempts"][0]
    data = read_record(record, expected_head=trial["head"])
    need(data["state"]["inputs"] == {"task": task}, "different task")
    need(history(data["events"]) == trial["log"], "different compact trace")
    need(data["state"]["spent"] == row["spent"], "wrong spend")
    need(not data["state"]["effects"], "unexpected external action")
    need(any(e["kind"] == "reuse" for e in data["events"]), "no transfer")
    failed = read_record(record, "b1", expected_head=trial["head"])
    need(
        failed["branch"]["status"] == "failed" and failed["artifacts"],
        "unexpected first branch",
    )
    return data["head"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--record", type=Path, default=BASE.parent / "examples/held.frlog")
    p.add_argument(
        "--export-from",
        type=Path,
        help="Owner only. Export this full journal from the worker directory.",
    )
    args = p.parse_args()
    task, prior, r = find_pair(BASE.parent / "results")
    name = key(task, r["tier"], r["arm"], r["seed"], r["cap"])
    if args.export_from:
        journal = args.export_from / name / "0/journal.sqlite"
        snapshot(journal, args.record, expected_head=inspect(journal, task, r))
    print(name, "head", inspect(args.record, task, r))
    print("Rebuild", prior["spent"], prior["programs"])
    print("Transfer", r["spent"], r["programs"])


if __name__ == "__main__":
    main()
