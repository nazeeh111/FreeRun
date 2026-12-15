import tempfile
import unittest
from pathlib import Path

from freerun import replay
from freerun.recovery import recover


class Pipeline(unittest.TestCase):
    def test_real_trace(self):
        trace = (
            Path(__file__).resolve().parents[1]
            / "results"
            / "freehand"
            / "tolerant.json"
        )
        with tempfile.TemporaryDirectory() as d:
            report = recover(d, trace)
            self.assertEqual(report["observed"], [-1, 0, 11])
            self.assertEqual(report["restored"], [-1, 0, 3, 11, 20])
            self.assertEqual(report["after_input_change"], [-1, 0, 3, 8, 11, 20])
            self.assertEqual(report["rejected"], "dependency changed")
            db = Path(d) / "run.sqlite"
            self.assertEqual(replay(db, "pipeline")["branch"]["status"], "failed")
            self.assertEqual(
                replay(db, expected_head=report["head"])["state"]["status"], "finished"
            )
