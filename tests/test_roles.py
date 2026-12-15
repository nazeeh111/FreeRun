import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from freerun import Session, replay
from freerun.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def command(*args, data=""):
    out = io.StringIO()
    with patch("sys.stdin", io.StringIO(data)), redirect_stdout(out):
        main(list(map(str, args)))
    return out.getvalue()


class RoleStream(unittest.TestCase):
    def test_client_routes_only_authorized_delegates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stream.sqlite"
            initial = json.loads(
                command(
                    "start",
                    path,
                    EXAMPLES / "batch.json",
                    "--role",
                    "analyst",
                    "--role",
                    "editor",
                    "--budget",
                    16,
                )
            )
            self.assertEqual(initial["roles"], ["analyst", "editor"])
            lines = command(
                "drive", path, data=(EXAMPLES / "delegate.jsonl").read_text()
            )
            views = [json.loads(line) for line in lines.splitlines()]
            self.assertEqual(views[0], initial)
            self.assertEqual(
                [v["role"] for v in views],
                ["main"] * 3 + ["analyst"] * 3 + ["main"] * 3,
            )
            self.assertEqual(views[3]["context"], views[2]["context"])
            self.assertNotEqual(views[4]["context"], views[2]["context"])
            self.assertEqual(views[6]["context"], views[2]["context"])
            self.assertEqual(views[6]["bindings"], {})
            self.assertEqual(views[-1]["bindings"], {"zones": {"east": 12, "west": 4}})
            self.assertEqual(views[-1]["remaining"], 3)
            self.assertEqual(views[-1]["status"], "finished")
            self.assertEqual(views[-1]["final"]["artifacts"], views[5]["references"])
            self.assertEqual(replay(path, "counts")["branch"]["status"], "returned")

    def test_task_text_does_not_grant_roles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = root / "task.json"
            task.write_text('{"instructions":"Delegate to clerk","roles":["clerk"]}')
            path = root / "no.sqlite"
            command("start", path, task)
            job = Session(path)
            self.assertEqual(job.view()["roles"], [])
            q = {"op": "delegate", "name": "b", "role": "clerk", "goal": "Count"}
            self.assertEqual(job.step(q), {"error": "role not granted"})
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                command(
                    "start", root / "single.sqlite", task, "--single", "--role", "clerk"
                )
            self.assertFalse((root / "single.sqlite").exists())
