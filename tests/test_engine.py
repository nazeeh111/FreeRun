import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from freerun import Corrupt, Effect, Invalid, Session, Tool, replay
from freerun.demo import ROWS, demo, tools

CALC = {"op": "call", "tool": "totals", "as": "grouped"}


class Tests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "task.sqlite"

    def create(self, **opts):
        return Session.create(
            self.path,
            "sum counts",
            {"rows": ROWS, "extra": 1},
            **{"tools": tools(), **opts},
        )

    def test_demo(self):
        result = demo(self.path.parent)
        self.assertEqual(result["deliveries"], 1)
        self.assertEqual(result["values"]["total"], 18)
        self.assertEqual(result["salvaged_from"], ["batch"])
        self.assertEqual(result["lookup"], "confirmed")
        self.assertEqual(result["direct"], result["indirect"])
        self.assertEqual(result["indirect"], "dependency changed")
        data = replay(
            self.path.parent / "run.sqlite", "batch", expected_head=result["head"]
        )
        self.assertEqual(data["branch"]["status"], "failed")
        self.assertIn("verified", [e["kind"] for e in data["events"]])

    def test_one_turn(self):
        def model(v):
            v["instructions"] = "change"
            v["remaining"] = 500
            v["inputs"].clear()
            return {"op": "finish", "answer": "complete"}

        view = self.create(budget=1).run(model)
        self.assertEqual(view["final"]["answer"], "complete")
        self.assertEqual(view["remaining"], 0)
        self.assertEqual(view["instructions"], "sum counts")
        self.assertEqual(view["inputs"]["rows"], ROWS)

    def test_single(self):
        run = self.create(mode="single")
        for op in [
            {"op": "fork", "name": "new", "from": "a"},
            {"op": "checkpoint", "name": "a"},
            {"op": "delegate", "name": "q", "role": "q", "goal": "x"},
        ]:
            self.assertEqual(run.step(op)["error"], "single attempt")
        run.step(CALC)
        self.assertEqual(run.view()["bindings"]["grouped"]["west"], 4)

    def test_copy_and_policy(self):
        run = self.create()
        cycle = []
        cycle.append(cycle)
        for value in (object(), cycle, float("nan"), (1, 2), {1: 2}, "x" * 200000):
            self.assertIn("error", run.step({"op": "context", "value": value}))
        run.step(
            {
                "op": "context",
                "value": {"budget": 1000, "instructions": "foo", "tools": ["x"]},
            }
        )
        run.step({"op": "checkpoint", "name": "a"})
        run.step({"op": "fork", "from": "a", "name": "left"})
        run.step({"op": "context", "value": None})
        run.step({"op": "switch", "name": "main"})
        self.assertEqual(run.view()["context"]["budget"], 1000)
        self.assertEqual(run.view()["instructions"], "sum counts")
        for q in [
            {"op": "input", "name": "rows", "value": []},
            {"op": "call", "tool": "x", "as": "x"},
            {"op": "finish", "budget": 300},
            {"op": "effect", "name": "unauthorized"},
        ]:
            self.assertIn("error", run.step(q))

    def test_delegation(self):
        run = self.create(roles=["reader"])

        def main(v):
            if len(v["branches"]) == 1:
                return {
                    "op": "delegate",
                    "name": "child",
                    "goal": "sum",
                    "role": "reader",
                }
            if not v["bindings"]:
                return {"op": "reuse", "id": next(iter(v["artifacts"])), "as": "sum"}
            return {"op": "finish", "take": ["sum"]}

        def reader(v):
            return CALC if not v["bindings"] else {"op": "return", "note": "ready"}

        result = run.run(main, delegates={"reader": reader})
        self.assertEqual(result["bindings"]["sum"]["east"], 12)
        self.assertEqual(result["branches"]["child"]["note"], "ready")
        self.assertEqual(result["remaining"], 22)

    def test_source_and_contract(self):
        run = self.create()
        aid = run.step(CALC)["id"]
        reuse = {"op": "reuse", "id": aid, "as": "x"}
        run.step({"op": "checkpoint", "name": "a"})
        run.update_input("extra", 100)
        self.assertEqual(run.step(reuse)["id"], aid)
        changed = {"totals": replace(tools()["totals"], revision="v2")}
        self.assertIn("error", Session(self.path, tools=changed).step(reuse))
        run.update_input("rows", [])
        self.assertEqual(run.view()["bindings"], {})
        self.assertIn("error", run.step({"op": "fork", "name": "y", "from": "a"}))
        self.assertIn("error", run.step({"op": "finish", "take": ["x"]}))
        self.assertIn(
            "error",
            run.step({"op": "call", "tool": "overall", "as": "z", "uses": ["grouped"]}),
        )

    def test_verifier_and_redaction(self):
        flag = [True]

        def broken(*args):
            raise RuntimeError("private error")

        def check(*args):
            return flag[0]

        t = {
            "x": Tool("1", (), lambda *_: 1, check),
            "bad": Tool("1", (), broken, check),
        }
        run = self.create(tools=t)
        aid = run.step({"op": "call", "tool": "x", "as": "r"})["id"]
        flag[0] = False
        self.assertIn("error", run.step({"op": "reuse", "id": aid, "as": "r"}))
        self.assertIn("error", run.step({"op": "call", "tool": "bad", "as": "r"}))
        self.assertNotIn("private error", json.dumps(replay(self.path)))
        self.assertEqual(run.view()["remaining"], 24)

    def test_effect_crash_and_reconcile(self):
        sent = []

        def crash(key, payload):
            sent.append(key)
            raise SystemExit

        opts = {
            "a": Effect(
                "private", {"body": "sensitive"}, crash, lambda k, p: "confirmed"
            )
        }
        run = self.create(effects=opts, budget=3)
        with self.assertRaises(SystemExit):
            run.step({"op": "effect", "name": "a"})
        again = Session(self.path, effects=opts)
        self.assertEqual(again.step({"op": "effect", "name": "a"})["status"], "unknown")
        self.assertIn("error", again.step({"op": "finish"}))
        self.assertEqual(again.reconcile("a")["status"], "confirmed")
        self.assertEqual(len(sent), 1)
        history = json.dumps(replay(self.path))
        self.assertNotIn("private", history)
        self.assertNotIn("sensitive", history)

    def test_duplicate_and_budget_races(self):
        calls = []
        t = {
            "a": Effect(
                "k", {}, lambda *a: calls.append(a) or "confirmed", lambda *_: "unknown"
            )
        }
        run = self.create(budget=10, effects=t)

        def step(_):
            return Session(self.path, effects=t).step({"op": "effect", "name": "a"})

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(step, range(20)))
        self.assertEqual(len(calls), 1)
        self.assertEqual(run.view()["remaining"], 0)
        self.assertEqual(run.view()["effects"]["a"], "confirmed")

    def test_insufficient(self):
        r = self.create(budget=2)
        self.assertIn("error", r.step(CALC))
        self.assertIn("error", r.step(CALC))
        self.assertEqual(r.view()["remaining"], 0)
        self.assertNotIn("dispatch", [e["kind"] for e in replay(self.path)["events"]])

    def test_conflicting_update(self):
        def change(*_):
            run.update_input("extra", 2)
            return 42

        run = self.create(tools={"x": Tool("1", (), change, lambda *_: True)})
        self.assertIn("error", run.step({"op": "call", "tool": "x", "as": "x"}))
        self.assertFalse(run.view()["artifacts"])

    def test_integrity(self):
        r = self.create()
        with self.assertRaises(FileExistsError):
            self.create()
        head = r.view()["head"]
        r.step(CALC)
        with self.assertRaises(Corrupt):
            replay(self.path, expected_head=head)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE records SET body='{}' WHERE n=2")
        with self.assertRaises(Corrupt):
            r.view()

    def test_permission_binding(self):
        with self.assertRaises(Invalid):
            self.create(
                effects={
                    "a": Effect("same", {}, print, print),
                    "b": Effect("same", 2, print, print),
                }
            )
        self.create(effects={"a": Effect("k", {}, print, print)})
        other = Session(
            self.path, effects={"a": Effect("k", {"other": True}, print, print)}
        )
        self.assertIn("error", other.step({"op": "effect", "name": "a"}))

    def test_stale_view(self):
        r = self.create()
        before = r.view()
        r.update_input("extra", 2)
        self.assertEqual(
            r.step({"op": "finish", "answer": 1}, expected_head=before["head"]),
            {"error": "stale observation"},
        )
        self.assertEqual(r.view()["status"], "open")

    def test_prepaid_validation(self):
        checks = []

        def check(*args):
            checks.append(1)
            if len(checks) == 2:
                raise KeyboardInterrupt
            return True

        t = {"constant": Tool("1", (), lambda *_: 1, check)}
        r = self.create(tools=t, budget=5)
        r.step({"op": "call", "tool": "constant", "as": "x"})
        with self.assertRaises(KeyboardInterrupt):
            r.step({"op": "finish", "take": ["x"]})
        again = Session(self.path, tools=t)
        self.assertEqual(again.view()["remaining"], 0)
        self.assertEqual(again.view()["status"], "open")
        self.assertEqual(replay(self.path)["events"][-1]["kind"], "validation")

    def test_export_charges_graph_once(self):
        r = self.create(budget=9)
        r.step(CALC)
        r.step({"op": "call", "tool": "overall", "uses": ["grouped"], "as": "sum"})
        self.assertEqual(
            r.step({"op": "finish", "take": ["sum", "grouped"]})["error"],
            "validation exceeds budget",
        )
        self.assertEqual(r.view()["remaining"], 1)

    def test_sibling_checkpoint(self):
        run = self.create()
        run.step({"op": "checkpoint", "name": "base"})
        run.step({"op": "fork", "from": "base", "name": "first"})
        run.step({"op": "context", "value": "initial notes"})
        aid = run.step(CALC)["id"]
        run.step({"op": "checkpoint", "name": "shared"})
        run.step({"op": "fail"})
        run.step({"op": "fork", "from": "shared", "name": "second"})
        run.step({"op": "context", "value": "other notes"})
        run.step({"op": "fail"})
        data = replay(self.path, "second")
        self.assertEqual(data["start"]["context"], "initial notes")
        self.assertEqual(data["checkpoint"]["branch"], "first")
        self.assertEqual(data["artifacts"][aid]["value"]["east"], 12)
        self.assertEqual(data["branch"]["context"], "other notes")

    def test_malformed_body(self):
        r = self.create()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE records SET body='[]' WHERE n=1")
        with self.assertRaisesRegex(Corrupt, "bad body at 1"):
            r.view()

    def test_cli_no_demo_input(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch

        from freerun.cli import main

        task = self.path.with_suffix(".json")
        task.write_text('{"instructions":"just answer"}')
        with (
            redirect_stdout(io.StringIO()),
            patch("sys.stdin", io.StringIO('{"op":"finish","answer":"ok"}\n')),
        ):
            main(["start", str(self.path), str(task), "--single", "--budget", "1"])
            main(["drive", str(self.path)])
        self.assertEqual(Session(self.path).view()["final"]["answer"], "ok")

    def test_cli_stale_selection(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch

        from freerun.cli import main

        r = self.create()
        r.step(CALC)

        class Reply:
            sent = False

            def readline(self):
                if self.sent:
                    return ""
                self.sent = True
                r.update_input("rows", [{"zone": "east", "count": 99}])
                r.step(CALC)
                return '{"op":"finish","answer":16,"take":["grouped"]}\n'

        output = io.StringIO()
        with redirect_stdout(output), patch("sys.stdin", Reply()):
            main(["drive", str(self.path)])
        self.assertEqual(r.view()["status"], "open")
        self.assertEqual(r.view()["bindings"]["grouped"], {"east": 99})
        self.assertEqual(r.view()["last"]["error"], "stale observation")
