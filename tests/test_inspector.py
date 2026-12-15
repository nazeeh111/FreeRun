import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from html.parser import HTMLParser
from pathlib import Path

from freerun import Effect, Session, replay
from freerun.cli import main
from freerun.inspector import export, render
from freerun.receipt import render as svg


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.in_script = False
        self.ids = []
        self.urls = []

    def handle_starttag(self, tag, attrs):
        at = dict(attrs)
        if "id" in at:
            self.ids.append(at["id"])
        self.urls.extend(at[k] for k in ("src", "href") if k in at)
        self.in_script = tag == "script"
        if self.in_script:
            self.scripts.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script:
            self.scripts[-1] += data


class InspectorTests(unittest.TestCase):
    def test_self_contained_and_exact(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "run.sqlite"
            html = Path(folder) / "inspect.html"
            text = "Restore <item> & check </script> delimiters"
            r = Session.create(db, text, budget=1)
            r.step({"op": "finish", "answer": "résumé"})
            result = replay(db)
            export(result, html)
            with self.assertRaises(FileExistsError):
                export(result, html)
            self.assertEqual(html.read_text(), render(result))
            page = Page()
            page.feed(html.read_text())
            self.assertEqual(len(page.ids), len(set(page.ids)))
            self.assertFalse(page.urls)
            self.assertEqual(len(page.scripts), 2)
            parsed = json.loads(page.scripts[0])
            self.assertEqual(parsed[0]["result"]["policy"]["instructions"], text)
            self.assertEqual(parsed[-1]["sha"], result["head"])
            self.assertEqual(parsed[-1]["result"]["answer"], "résumé")
            self.assertEqual(int(parsed[-1]["at"]), result["events"][-1]["at"])

    def test_last_unit_and_unknown_effect(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "actions.sqlite"
            effect = Effect("task-2", {}, lambda *_: "unknown", lambda *_: "confirmed")
            run = Session.create(
                path, "__OUTCOME__", budget=1, effects={"post": effect}
            )
            run.step({"op": "effect", "name": "post"})
            data = replay(path)
            self.assertEqual(data["state"]["status"], "open")
            self.assertEqual(run.view()["remaining"], 0)
            for output in (render(data), svg(data)):
                self.assertIn("Budget exhausted / outcome unknown", output)
            self.assertIn('"instructions":"__OUTCOME__"', render(data))
            out = io.StringIO()
            with redirect_stdout(out):
                main(["inspect", str(path)])
            self.assertIn("budget exhausted / outcome unknown", out.getvalue())
            self.assertEqual(run.reconcile("post")["status"], "confirmed")
            html = render(replay(path))
            self.assertIn("Budget exhausted", html)
            self.assertNotIn("Budget exhausted / outcome unknown", html)
