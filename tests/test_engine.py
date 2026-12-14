import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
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
        self.assertEqual(result["remaining"], 25)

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
        self.assertEqual(run.view()["remaining"], 27)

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
        with sqlite3.connect(self.path) as db:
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
