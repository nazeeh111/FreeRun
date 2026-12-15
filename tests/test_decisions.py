import itertools
import math
import random
import tempfile
import unittest
from pathlib import Path

from analysis.decisions import replay_policy
from bench.campaign import BASE, read
from bench.model import assign
from bench.runner import job


class DecisionChecks(unittest.TestCase):
    def test_replay_uses_only_observed_prefix(self):
        data = BASE / "data"
        task = next(t for t in read(data / "dev.json") if t["id"] == "dev-coding-006")
        weights = read(data / "large.json")
        selector = read(data / "selector.json")
        with tempfile.TemporaryDirectory() as directory:
            for arm in ("native", "prefix", "salvage", "adaptive", "choice", "retry"):
                with self.subTest(arm=arm):
                    trial = job(
                        Path(directory) / arm,
                        task,
                        "large",
                        weights,
                        arm,
                        17,
                        48,
                        selector,
                    )
                    run = trial["attempts"][0]
                    # The audit never needs access to the terminal submission.
                    del run["selected"]
                    args = (task, weights, arm, task["id"] + "/17/0", selector, run)
                    self.assertEqual(replay_policy(*args), run["turns"])
                    first = next(e for e in run["log"] if e[0] == "dispatch")
                    first[3][1] = (first[3][1] + 1) % 64
                    with self.assertRaisesRegex(ValueError, "decision mismatch"):
                        replay_policy(*args)

    def test_constrained_search_matches_enumeration(self):
        # Enumerate every available assignment on a small alphabet, including
        # unavailable programs, tied scores and infeasible constraints.
        rng = random.Random(23)
        for iteration in range(100):
            scores = [[-rng.randrange(1, 10) for _ in range(64)] for _ in range(4)]
            allowed = [{i for i in range(6) if rng.random() < 0.7} for _ in range(4)]
            accepted = {0: 1} if iteration % 2 else {}
            unsolved = sorted(set(range(4)) - accepted.keys())
            rejected = [set(range(64)) - a for a in allowed]
            got = assign(scores, rejected, accepted)
            feasible = (
                sum(scores[i][code] for i, code in zip(unsolved, codes, strict=True))
                for codes in itertools.product(*(allowed[i] for i in unsolved))
                if len({*accepted.values(), *codes}) == 4
            )
            best = max(feasible, default=-math.inf)
            if got is None:
                self.assertEqual(best, -math.inf)
            else:
                self.assertEqual(sorted(got), unsolved)
                self.assertEqual(len({*accepted.values(), *got.values()}), 4)
                self.assertTrue(all(code in allowed[i] for i, code in got.items()))
                self.assertEqual(sum(scores[i][j] for i, j in got.items()), best)
