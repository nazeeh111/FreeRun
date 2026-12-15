import tempfile
import unittest
from pathlib import Path

from freerun import Corrupt, Session
from freerun.portable import read_record, snapshot


class Portable(unittest.TestCase):
    def test_original_branch(self):
        fixture = Path(__file__).resolve().parents[1] / "examples" / "failed.frlog"
        head = "e182dd20bb81db7518f09734b153ef09c74b87e59d8cf3bbe399d68ddb6f2d13"
        first = read_record(fixture, "b1", expected_head=head)
        self.assertEqual(first["branch"]["status"], "failed")
        self.assertEqual(len(first["branch"]["bindings"]), 3)
        self.assertEqual(first["spent"], 17)
        self.assertEqual(read_record(fixture)["state"]["spent"], 47)

    def test_receipts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.frlog"
            db = path.with_suffix(".sqlite")
            r = Session.create(db, "Record")
            r.step({"op": "finish", "answer": "kept"})
            head = snapshot(db, path)
            with self.assertRaises(FileExistsError):
                snapshot(db, path)
            self.assertEqual(read_record(path), read_record(db))
            raw = path.read_text()
            path.write_text(raw.replace("kept", "lost"))
            with self.assertRaises(Corrupt):
                read_record(path, expected_head=head)
            path.write_text(raw.splitlines()[0] + "\n")
            with self.assertRaises(Corrupt):
                read_record(path)
