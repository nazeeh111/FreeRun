import csv
import json
import math
import unittest
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

from analysis.spending import ARMS, mixture
from bench.campaign import hashfile


class EqualSpending(unittest.TestCase):
    def test_support(self):
        segment = [(20, 0.2), (80, 0.6)]
        self.assertEqual(mixture(segment, 50), (0.5, 0.4))
        for v in (19, 81):
            with self.assertRaises(ValueError):
                mixture(segment, v)
        with self.assertRaises(ValueError):
            mixture([(10, 0.1), (10, 0.5)], 10)

    def test_no_extrapolation_or_dropped_bootstrap_draws(self):
        root = Path(__file__).resolve().parents[1] / "results"
        data = json.loads((root / "spending.json").read_bytes())["repeat_by_scorer"]
        self.assertGreater(
            data["qwen"]["transfer_mean"], data["qwen"]["repeated_support"][1]
        )
        self.assertIsNone(data["qwen"]["probability_96"])
        self.assertIsNone(data["qwen"]["gap_pp"])
        self.assertIsNone(data["large"]["interval_pp"])
        self.assertEqual(data["large"]["draws_outside_support"], 159)
        self.assertAlmostEqual(data["large"]["gap_pp"], 14.36, places=2)
        self.assertAlmostEqual(data["medium"]["gap_pp"], -3.86, places=2)
        self.assertTrue(data["medium"]["interval_pp"][1] < 0)

    def test_published_mixture_by_integer_totals(self):
        root = Path(__file__).resolve().parents[1] / "results"
        source = root / "jobs.csv"
        report = json.loads((root / "spending.json").read_text())
        self.assertEqual(report["jobs_sha256"], hashfile(source))
        totals = defaultdict(Counter)
        with source.open() as f:
            for row in csv.DictReader(f):
                k = (row["arm"], int(row["cap"]))
                totals[k].update(
                    n=1, units=int(row["charged_units"]), successes=int(row["passed"])
                )
        for v in totals.values():
            self.assertEqual(v["n"], 1080)
        u = Fraction(sum(totals["salvage", b]["units"] for b in [48, 96]), 2160)
        self.assertAlmostEqual(float(u), report["target_units"])
        for a in ARMS:
            small, big = totals[a, 48], totals[a, 96]
            q = (1080 * u - small["units"]) / (big["units"] - small["units"])
            self.assertTrue(0 <= q <= 1)
            y = ((1 - q) * small["successes"] + q * big["successes"]) / 1080
            r = report["policies"][a]
            self.assertTrue(math.isclose(q, r["probability_96"]))
            self.assertTrue(math.isclose(y, r["projected_rate"]))
            self.assertAlmostEqual(
                float(100 * (Fraction(811, 2160) - y)),
                r["transfer_minus_policy_pp"],
            )
