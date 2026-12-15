"""Reconcile the single interrupted, effect-free dispatch recorded in the study."""

import argparse
import time
from pathlib import Path

from bench.campaign import (
    BASE,
    check_record,
    digest,
    key,
    plan,
    read,
    validate_protocol,
    write_record,
)
from bench.runner import job
from freerun import replay
from freerun.portable import read_record

from .audit import need


def recover(root):
    evidence = BASE.parent / "results"
    incident = read(evidence / "interruption.json")
    name = incident["job"]
    info = read(root / "contract.json")
    validate_protocol(info)
    contract = digest(info)
    tasks = read(BASE / "data" / "test.json")
    grid = plan(tasks, info["arms"], info["seeds"], tuple(info["weights"]))
    previous = incident["validated_prior_jobs"]
    task, tier, arm, seed, cap = grid[previous]
    need(
        name == key(task, tier, arm, seed, cap) and (tier, arm) == ("qwen", "choice"),
        "unexpected grid position",
    )
    record = root / (name + ".json")
    folder = root / name
    if record.exists():
        check_record(read(record), name, contract)
        print("already reconciled", name)
        return
    for entry in grid[:previous]:
        prior = key(*entry)
        check_record(read(root / (prior + ".json")), prior, contract)
    start = folder / "0" / "journal.sqlite"
    head = incident["head"]
    partial = replay(start, expected_head=head)
    need(
        partial == read_record(evidence / "partial.frlog", expected_head=head),
        "changed partial record",
    )
    state = partial["state"]
    need(
        state["inputs"] == {"task": task}
        and not state["effects"]
        and not state["policy"]["effects"],
        "unsafe job",
    )
    need(
        [r["kind"] for r in partial["events"]] == ["start", "dispatch"]
        and partial["events"][-1]["request"]["tool"] == "compile"
        and state["spent"] == 4,
        "wrong partial work",
    )
    # The incomplete reservation is never returned. It is attributed separately as
    # interruption overhead. There is no result to select, copy, or use as feedback.
    weights = read(BASE / "data" / "qwen.json")
    weights["scorer"] = "qwen3"
    print("recovery_start_ns", time.time_ns(), flush=True)
    row = job(folder / "retry", task, tier, weights, arm, seed, cap, info["selector"])
    again = replay(
        folder / "retry" / "0" / "journal.sqlite",
        expected_head=row["attempts"][0]["head"],
    )
    need(
        again["events"][1]["request"] == partial["events"][-1]["request"],
        "first decision changed",
    )
    need(replay(start, expected_head=head) == partial, "partial journal mutated")
    row["contract"] = contract
    row["seal"] = digest(row)
    write_record(record, row)
    check_record(read(record), name, contract)
    print("job", name, "spent", row["spent"], "previous overhead", state["spent"])
    print("recovery_end_ns", time.time_ns(), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    recover(p.parse_args().folder)
