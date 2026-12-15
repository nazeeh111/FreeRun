import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from analysis.journals import original
from bench.campaign import BASE
from bench.runner import job
from freerun import Corrupt


class Readback(unittest.TestCase):
    def test_raw_journal_and_compact_actions_agree(self):
        base = BASE / "data"
        task = next(
            t
            for t in json.loads((base / "dev.json").read_bytes())
            if t["id"] == "dev-coding-006"
        )
        weights = json.loads((base / "large.json").read_bytes())
        with tempfile.TemporaryDirectory() as d:
            r = job(Path(d), task, "large", weights, "salvage", 17, 48)
            attempt = r["attempts"][0]
            directory = Path(d) / "0"
            self.assertEqual(
                original(r, task, attempt, directory), len(attempt["log"]) + 1
            )
            damaged = deepcopy(attempt)
            damaged["selected"][0] = None
            with self.assertRaisesRegex(ValueError, "different export"):
                original(r, task, damaged, directory)
            damaged = deepcopy(attempt)
            damaged["log"].pop()
            with self.assertRaisesRegex(ValueError, "different action trace"):
                original(r, task, damaged, directory)
            with self.assertRaises(Corrupt):
                original(r, task, {**attempt, "head": "0" * 64}, directory)
