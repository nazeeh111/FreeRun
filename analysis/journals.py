"""Bind the public compact logs to an owner-side readback of the original journals."""

from __future__ import annotations

import argparse
import gzip
import itertools
import json
import time
from collections import Counter
from pathlib import Path

from bench.campaign import BASE, hashfile, key, read, write_record
from bench.runner import COMPILER, STATEMENT, history
from freerun import replay
from freerun.ledger import digest
from freerun.portable import read_record

from .audit import need


def original(job, task, attempt, folder):
    data = replay(folder / "journal.sqlite", expected_head=attempt["head"])
    s = data["state"]
    policy = s["policy"]
    need(
        s["inputs"] == {"task": task}
        and policy["instructions"] == STATEMENT
        and policy["budget"] == attempt["cap"]
        and policy["tools"] == {"compile": COMPILER.spec()}
        and not policy["effects"]
        and not s["effects"]
        and not policy["roles"],
        "owner state mismatch",
    )
    need(history(data["events"]) == attempt["log"], "different action trace")
    need(
        s["spent"] == attempt["spent"] and s["status"] == attempt["terminal"],
        "different terminal state",
    )
    selected = [None] * 4
    for ref in (s["final"] or {"artifacts": {}})["artifacts"].values():
        value = s["artifacts"][ref]["value"]
        selected[value["slot"]] = value["code"]
    need(selected == attempt["selected"], "different export")
    if job["arm"] in ("freehand", "repeated"):
        meta = read(folder / "freehand/.state/meta.json")
        observed = {
            "turns": meta["turn"],
            "model_calls": meta["model_calls"],
            "tools": meta["tool_calls"],
            "status": meta["status"],
        }
        need(observed == attempt["freehand"], "upstream meter mismatch")
    return len(data["events"])


def verify_task(rows, task, owner, incident):
    start = time.perf_counter_ns()
    cpu = time.process_time_ns()
    total = 0
    for row in rows:
        name = key(task, row["tier"], row["arm"], row["seed"], row["cap"])
        root = owner / ("held-qwen" if row["tier"] == "qwen" else "held-lex")
        need(read(root / (name + ".json")) == row, "record changed since lock")
        sub = root / name
        if name == incident["job"]:
            prior = read_record(
                BASE.parent / "results/partial.frlog", expected_head=incident["head"]
            )
            need(
                replay(sub / "0/journal.sqlite") == prior,
                "different interrupted reservation",
            )
            sub = sub / "retry"
        for i, run in enumerate(row["attempts"]):
            total += original(row, task, run, sub / str(i))
    return {
        "events": total,
        "wall_ns": time.perf_counter_ns() - start,
        "cpu_ns": time.process_time_ns() - cpu,
    }


def inspect(base, owner=None, checkpoints=None):
    lock = read(base / "selection-lock.json")
    archive = base / "selections.jsonl.gz"
    need(hashfile(archive) == lock["sha256"], "wrong archive")
    tasks = {t["id"]: t for t in read(BASE / "data/test.json")}
    incident = read(BASE.parent / "results/interruption.json")
    if owner:
        checkpoints.mkdir(parents=True, exist_ok=True)
    hashes = {}
    counts = Counter()
    audit_time = Counter()
    heads = set()
    with gzip.open(archive, "rt") as f:
        stream = (json.loads(line) for line in f)
        for label, group in itertools.groupby(stream, key=lambda r: r["task"]):
            rows = list(group)
            need(label not in hashes and len(rows) == 162, "unexpected block")
            entries = []
            events = 0
            for row in rows:
                counts["jobs"] += 1
                for idx, trial in enumerate(row["attempts"]):
                    h = trial["head"]
                    need(h not in heads, "shared journal head")
                    heads.add(h)
                    entries.append([row["seal"], idx, h])
                    events += len(trial["log"]) + 1
                    counts["attempts"] += 1
                    counts["spent"] += trial["spent"]
                    if trial["freehand"]:
                        counts["upstream_readbacks"] += 1
                        counts["upstream_model_calls"] += trial["freehand"][
                            "model_calls"
                        ]
                        counts["upstream_tool_calls"] += trial["freehand"]["tools"]
            hashes[label] = digest(entries)
            counts["events"] += events
            if owner:
                path = checkpoints / (label + ".json")
                if not path.exists():
                    stat = verify_task(rows, tasks[label], owner, incident)
                    seal = digest([hashes[label], stat, lock["sha256"]])
                    write_record(path, {"seal": seal, "stats": stat})
                info = read(path)
                stats = info["stats"]
                need(
                    info["seal"] == digest([hashes[label], stats, lock["sha256"]]),
                    "wrong checkpoint",
                )
                need(stats["events"] == events, "incomplete compact log")
                audit_time.update({k: stats[k] for k in ("wall_ns", "cpu_ns")})
                if len(hashes) % 5 == 0:
                    print(
                        "read back",
                        len(hashes),
                        "tasks",
                        counts["attempts"],
                        "attempts",
                        flush=True,
                    )
    need(set(tasks) == set(hashes) and counts["attempts"] == 21600, "missing journals")
    claims = {
        "selection_sha256": lock["sha256"],
        "ordered_journal_digest": digest(hashes),
        "completed": dict(counts),
        "interrupted_head": incident["head"],
        "tasks": len(hashes),
    }
    result = base / "journals.json"
    if owner and not result.exists():
        write_record(result, {"claims": claims, "readback_job_times": dict(audit_time)})
    need(read(result)["claims"] == claims, "inconsistent readback")
    print(json.dumps(claims, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "directory", type=Path, nargs="?", default=BASE.parent / "results/run"
    )
    p.add_argument(
        "--owner", type=Path, help="Local worker directory with original SQLite files"
    )
    p.add_argument("--checkpoints", type=Path, default=Path("work/readback"))
    args = p.parse_args()
    inspect(args.directory, args.owner, args.checkpoints)
