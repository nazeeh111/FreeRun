"""Reconcile worker clocks, the interrupted reservation and local setup costs."""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path

from bench.campaign import BASE, check_record, digest, read, write_record
from freerun.portable import read_record

from .audit import need


def boundary(path, key):
    matches = [
        int(line.split()[1])
        for line in path.read_text().splitlines()
        if line.startswith(key + " ")
    ]
    need(len(matches) == 1, f"expected exactly one {key}")
    return matches[0]


def utc(ns):
    return datetime.datetime.fromtimestamp(ns / 1e9, tz=datetime.UTC).isoformat()


def worker(path):
    a, b = boundary(path, "start_ns"), boundary(path, "end_ns")
    lines = path.read_text().splitlines()
    need(
        b > a and lines[0] == "jobs 6480" and lines[-2].startswith("6480 6480 "),
        "incomplete worker",
    )
    return {"start_ns": a, "end_ns": b, "wall_seconds": (b - a) / 1e9, "jobs": 6480}


def reconcile(root, public):
    """The original job had no response at interruption. Retain its overhead."""
    incident = read(public / "interruption.json")
    name = incident["job"]
    s = read_record(public / "partial.frlog", expected_head=incident["head"])
    need(s["state"]["spent"] == incident["charged_units"] == 4, "unreconciled charge")
    prior = s["events"][-1]
    need(
        prior["kind"] == "dispatch" and not s["state"]["effects"],
        "not a pure interruption",
    )
    path = root / "held-qwen"
    first = read_record(
        path / name / "0" / "journal.sqlite", expected_head=incident["head"]
    )
    need(first == s, "interrupted evidence changed")
    row = read(path / (name + ".json"))
    check_record(row, name, digest(read(path / "contract.json")))
    retry = read_record(
        path / name / "retry" / "0" / "journal.sqlite",
        expected_head=row["attempts"][0]["head"],
    )
    need(prior["request"] == retry["events"][1]["request"], "initial proposal changed")
    need(
        row["spent"] + s["state"]["spent"] <= row["cap"], "combined charge exceeds cap"
    )
    start = boundary(root / "qwen-hold.log", "start_ns")
    end = prior["at"]
    r0 = boundary(root / "recovery.log", "recovery_start_ns")
    r1 = boundary(root / "recovery.log", "recovery_end_ns")
    resumed = worker(root / "qwen-resume.log")
    need(start < end < r0 < r1 < resumed["start_ns"], "unexpected clock order")
    prior_jobs = incident["validated_prior_jobs"]
    return {
        "start_ns": start,
        "end_ns": resumed["end_ns"],
        "wall_seconds": (resumed["end_ns"] - start) / 1e9,
        "jobs": resumed["jobs"],
        "completed_before": prior_jobs,
        "remaining_after_recovery": resumed["jobs"] - prior_jobs - 1,
        "previous_last_event_ns": end,
        "restart_ns": r0,
        "recovery_end_ns": r1,
        "resumed_worker_ns": resumed["start_ns"],
        "unobserved_gap_s": (r0 - end) / 1e9,
        "job": name,
        "recovered_job_units": row["spent"],
        "additional_units": s["state"]["spent"],
        "units_including_interruption": row["spent"] + s["state"]["spent"],
        "extra_turns": 1,
        "extra_builds_reserved": 1,
        "extra_checks_reserved": 1,
        "observed_partial_event_span_ns": end - s["events"][0]["at"],
        "interrupted_cpu_ns": None,
        "observed_partial_result": False,
    }


def pilots(root):
    """Keep standalone engineering pilots separate from the development fit."""
    summary = {}
    for folder in ("pilot01", "audit-pilot1"):
        evidence = []
        for path in sorted((root / folder).glob("*/*/journal.sqlite")):
            record = read_record(path)
            state, events = record["state"], record["events"]
            need(state["inputs"]["task"]["id"].startswith("dev-"), "unexpected pilot")
            evidence.append(
                {
                    "policy": path.parent.parent.name,
                    "attempt": int(path.parent.name),
                    "units": state["spent"],
                    "terminal": state["status"],
                    "event_span_ns": events[-1]["at"] - events[0]["at"],
                    "head": record["head"],
                }
            )
        summary[folder] = evidence
    return summary


def inventory(root):
    public = BASE.parent / "results"
    intervals = {k: worker(root / (k + ".log")) for k in ("lex0", "lex1")}
    intervals["qwen-hold"] = reconcile(root, public)
    a = min(row["start_ns"] for row in intervals.values())
    b = max(row["end_ns"] for row in intervals.values())
    direct = [
        read(public / "freehand" / (k + ".json"))
        for k in ("line", "tagged", "tolerant")
    ]
    calls = [c for r in direct for c in r["calls"]]
    summary = {
        "sessions": len(direct),
        "seconds": sum(r["elapsed_s"] for r in direct),
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "cache_hits_tokens": sum(c["cached"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
        "changes_between_configs": 2,
        "fees_usd": sum(r["fees_usd"] for r in direct),
        "human_inside_session": sum(r["interventions"] for r in direct),
    }
    return {
        "workers": intervals,
        "start": utc(a),
        "end": utc(b),
        "heldout_wall_seconds": (b - a) / 1e9,
        "host": "Darwin arm64",
        "development": read(public / "development-costs.json"),
        "separate_development_pilots": pilots(root),
        "qwen_table": read(BASE / "data" / "qwen-pin.json"),
        "freehand": summary,
        "diagnostics": read(public / "diagnostics.json"),
        "lexical_refit_seconds": {
            line.split()[0]: float(line.split()[-1])
            for line in (root / "refit.log").read_text().splitlines()
            if "verified refit" in line
        },
        "exclusions": [
            "unmetered host conversation, engineering and test work",
            "power consumption and equipment costs",
        ],
        "worker_restarts": 1,
        "fees_usd": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    ledger = inventory(args.root)
    write_record(args.out, ledger)
    print(json.dumps(ledger, indent=2))
