import json
import tempfile
import unittest
from pathlib import Path

from bench.campaign import bind, check_record, expected_lock, validate_protocol
from bench.domain import execute
from bench.model import assign
from freerun.ledger import digest


class Study(unittest.TestCase):
    def test_repeated(self):
        x = [
            [
                str(i),
                "customer",
                i < 2,
                "sale" if i < 2 else "refund",
                "E" if i < 2 else "W",
                2 if i < 2 else 4,
            ]
            for i in range(4)
        ]
        for i in range(64):
            self.assertIsInstance(execute("automation", i, x), dict)
        self.assertEqual(execute("automation", 56, x), {"customer": "mail"})
        self.assertEqual(execute("automation", 15, x), {"customer": -8})

    def test_assign(self):
        rows = [[-0.1, -1] + [-100.0] * 62, [-0.3, -4] + [-100.0] * 62]
        self.assertEqual(assign(rows, [set(), set()], {}), {0: 1, 1: 0})
        self.assertEqual(assign(rows, [{1}, set()], {}), {0: 0, 1: 1})

    def test_shard_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            m = {"tasks": "A", "weights": "W", "selector": "native", "shards": 2}
            c = bind(Path(folder), m)
            self.assertEqual(bind(Path(folder), m), c)
            for field in m:
                with self.assertRaises(RuntimeError):
                    bind(Path(folder), {**m, field: "other"})
            row = {
                "contract": c,
                "task": "x",
                "arm": "a",
                "tier": "t",
                "seed": 1,
                "cap": 10,
            }
            row["seal"] = digest(row)
            check_record(row, "x.t.a.1.10", c)
            with self.assertRaises(RuntimeError):
                check_record(row, "x.t.a.1.10", "other")
            with self.assertRaises(RuntimeError):
                check_record({**row, "spent": 999}, "x.t.a.1.10", c)

    def test_freeze(self):
        base = Path(__file__).resolve().parents[1] / "bench" / "data"
        if not (base / "freeze.json").exists():
            self.skipTest("preparation")
        lock = json.loads((base / "freeze.json").read_text())
        # The freeze pins measured sources. A later engine release can still audit its stored data.
        if expected_lock() != lock:
            self.skipTest("run frozen replication on the study commit")
        validate_protocol(lock)
        for field in ["selector", "tasks", "seeds", "arms"]:
            with self.assertRaises(RuntimeError):
                validate_protocol({**lock, field: None})
        with self.assertRaises(RuntimeError):
            validate_protocol({**lock, "weights": {"large": "changed"}})
