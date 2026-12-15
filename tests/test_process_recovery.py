"""A process can disappear on either side of a provider's durable write."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from freerun import Effect, Session, replay
from freerun.ledger import encode

CHILD = """
import os, sys
from pathlib import Path
from freerun import Effect, Session
from freerun.ledger import encode

def dispatch(key, data):
    if sys.argv[3] == "after":
        with Path(sys.argv[2]).open("x") as sink:
            sink.write(encode([key, data]))
            sink.flush()
            os.fsync(sink.fileno())
    # The child exits without a receipt and without Python finalization.
    os._exit(42)

adapter = Effect("case-17", {"batch": 17}, dispatch, None)
job = Session.create(
    sys.argv[1], "Record a local batch.", budget=4, effects={"save": adapter}
)
job.step({"op":"effect","name":"save"})
"""


class ProcessRecovery(unittest.TestCase):
    def test_both_crash_windows(self):
        for window in ("before", "after"):
            with self.subTest(window=window), tempfile.TemporaryDirectory() as folder:
                self._check_crash(window, folder)

    def _check_crash(self, window, folder):
        journal = Path(folder) / "job.sqlite"
        sink = Path(folder) / "delivery.json"
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
        run = subprocess.run(
            [sys.executable, "-c", CHILD, journal, sink, window],
            env=env,
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(run.returncode, 42, run.stderr)
        record = replay(journal)
        self.assertEqual([e["kind"] for e in record["events"]], ["start", "intent"])
        self.assertEqual(record["state"]["spent"], 1)
        self.assertEqual(sink.exists(), window == "after")
        sends = []

        def lookup(key, data):
            if sink.exists() and sink.read_text() == encode([key, data]):
                return "confirmed"
            return "unknown"

        def send(*args):
            sends.append(args)
            return "confirmed"

        adapter = Effect("case-17", {"batch": 17}, send, lookup)
        job = Session(journal, effects={"save": adapter})
        self.assertEqual(
            job.step({"op": "effect", "name": "save"})["status"], "unknown"
        )
        self.assertFalse(sends)
        status = job.step({"op": "reconcile", "name": "save"})["status"]
        answer = job.step({"op": "finish", "answer": "recorded"})
        if window == "after":
            self.assertEqual(status, "confirmed")
            self.assertEqual(answer["answer"], "recorded")
        else:
            self.assertEqual(status, "unknown")
            self.assertEqual(answer, {"error": "unresolved external action"})
            self.assertIsNone(job.view()["final"])
        self.assertEqual(job.view()["remaining"], 0)
        self.assertEqual(job.reconcile("save")["status"], status)
        self.assertFalse(sends)
        self.assertEqual(sink.exists(), window == "after")
        self.assertEqual(
            sum(e["kind"] == "intent" for e in replay(journal)["events"]), 1
        )
