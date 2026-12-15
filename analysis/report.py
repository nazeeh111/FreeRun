"""Paired, task-clustered inference from sealed selected submissions only."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from bench.campaign import ARMS, BASE, BUDGETS, TIERS, hashfile, read

from .audit import load_locked, need, record_id
from .costs import accounting

SEEDS = (31, 53, 89)
DRAWS = 10000
AXES = ("task", "domain", "tier", "seed", "cap", "arm")
SUMS = (
    "passed",
    "complete",
    "spent",
    "turns",
    "builds",
    "checks",
    "rejected",
    "imports",
    "failed_branches",
    "failed_spend",
    "unselected_spend",
    "elapsed_ns",
    "cpu_ns",
    "human",
    "fees_usd",
    "upstream_calls",
    "upstream_tools",
    "lookups",
    "assignments",
    "expired",
)
PAIRS = (
    ("salvage", "branch"),
    ("salvage", "retry"),
    ("salvage", "repeated"),
    ("salvage", "native"),
    ("salvage", "adaptive"),
    ("salvage", "prefix"),
    ("branch", "retry"),
    ("prefix", "branch"),
    ("native", "freehand"),
    ("native", "repeated"),
    ("native", "retry"),
    ("native", "adaptive"),
    ("native", "prefix"),
    ("native", "branch"),
    ("choice", "native"),
    ("choice", "adaptive"),
)


def measure(row, passed):
    r = {
        k: row[k] for k in (*AXES, "spent", "elapsed_ns", "cpu_ns", "human", "fees_usd")
    }
    r["passed"] = int(passed)
    r["complete"] = int(None not in row["programs"])
    need(r["passed"] <= r["complete"], "partial success")
    totals = Counter()
    for i, trial in enumerate(row["attempts"]):
        entries = trial["log"]
        count = Counter(e[0] for e in entries)
        unsuccessful = {branch for kind, branch, _, _ in entries if kind == "fail"}
        totals["expired"] += int(trial["terminal"] != "finished")
        totals["turns"] += trial["turns"]
        totals["builds"] += count["dispatch"]
        totals["imports"] += count["reuse"]
        totals["rejected"] += count["rejected"]
        totals["checks"] += count["dispatch"] + sum(
            detail for k, _, _, detail in entries if k == "validation"
        )
        totals["failed_branches"] += len(unsuccessful)
        totals["failed_spend"] += sum(
            fee
            for k, b, fee, v in entries
            if b in unsuccessful or (k == "fork" and v[1] in unsuccessful)
        )
        totals["unselected_spend"] += trial["spent"] if i != row["chosen"] else 0
        totals["lookups"] += trial["counters"]["rank_calls"]
        totals["assignments"] += trial["counters"]["assignments"]
        if trial["freehand"]:
            totals["upstream_calls"] += trial["freehand"]["model_calls"]
            totals["upstream_tools"] += trial["freehand"]["tools"]
    r.update(totals)
    for k in SUMS:
        r.setdefault(k, 0)
    need(r["spent"] == r["turns"] + 2 * r["builds"] + r["checks"], "unassigned costs")
    need(r["spent"] >= r["failed_spend"], "overcounted failures")
    r["route"] = row["attempts"][row["chosen"]]["route"]
    return r


def bootstrap(domains):
    rng = np.random.default_rng(16012)
    out = np.zeros((DRAWS, len(domains)), dtype=np.float64)
    for d in sorted(set(domains)):
        ids = np.flatnonzero(np.array(domains) == d)
        out[:, ids] = rng.multinomial(len(ids), [1 / len(ids)] * len(ids), size=DRAWS)
    return out


def groups(rows):
    yield "all", rows
    for key in ("domain", "tier", "cap"):
        for val in sorted({r[key] for r in rows}):
            yield f"{key}={val}", [r for r in rows if r[key] == val]
    for tier in TIERS:
        for cap in BUDGETS:
            yield (
                f"{tier}/{cap}",
                [r for r in rows if r["tier"] == tier and r["cap"] == cap],
            )


def interval(values, weights):
    """One row per task, one column per estimate, with common paired bootstrap draws."""
    need(values.shape[0] == weights.shape[1], "unpaired bootstrap")
    draw = weights @ values / values.shape[0]
    return np.percentile(draw, [2.5, 97.5], axis=0)


def comparisons(rows):
    tasks = {t["id"]: t["domain"] for t in read(BASE / "data" / "test.json")}
    keys = sorted(tasks)
    boot = bootstrap([tasks[k] for k in keys])
    effects = []
    levels = []
    axes = (*ARMS, "price3")
    for label, subset in groups(rows):
        tkeys = sorted({r["task"] for r in subset})
        matrix = defaultdict(dict)
        by_arm = defaultdict(list)
        for r in subset:
            k = tuple(r[x] for x in ("task", "tier", "seed", "cap"))
            matrix[k][r["arm"]] = r["passed"]
            if r["arm"] == "salvage":
                matrix[k]["price3"] = r["price3"]
            by_arm[r["arm"]].append(r)
        need(len(matrix) * len(ARMS) == len(subset), "missing matched cells")
        outcomes = np.array(
            [[matrix[k][a] for a in axes] for k in sorted(matrix)], dtype=float
        )
        weights = boot[:, [keys.index(k) for k in tkeys]]
        means = outcomes.reshape(len(tkeys), -1, len(axes)).mean(axis=1)
        more = []
        if "/" not in label and not label.startswith("cap="):
            diff = outcomes.reshape(-1, 2, len(axes))
            more = [
                (a, "96", "48", diff[:, 1, i] - diff[:, 0, i])
                for i, a in enumerate(ARMS)
            ]
        deltas = [
            ("arm", a, b, outcomes[:, axes.index(a)] - outcomes[:, axes.index(b)])
            for a, b in (*PAIRS, ("price3", "branch"), ("salvage", "price3"))
        ] + more
        paired = np.array(
            [v.reshape(len(tkeys), -1).mean(axis=1) for _, _, _, v in deltas]
        ).T
        bounds = interval(np.column_stack((means, paired)), weights)
        for i, arm in enumerate(ARMS):
            cells = by_arm[arm]
            totals = {k: sum(r[k] for r in cells) for k in SUMS}
            n = len(cells)
            triple = defaultdict(list)
            for r in cells:
                triple[(r["task"], r["tier"], r["cap"])].append(r["passed"])
            need(all(len(v) == len(SEEDS) for v in triple.values()), "missing seed")
            levels.append(
                {
                    "group": label,
                    "arm": arm,
                    "n": n,
                    "ntasks": len(tkeys),
                    **totals,
                    "rate": totals["passed"] / n,
                    "lo": bounds[0, i],
                    "hi": bounds[1, i],
                    "any3": sum(any(s) for s in triple.values()) / len(triple),
                    "all3": sum(all(s) for s in triple.values()) / len(triple),
                    "mean_units": totals["spent"] / n,
                    "total_charged": sum(
                        r.get("charged_units", r["spent"]) for r in cells
                    ),
                    "interruption_units": sum(
                        r.get("interrupted_units", 0) for r in cells
                    ),
                    "mean_ms": totals["elapsed_ns"] / 1e6 / n,
                    "median_ms": float(np.median([r["elapsed_ns"] for r in cells]))
                    / 1e6,
                    "p95_ms": float(np.percentile([r["elapsed_ns"] for r in cells], 95))
                    / 1e6,
                    "with_import": sum(r["imports"] > 0 for r in cells),
                }
            )
        for j, (metric, a, b, v) in enumerate(deltas, len(axes)):
            effects.append(
                {
                    "group": label,
                    "contrast": metric,
                    "left": a,
                    "right": b,
                    "pairs": v.size,
                    "tasks": len(tkeys),
                    "wins": int(sum(v > 0)),
                    "losses": int(sum(v < 0)),
                    "ties": int(sum(v == 0)),
                    "delta_pp": 100 * float(v.mean()),
                    "lo_pp": 100 * bounds[0, j],
                    "hi_pp": 100 * bounds[1, j],
                }
            )
    return levels, effects


def csvfile(path, rows):
    with path.open("w", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def run(base, out):
    grading = read(base / "grading.json")
    need(
        grading["selection_lock"] == hashfile(base / "selection-lock.json"),
        "wrong selection digest",
    )
    need(
        grading["inputs_commitment"] == hashfile(BASE / "data" / "commitments.json"),
        "wrong grader commitment",
    )
    need(grading["agreements"] == grading["rows"] == 19440, "second grader disagrees")
    grades = read(base / "grades.json")
    need(sum(grades.values()) == grading["verified"], "changed pass count")
    need(
        hashfile(base / "grades.json") == read(base / "grading.json")["sha256"],
        "grader digest changed",
    )
    need(
        len(grades) == 19440
        and all(type(v) is int and v in (0, 1) for v in grades.values()),
        "wrong outcomes",
    )
    rows = []
    examples = {}
    for _, block, middle in load_locked(base):
        done = {a: grades.pop(record_id(r)) for a, r in block.items()}
        need(done["branch"] <= done["salvage"], "reverse win in nested comparison")
        need(
            None in middle or middle == block["salvage"]["programs"],
            "third price changes proposal",
        )
        for a, r in sorted(block.items()):
            v = measure(r, done[a])
            v["price3"] = int(a == "salvage" and None not in middle and done[a])
            rows.append(v)
        for a, b in [
            ("native", "salvage"),
            ("salvage", "native"),
            ("salvage", "branch"),
            ("adaptive", "native"),
            ("native", "adaptive"),
        ]:
            if done[a] and not done[b]:
                label = f"{a}>{b}"
                examples.setdefault(label, {k: block[a][k] for k in AXES[:-1]})
    need(not grades and len(rows) == 19440, "incomplete score join")
    out.mkdir(parents=True, exist_ok=True)
    overhead = accounting(rows)
    csvfile(out / "jobs.csv", rows)
    levels, effects = comparisons(rows)
    csvfile(out / "completion.csv", levels)
    csvfile(out / "contrasts.csv", effects)
    summary = {
        "jobs": len(rows),
        "operational_charges": overhead,
        "totals": {k: sum(r[k] for r in rows) for k in SUMS},
        "selector": dict(Counter(r["route"] for r in rows if r["arm"] == "choice")),
        "examples": examples,
        "resamples": DRAWS,
        "first_pass": [v for v in levels if v["group"] == "all"],
        "effects": [v for v in effects if v["group"] == "all"],
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n"
    )
    print("total", summary["totals"])
    for row in summary["first_pass"]:
        print(
            row["arm"],
            row["passed"],
            row["n"],
            round(row["rate"], 4),
            round(row["mean_units"], 2),
        )
    print(summary["effects"][0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.archive, args.out)
