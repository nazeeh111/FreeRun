"""Deterministic calibration of the paired estimator. No test submissions or grades."""

from itertools import product

import numpy as np

from bench.campaign import ARMS, BASE, BUDGETS, TIERS, read

from .report import SEEDS, SUMS, comparisons


def main():
    tasks = read(BASE / "data" / "test.json")
    rows = []
    for task, tier, seed, cap, arm in product(tasks, TIERS, SEEDS, BUDGETS, ARMS):
        # The reference contrast is 25 points, with 30 independent positive tasks.
        # The budget indicator is independent of the primary contrast.
        outcome = int(
            (arm == "salvage" and int(task["id"].split("-")[-1]) < 10)
            or (arm == "native" and cap == 96)
        )
        r = dict.fromkeys(SUMS, 0)
        r.update(
            task=task["id"],
            domain=task["domain"],
            arm=arm,
            tier=tier,
            cap=cap,
            seed=seed,
            price3=outcome,
            passed=outcome,
        )
        rows.append(r)
    levels, effects = comparisons(rows)
    primary = effects[0]
    assert primary["delta_pp"] == 25
    assert primary["tasks"] == 120 and primary["wins"] == 540 and primary["losses"] == 0
    assert primary["lo_pp"] < 20 and primary["hi_pp"] > 30
    native = next(
        c for c in effects if c["group"] == "all" and c["contrast"] == "native"
    )
    assert native["delta_pp"] == native["lo_pp"] == native["hi_pp"] == 100
    for level in levels:
        assert np.isclose(level["any3"], level["all3"]) and np.isclose(
            level["rate"], level["all3"]
        )
    print("known 25 point contrast and 100 point budget effect verified", primary)


if __name__ == "__main__":
    main()
