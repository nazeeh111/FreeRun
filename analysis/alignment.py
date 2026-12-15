"""Descriptive check for single-attempt wins with order-independent proposals.

The test is sufficient and intentionally conservative. It makes no causal
claim for cases outside the certificate. It never feeds back into selection.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from bench.campaign import BASE, TIERS, hashfile, read
from bench.model import sample_order, scores
from bench.runner import TEMPERATURE

from .audit import load_locked, need, record_id


def probes(row):
    stream = [[] for _ in range(4)]
    for kind, _, _, detail in row["attempts"][0]["log"]:
        if kind == "dispatch":
            slot, code = detail
            stream[slot].append(code)
    return stream


def certificate(streams, orders):
    """All four slots were accepted. Can another slot's success change a probe?"""
    if not all(streams):
        return False
    accepted = {s[-1] for s in streams}
    if len(accepted) != len(streams):
        return False
    return all(
        stream == order[: len(stream)] and not accepted.intersection(stream[:-1])
        for stream, order in zip(streams, orders, strict=True)
    )


def charge(counts, import_price):
    """One initial checkpoint, one fork per sweep, all but the last fail."""
    rounds = max(counts)
    single = 4 * sum(counts) + 5
    copies = sum(rounds - n for n in counts)
    return single + 2 * rounds + import_price * copies


def check_fixed(single, transfer, orders):
    streams = probes(single)
    if not certificate(streams, orders):
        return None
    counts = [len(s) for s in streams]
    bill = charge(counts, 2)
    need(single["spent"] == 4 * sum(counts) + 5, "unexpected single charge")
    need([s[-1] for s in streams] == single["programs"], "wrong terminal probe")
    traces = probes(transfer)
    rounds = max(map(len, traces))
    need(traces == [s[:rounds] for s in streams], "different sweep prefix")
    if bill <= single["cap"]:
        need(
            transfer["programs"] == single["programs"] and transfer["spent"] == bill,
            "unexpected result on aligned streams",
        )
    else:
        need(None in transfer["programs"], "completed over projected budget")
    return bill


def run(base):
    data = BASE / "data"
    tasks = {t["id"]: t for t in read(data / "test.json")}
    weights = {tier: read(data / f"{tier}.json") for tier in TIERS}
    weights["qwen"]["scorer"] = "qwen3"
    grading = read(base / "grading.json")
    need(grading["sha256"] == hashfile(base / "grades.json"), "changed grades")
    grades = read(base / "grades.json")
    counts = {g: Counter() for g in ("all", "48", "96")}
    for (name, tier, seed, cap), block, _ in load_locked(base):
        single = block["native"]
        transfer = block["salvage"]
        plain = block["branch"]
        passed = {a: grades.pop(record_id(r)) for a, r in block.items()}
        observed = Counter(blocks=1)
        sweeps = {
            a: sum(e[0] == "fork" for e in r["attempts"][0]["log"])
            for a, r in (("salvage", transfer), ("branch", plain))
        }
        if sweeps["salvage"] > sweeps["branch"]:
            observed["extra_sweep"] += 1
            if None not in transfer["programs"]:
                observed["extra_complete"] += 1
                observed["extra_verified"] += passed["salvage"]
        if None not in single["programs"]:
            observed["single_complete"] += 1
            orders = sample_order(
                scores(tasks[name], weights[tier]), f"{name}/{seed}/0", TEMPERATURE
            )
            bill = check_fixed(single, transfer, orders)
            if bill is not None:
                observed["certified"] += 1
                observed["certified_over_cap"] += int(bill > cap)
                if passed["native"] and bill > cap:
                    observed["certified_single_win"] += 1
        if passed["native"] and not passed["salvage"]:
            observed["single_win"] += 1
            observed["single_win_other_public_complete"] += int(
                None not in transfer["programs"]
            )
        if passed["salvage"] and not passed["native"]:
            observed["transfer_win"] += 1
            observed["transfer_win_other_public_complete"] += int(
                None not in single["programs"]
            )
        if passed["native"] and passed["salvage"]:
            observed["both_pass"] += 1
            observed["cheaper_single_both_pass"] += int(
                single["spent"] < transfer["spent"]
            )
        for group in ("all", str(cap)):
            counts[group].update(observed)
    need(not grades, "extra grades")
    return counts


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "directory", type=Path, nargs="?", default=BASE.parent / "results/run"
    )
    print(json.dumps(run(p.parse_args().directory), indent=2, sort_keys=True))
