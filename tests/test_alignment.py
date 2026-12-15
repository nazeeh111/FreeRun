import itertools
import unittest

from analysis.alignment import certificate, charge


class Alignment(unittest.TestCase):
    def test_cannot_skip_conflicts(self):
        steps = [[0, 1], [2], [3, 4], [5]]
        self.assertTrue(certificate(steps, [x + [6] for x in steps]))
        # The observed sequence skipped a proposal that a different order
        # could have attempted, so the conservative test must withhold a claim.
        self.assertFalse(certificate(steps, [[2, 0, 1], *steps[1:]]))
        conflict = [[2, 1], *steps[1:]]
        self.assertFalse(certificate(conflict, conflict))
        self.assertFalse(certificate([[], *steps[1:]], steps))

    def test_price_identity(self):
        for counts in itertools.product(range(1, 8), repeat=4):
            for price in (2, 3, 4):
                total = 1
                for r in range(1, max(counts) + 1):
                    total += 1 + sum(4 if r <= n else price for n in counts)
                    total += 1 if r < max(counts) else 5
                self.assertEqual(total, charge(counts, price))
            self.assertGreater(charge(counts, 2), 4 * sum(counts) + 5)
