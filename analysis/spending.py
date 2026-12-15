"""Post-hoc spending sensitivity. Reweight cap assignment, never the selected answers."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from bench.campaign import BASE, hashfile, read

from .audit import need

FOCAL = "salvage"
CONTROLS = ("branch", "prefix", "retry", "repeated")
ARMS = (FOCAL, *CONTROLS)


def mixture(points, target):
    """The 96-unit probability and expected rate on the segment between caps."""
    (low, r0), (high, r1) = points
    if not low <= target <= high or high <= low:
        raise ValueError("no interpolation at that cost")
    p = (target - low) / (high - low)
    return p, r0 + p * (r1 - r0)


def separate_scorers(names, obs, weights):
    """Check whether each scorer can separately reach its own transfer average."""
    import numpy as np

    from .report import SEEDS

    out = {}
    for tier in ("medium", "large", "qwen"):
        # One row per task. The four cells are transfer then repeat at each cap.
        records = (
            np.array(
                [
                    [
                        [obs[name, arm, b][tier, s] for s in SEEDS]
                        for arm in ("salvage", "repeated")
                        for b in (48, 96)
                    ]
                    for name in names
                ],
                dtype=float,
            )
            .mean(axis=2)
            .reshape(len(names), -1)
        )
        panel = np.vstack((records.mean(axis=0), weights @ records / len(names)))
        u, y = (panel[:, 0] + panel[:, 2]) / 2, (panel[:, 1] + panel[:, 3]) / 2
        a, r, b, t = (panel[:, j] for j in range(4, 8))
        need(np.all(b > a), "bad repeated support")
        keep = (u >= a) & (u <= b)
        entry = {
            "transfer_mean": float(u[0]),
            "transfer_rate": float(y[0]),
            "repeated_support": [float(a[0]), float(b[0])],
            "draws_outside_support": int(np.count_nonzero(~keep[1:])),
            "probability_96": None,
            "gap_pp": None,
            "interval_pp": None,
        }
        if keep[0]:
            p, rate = mixture([(a[0], r[0]), (b[0], t[0])], u[0])
            entry["probability_96"] = float(p)
            entry["gap_pp"] = float(100 * (y[0] - rate))
            # No extrapolation and no interval from a selected subset of draws.
            if np.all(keep):
                q = (u - a) / (b - a)
                gap = 100 * (y - (r + q * (t - r)))
                entry["interval_pp"] = np.percentile(gap[1:], [2.5, 97.5]).tolist()
        out[tier] = entry
    return out


def summarize(rows):
    from itertools import product

    import numpy as np

    from .report import DRAWS, SEEDS, bootstrap

    tasks = {t["id"]: t["domain"] for t in read(BASE / "data" / "test.json")}
    obs = defaultdict(dict)
    pair_keys = set(product(("medium", "large", "qwen"), SEEDS))
    for r in rows:
        if r["arm"] not in ARMS:
            continue
        need(r["domain"] == tasks[r["task"]], "wrong task")
        batch = obs[r["task"], r["arm"], int(r["cap"])]
        k = (r["tier"], int(r["seed"]))
        need(k not in batch, "repeated job")
        units, passed = int(r["charged_units"]), int(r["passed"])
        need(0 < units <= int(r["cap"]) and passed in (0, 1), "bad outcome")
        batch[k] = (units, passed)
    names = sorted(tasks)
    batches = list(product(names, ARMS, (48, 96)))
    need(set(batches) == set(obs), "incomplete tasks or caps")
    need(all(set(v) == pair_keys for v in obs.values()), "incomplete pair")
    # Each task has equal weight. Paired, domain-stratified draws retain all
    # observed policies, both caps, every scorer and all seeds of a task.
    x = np.array([list(obs[k].values()) for k in batches], dtype=float)
    means = x.mean(axis=1).reshape(len(names), -1)
    w = bootstrap([tasks[n] for n in names])
    obs_and_draws = np.vstack((means.mean(axis=0), w @ means / len(names)))
    vals = obs_and_draws.reshape(DRAWS + 1, len(ARMS), 2, 2)
    costs = vals[:, :, :, 0]
    rates = vals[:, :, :, 1]
    target = costs[:, 0, :].mean(axis=1)
    base = rates[:, 0, :].mean(axis=1)
    output = {}
    for i, arm in enumerate(ARMS):
        lo, hi = costs[:, i, 0], costs[:, i, 1]
        need(np.all(lo < hi), "non-increasing realized costs")
        p = (target - lo) / (hi - lo)
        need(np.all((0 <= p) & (p <= 1)), "target outside supported interval")
        y = rates[:, i, 0] + p * (rates[:, i, 1] - rates[:, i, 0])
        gap = (base - y) * 100
        if arm == FOCAL:
            gap.fill(0.0)
        lower, upper = np.percentile(gap[1:], [2.5, 97.5])
        points = vals[0, i].tolist()
        a = max(points[0][0], vals[0, 0, 0, 0])
        b = min(points[1][0], vals[0, 0, 1, 0])
        edges = [
            (mixture(vals[0, 0], u)[1] - mixture(points, u)[1]) * 100 for u in (a, b)
        ]
        need(np.allclose(mixture(points, target[0]), (p[0], y[0])), "mixture error")
        output[arm] = {
            "observed_cost_rate_by_cap": points,
            "probability_96": float(p[0]),
            "projected_rate": float(y[0]),
            "transfer_minus_policy_pp": float(gap[0]),
            "lo_pp": float(lower),
            "hi_pp": float(upper),
            "common_spend_interval": [float(a), float(b)],
            "difference_at_endpoints_pp": [float(v) for v in edges],
        }
    return {
        "purpose": "post-hoc cap mixtures for restart comparisons at equal mean charges",
        "tasks": len(names),
        "resamples": DRAWS,
        "all_draws_within_support": True,
        "target_units": float(target[0]),
        "policies": output,
        "repeat_by_scorer": separate_scorers(names, obs, w),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "jobs", type=Path, nargs="?", default=BASE.parent / "results/jobs.csv"
    )
    f = p.parse_args().jobs
    with f.open() as stream:
        result = summarize(csv.DictReader(stream))
    result["jobs_sha256"] = hashfile(f)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
