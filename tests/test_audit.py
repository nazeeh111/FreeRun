"""Independent small acceptance patterns for the two sweep tariffs."""

import itertools
import unittest

from analysis.audit import reprice


def trace(first, cap, rate):
    left = cap - 1
    rows = []
    for n in range(1, 10):
        builds = sum(n <= t for t in first)
        cost = 1 + builds * 4 + (4 - builds) * rate
        if left < cost + 5:
            break
        rows.append([(i, 10 * i + min(t, n), n >= t) for i, t in enumerate(first)])
        left -= cost
        if max(first) == n:
            return rows, cap - left + 5, [10 * i + t for i, t in enumerate(first)]
        left -= 1
    return rows, cap - left + 1, [None] * 4


class Tariff(unittest.TestCase):
    def test_first_acceptance(self):
        for cap in (48, 96):
            gains = set()
            for first in itertools.product(range(1, 9), repeat=4):
                low, spend, decision = trace(first, cap, 2)
                self.assertEqual(reprice(low, cap, 2), (len(low), spend, decision))
                for rate in (3, 4):
                    full, cost, selection = trace(first, cap, rate)
                    self.assertEqual(
                        reprice(low, cap, rate), (len(full), cost, selection)
                    )
                    if None not in selection:
                        self.assertEqual(decision, selection)
                    if rate == 4 and selection != decision:
                        gains.add(tuple(sorted(first)))
            if cap == 48:
                self.assertEqual(gains, {(1, 1, 1, 3)})
            self.assertTrue(gains)
