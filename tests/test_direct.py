import json
import tempfile
import unittest
from pathlib import Path

from analysis.direct import BASE, verify


class DirectExample(unittest.TestCase):
    def test_recover_reserved_call(self):
        journal = BASE / "examples/model.frlog"
        receipt = BASE / "results/direct-engine.json"
        totals = verify(journal, receipt)
        self.assertFalse(totals["verified"])
        self.assertEqual(totals["charged_units"], 12)
        self.assertEqual(totals["complete_prompts_checked"], 11)
        self.assertEqual(totals["turns_with_unknown_usage"], 1)
        self.assertEqual(totals["distinct_response_digests"], 2)
        self.assertEqual(totals["known_usage"]["output_tokens"], 704)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "copy.json"
            for k, v, msg in (
                ("status", "finished", "stop state"),
                ("resume_head", "0" * 64, "missing interrupted turn"),
                ("calls_without_usage", 0, "missing usage"),
                ("verified", True, "grade mismatch"),
            ):
                with self.subTest(k=k):
                    data = json.loads(receipt.read_text())
                    data[k] = v
                    path.write_text(json.dumps(data))
                    with self.assertRaisesRegex(ValueError, msg):
                        verify(journal, path)
            data = json.loads(receipt.read_text())
            data["calls"][1]["prompt_sha256"] = "0" * 64
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "different prompt"):
                verify(journal, path)
