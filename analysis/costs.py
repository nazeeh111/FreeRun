"""Attribute operational overhead without changing the policy's action ledger."""

from __future__ import annotations

import statistics
from collections import defaultdict

from bench.campaign import ARMS, BASE, key, plan, read
from freerun.portable import read_record

from .audit import need


def accounting(rows):
    """Report the selected trial and the actual resource charge on that same job."""
    root = BASE.parent / "results"
    incident = read(root / "interruption.json")
    log = read_record(root / "partial.frlog", expected_head=incident["head"])
    need(
        [e["kind"] for e in log["events"]] == ["start", "dispatch"],
        "unexpected partial execution",
    )
    need(
        log["state"]["spent"] == incident["charged_units"] == 4,
        "wrong interrupted charges",
    )
    jobs = plan(read(BASE / "data" / "test.json"), ARMS, [31, 53, 89], ("qwen",))
    cuts = {key(*job): i for i, job in enumerate(jobs)}
    index = incident["validated_prior_jobs"]
    need(cuts[incident["job"]] == index, "unexpected recovery position")
    phases = defaultdict(list)
    for row in rows:
        name = key(
            {"id": row["task"]}, row["tier"], row["arm"], row["seed"], row["cap"]
        )
        overhead = int(name == incident["job"]) * incident["charged_units"]
        row["interrupted_units"] = overhead
        row["charged_units"] = row["spent"] + overhead
        need(row["charged_units"] <= row["cap"], "job exceeded its cap after restart")
        phase = "lexical"
        if row["tier"] == "qwen":
            phase = "qwen-first" if cuts[name] < index else "qwen-resumed"
        row["phase"] = phase
        phases[phase].append(row)
    need(sum(r["interrupted_units"] for r in rows) == 4, "unmatched interrupted job")
    return {
        "total_units": sum(r["charged_units"] for r in rows),
        "interruption_units": 4,
        "partial_turns": 1,
        "partial_build_reservations": 1,
        "partial_verification_reservations": 1,
        "phases": {
            k: {
                "jobs": len(v),
                "median_ms": statistics.median(r["elapsed_ns"] for r in v) / 1e6,
                "sum_elapsed_ns": sum(r["elapsed_ns"] for r in v),
                "sum_cpu_ns": sum(r["cpu_ns"] for r in v),
            }
            for k, v in phases.items()
        },
    }
