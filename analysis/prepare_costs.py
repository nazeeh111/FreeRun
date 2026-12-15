"""Summarize pre-freeze development work from original journals without disclosing payloads."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from bench.campaign import read, write_record
from freerun import replay


def account(root):
    data = Counter()
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        data["jobs_started"] += 1
        rec = root / (folder.name + ".json")
        if rec.exists():
            row = read(rec)
            data["completed_jobs"] += 1
            data["completed_elapsed_ns"] += row["elapsed_ns"]
            data["completed_cpu_ns"] += row["cpu_ns"]
            data["completed_units"] += row["spent"]
        else:
            data["partial_jobs"] += 1
            for db in folder.glob("*/journal.sqlite"):
                result = replay(db)
                data["partial_units"] += result["state"]["spent"]
                events = result["events"]
                data["partial_event_span_ns"] += events[-1]["at"] - events[0]["at"]
    return dict(data)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    dev = account(args.root / "dev")
    fixed = account(args.root / "dev-fixed")
    if fixed["completed_jobs"] != 720 or dev["partial_jobs"] != 1:
        raise ValueError("unexpected development journal count")
    data = {
        "interrupted_development": dev,
        "corrected_development": fixed,
        "candidate_human_intervention": 0,
        "operator_corrections_before_freeze": 1,
        "partial_time_basis": "first through last durable event of interrupted job",
        "scope": "two development campaigns used to debug and fit selection",
    }
    write_record(args.out, data)
    print(data)


if __name__ == "__main__":
    main()
