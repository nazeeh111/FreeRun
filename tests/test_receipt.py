import tempfile
import unittest
import xml.etree.ElementTree as xml
from pathlib import Path

from freerun import Session, replay
from freerun.demo import demo
from freerun.portable import read_record
from freerun.receipt import export, groups, render


class Receipt(unittest.TestCase):
    def test_recorded_charge_rows(self):
        base = Path(__file__).resolve().parents[1]
        data = read_record(base / "examples" / "failed.frlog")
        row_pairs = list(groups(data["events"]))
        self.assertEqual(len(row_pairs), 19)
        self.assertEqual(
            sum(a["cost"] + (b["cost"] if a is not b else 0) for a, b in row_pairs), 47
        )
        expected = (base / "examples" / "failed.svg").read_text()
        self.assertEqual(render(data), expected)
        root = xml.fromstring(expected)
        labels = list(root.itertext())
        self.assertEqual(labels.count("Imported"), 6)
        self.assertEqual(labels.count("Failed"), 2)
        self.assertIn("47 / 48 units", labels)
        with tempfile.TemporaryDirectory() as name:
            f = Path(name) / "export.svg"
            export(data, f)
            with self.assertRaises(FileExistsError):
                export(data, f)

    def test_control_and_effects(self):
        with tempfile.TemporaryDirectory() as name:
            demo(name)
            out = render(replay(Path(name) / "run.sqlite"))
            self.assertIn("Suppressed", out)
            self.assertIn("Confirmed", out)
            self.assertIn("dependency changed", out)
            self.assertNotIn("example:batch-19", out)
            xml.fromstring(out)

    def test_plain_text_and_partial(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "record.sqlite"
            session = Session.create(db, "Do not disclose this instruction")
            session.step({"op": "context", "value": "<script>anything</script>"})
            session.step({"op": "finish", "answer": "another private answer"})
            receipt = render(replay(db))
            xml.fromstring(receipt)
            for value in ("<script>", "private answer", "disclose"):
                self.assertNotIn(value, receipt)
        base = Path(__file__).resolve().parents[1]
        incomplete = render(read_record(base / "results" / "partial.frlog"))
        self.assertIn("Dispatch", incomplete)
        self.assertIn("Pending", incomplete)
        self.assertNotIn("Verified", incomplete)
