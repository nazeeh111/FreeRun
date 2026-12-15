"""Capability-based execution. Only the owner constructs tools, providers and grants."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .ledger import Invalid, Journal, copy_json, digest

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}")
OPS = {
    "context": ("value",),
    "finish": (),
    "call": ("tool", "as"),
    "checkpoint": ("name",),
    "fork": ("name", "from"),
    "switch": ("name",),
    "fail": (),
    "return": (),
    "delegate": ("role", "goal", "name"),
    "reuse": ("id", "as"),
    "effect": ("name",),
    "reconcile": ("name",),
}
OPTIONAL = {
    "call": ("args", "uses"),
    "finish": ("answer", "take"),
    "delegate": ("from",),
    "return": ("note",),
    "fail": ("note",),
}
TREE = {"fork", "switch", "checkpoint", "reuse", "delegate", "return"}


def require(test, error):
    if not test:
        raise Invalid(error)


def name_ok(name):
    return type(name) is str and NAME.fullmatch(name) is not None


@dataclass(frozen=True)
class Tool:
    """A deterministic function and a trusted postcondition over JSON data only.

    Bump revision whenever implementation, environment or checker semantics change.
    run(sources, args, parents) -> value. check(sources, args, parents, value) -> bool.
    """

    revision: str
    sources: tuple[str, ...]
    run: Callable
    check: Callable
    cost: int = 1
    description: str = ""

    def spec(self):
        require(type(self.cost) is int and 0 <= self.cost < 10**9, "invalid tool cost")
        require(
            type(self.revision) is str
            and self.revision
            and type(self.sources) is tuple
            and all(name_ok(k) for k in self.sources),
            "invalid tool contract",
        )
        return {
            "revision": self.revision,
            "sources": list(self.sources),
            "cost": self.cost,
            "description": self.description,
        }


@dataclass(frozen=True)
class Effect:
    """One owner-authorized operation. Secrets live in the two callbacks only.

    The key is stable across restarts. Both callbacks return 'confirmed' only for
    authoritative success for this exact intent, otherwise the state stays unknown.
    """

    key: str
    payload: object
    send: Callable
    lookup: Callable

    def spec(self):
        require(
            type(self.key) is str and 0 < len(self.key) <= 256, "invalid operation key"
        )
        return digest([self.key, copy_json(self.payload)])


class Session:
    def __init__(self, path: str | Path, *, tools=None, effects=None):
        self.log = Journal(path)
        self.tools = dict(tools or {})
        self.effects = dict(effects or {})

    @classmethod
    def create(
        cls,
        path,
        instructions: str,
        inputs=None,
        *,
        budget=32,
        mode="free",
        tools=None,
        effects=None,
        roles=(),
    ):
        self = cls(path, tools=tools, effects=effects)
        require(type(budget) is int and 0 < budget <= 10**9, "invalid budget")
        require(
            type(instructions) is str and instructions.strip(), "instructions required"
        )
        require(mode in ("single", "free"), "invalid mode")
        inputs = copy_json({} if inputs is None else inputs)
        require(isinstance(inputs, dict), "inputs must be an object")
        roles = list(roles)
        require(
            all(name_ok(k) for k in [*inputs, *self.tools, *self.effects, *roles]),
            "invalid name",
        )
        require(
            len({e.key for e in self.effects.values()}) == len(self.effects),
            "duplicate operation key",
        )
        contracts = {k: t.spec() for k, t in self.tools.items()}
        require(
            all(set(t["sources"]) <= set(inputs) for t in contracts.values()),
            "missing source",
        )
        policy = copy_json(
            {
                "instructions": instructions,
                "budget": budget,
                "mode": mode,
                "roles": roles,
                "tools": contracts,
                "effects": {k: e.spec() for k, e in self.effects.items()},
            }
        )
        with self.log.open(create=True) as tx:
            tx.add("start", result={"policy": policy, "inputs": inputs})
        return self

    def _resolve(self, s, aid, *, check=False, cache=None):
        """Check the entire dependency closure, including tool and verifier versions."""
        if cache is None:
            cache = {}
        todo = [(aid, False)]
        while todo:
            ref, ready = todo.pop()
            if ref in cache:
                continue
            a = s["artifacts"].get(ref)
            require(a and digest(a) == ref, "unknown or damaged artifact")
            if not ready:
                todo.append((ref, True))
                todo.extend((parent, False) for parent in a["parents"].values())
                continue
            tool = self.tools.get(a["tool"])
            require(
                tool
                and a["contract"] == tool.spec() == s["policy"]["tools"].get(a["tool"]),
                "tool unavailable or contract changed",
            )
            src = {k: s["inputs"][k] for k in tool.sources}
            require(
                a["dependencies"] == {k: digest(v) for k, v in src.items()},
                "dependency changed",
            )
            if check:
                parents = {k: cache[v] for k, v in a["parents"].items()}
                self._verify(tool, src, a["args"], parents, a["value"])
            cache[ref] = a["value"]
        return cache[aid]

    @staticmethod
    def _verify(tool, src, args, parents, value):
        try:
            valid = tool.check(*[copy_json(x) for x in (src, args, parents, value)])
        except Exception:  # noqa: BLE001 - keep private adapter failures out of the transcript
            raise Invalid("verifier error") from None
        require(valid is True, "verification failed")

    def _view(self, tx):
        s = tx.state
        policy = s["policy"]
        b = s["branches"][s["active"]]
        bindings, stale, cache = {}, [], {}
        for name, ref in b["bindings"].items():
            try:
                bindings[name] = self._resolve(s, ref, cache=cache)
            except Invalid:
                stale.append(name)
        last = next(
            (
                e
                for e in reversed(tx.events)
                if e["branch"] == s["active"] and e["kind"] != "model"
            ),
            None,
        )
        feedback = (
            {"kind": last["kind"], "error": (last["result"] or {}).get("error")}
            if last
            else None
        )
        return {
            "last": feedback,
            "instructions": policy["instructions"],
            "mode": policy["mode"],
            "remaining": policy["budget"] - s["spent"],
            "head": tx.head,
            "inputs": s["inputs"],
            "context": b["context"],
            "bindings": bindings,
            "references": {k: b["bindings"][k] for k in bindings},
            "stale": stale,
            "active": s["active"],
            "role": b["role"],
            "goal": b["goal"],
            "status": s["status"],
            "tools": policy["tools"],
            "roles": policy["roles"],
            "operations": sorted(
                set(OPS) - (TREE if policy["mode"] == "single" else set())
            ),
            "effects": {
                k: s["effects"].get(k, {}).get("status", "available")
                for k in policy["effects"]
            },
            "branches": {
                k: {"status": v["status"], "note": v.get("note", "")}
                for k, v in s["branches"].items()
            },
            "checkpoints": list(s["snapshots"]),
            "artifacts": {
                key: {"tool": a["tool"], "origins": s["origins"][key]}
                for key, a in s["artifacts"].items()
            },
            "final": s["final"],
        }

    def view(self):
        with self.log.open() as tx:
            return self._view(tx)

    def update_input(self, name, value):
        """Owner-only source refresh. Never exposed through step()."""
        value = copy_json(value)
        with self.log.open(write=True) as tx:
            s = tx.state
            require(
                s["status"] == "open" and name in s["inputs"], "cannot refresh input"
            )
            copy_json({**s["inputs"], name: value})
            tx.add("input", request={"name": name, "value": value})

    def _validate(self, q, s):
        require(
            type(q) is dict and type(q.get("op")) is str and q["op"] in OPS,
            "unknown action",
        )
        op = q["op"]
        require(not (s["policy"]["mode"] == "single" and op in TREE), "single attempt")
        fields = set(OPS[op])
        require(
            fields <= set(q) <= {"op", *fields, *OPTIONAL.get(op, ())},
            "invalid action fields",
        )
        for k in ("name", "role", "tool", "from", "as"):
            require(k not in q or name_ok(q[k]), "invalid name")
        for k in ("note", "goal", "id"):
            require(k not in q or type(q[k]) is str, "expected text")
        return op

    def _apply(self, tx, q, op, fee):
        s = tx.state
        b = s["branches"][s["active"]]
        name = q.get("name")
        result = {}
        if op == "checkpoint":
            require(name not in s["snapshots"], "checkpoint exists")
        elif op in ("fork", "delegate"):
            require(name not in s["branches"], "branch exists")
            if op == "delegate":
                require(q["role"] in s["policy"]["roles"], "role not granted")
            point = s["snapshots"].get(q["from"]) if "from" in q else b
            require(point is not None, "unknown checkpoint")
            for aid in point["bindings"].values():
                self._resolve(s, aid)
            result = {"active": name, "source": point.get("branch", s["active"])}
        elif op == "switch":
            require(
                s["branches"].get(name, {}).get("status") == "open",
                "branch unavailable",
            )
        elif op in ("fail", "return"):
            require(op != "return" or b["parent"] is not None, "no parent")
            other = [
                k
                for k, v in s["branches"].items()
                if k != s["active"] and v["status"] == "open"
            ]
            result = {
                "next": b["parent"] if b["parent"] in other else next(iter(other), None)
            }
        elif op == "reuse":
            result = {"id": q["id"], "origins": list(s["origins"][q["id"]])}
        elif op == "finish":
            require(
                all(e["status"] == "confirmed" for e in s["effects"].values()),
                "unresolved external action",
            )
            keys = q.get("take", [])
            require(
                type(keys) is list
                and all(name_ok(k) and k in b["bindings"] for k in keys),
                "unknown result",
            )
            result = {
                "answer": q.get("answer"),
                "artifacts": {k: b["bindings"][k] for k in keys},
            }
        tx.add(op, request=q, result=result, cost=fee)
        return result

    def _compute(self, s, q):
        tool = self.tools[q["tool"]]
        uses = q.get("uses", [])
        b = s["branches"][s["active"]]
        require(
            type(uses) is list and all(name_ok(k) and k in b["bindings"] for k in uses),
            "invalid parent",
        )
        refs = {k: b["bindings"][k] for k in uses}
        parents = {k: self._resolve(s, ref) for k, ref in refs.items()}
        src = {k: s["inputs"][k] for k in tool.sources}
        args = q.get("args", {})
        try:
            value = copy_json(tool.run(*[copy_json(x) for x in (src, args, parents)]))
        except Exception:  # noqa: BLE001 - keep private adapter failures out of the transcript
            raise Invalid("tool failed") from None
        self._verify(tool, src, args, parents, value)
        a = {
            "tool": q["tool"],
            "contract": tool.spec(),
            "args": args,
            "value": value,
            "dependencies": {k: digest(v) for k, v in src.items()},
            "parents": refs,
        }
        return {"id": digest(a), "artifact": a}

    def step(self, request, *, expected_head=None):
        """Apply a JSON model decision. Invalid actions also spend a turn."""
        return self._dispatch(request, expected_head=expected_head)

    def _dispatch(self, request, ticket=None, expected_head=None):
        work = None
        with self.log.open(write=True) as tx:
            s = tx.state
            fee = 0 if ticket else 1
            if ticket and tx.head != ticket:
                tx.add("rejected", result={"error": "view changed during model call"})
                return {"error": "view changed during model call"}
            if s["status"] != "open" or s["spent"] + fee > s["policy"]["budget"]:
                return {"error": "task closed or budget exhausted"}
            q = None
            try:
                require(
                    expected_head is None or tx.head == expected_head,
                    "stale observation",
                )
                q = copy_json(request)
                op = self._validate(q, s)
                if op == "call":
                    tool = self.tools.get(q["tool"])
                    require(
                        tool and tool.spec() == s["policy"]["tools"].get(q["tool"]),
                        "tool not granted",
                    )
                    require(
                        s["spent"] + fee + tool.cost + 1 <= s["policy"]["budget"],
                        "tool exceeds budget",
                    )
                    tx.add(
                        "dispatch",
                        request=q,
                        result={"checks": 1, "tool_cost": tool.cost},
                        cost=fee + tool.cost + 1,
                    )
                    work = ("call", tx.head)
                elif op == "reuse" or (op == "finish" and q.get("take")):
                    if op == "reuse":
                        refs = [q["id"]]
                    else:
                        keys = q["take"]
                        bindings = s["branches"][s["active"]]["bindings"]
                        require(
                            type(keys) is list
                            and all(name_ok(k) and k in bindings for k in keys),
                            "unknown result",
                        )
                        require(
                            all(
                                e["status"] == "confirmed"
                                for e in s["effects"].values()
                            ),
                            "unresolved external action",
                        )
                        refs = [bindings[k] for k in keys]
                    closure = {}
                    for ref in refs:
                        self._resolve(s, ref, cache=closure)
                    require(
                        s["spent"] + fee + len(closure) <= s["policy"]["budget"],
                        "validation exceeds budget",
                    )
                    tx.add(
                        "validation",
                        request=q,
                        result={"checks": len(closure)},
                        cost=fee + len(closure),
                    )
                    work = ("validation", tx.head, refs)
                elif op in ("effect", "reconcile"):
                    name = q["name"]
                    adapter = self.effects.get(name)
                    require(
                        adapter and adapter.spec() == s["policy"]["effects"].get(name),
                        "operation not granted",
                    )
                    old = s["effects"].get(name)
                    if old is not None and (
                        op == "effect" or old["status"] == "confirmed"
                    ):
                        tx.add("duplicate", request=q, result=old, cost=fee)
                        return old
                    if op == "effect":
                        tx.add(
                            "intent", request=q, result={"status": "unknown"}, cost=fee
                        )
                    else:
                        require(old is not None, "no prior intent")
                        tx.add("lookup", request=q, cost=fee)
                    work = (op, adapter)
                else:
                    return self._apply(tx, q, op, fee)
            except Invalid as e:
                tx.add("rejected", request=q, result={"error": str(e)}, cost=fee)
                return {"error": str(e)}
        # The intent/debit is durable before any dispatch, including a failing call.
        if work[0] == "validation":
            cache = {}
            error = None
            try:
                for ref in work[2]:
                    self._resolve(s, ref, check=True, cache=cache)
            except Invalid as e:
                error = str(e)
            with self.log.open(write=True) as tx:
                if tx.head != work[1]:
                    error = "state changed during validation"
                if error:
                    tx.add(
                        "rejected",
                        request=q,
                        result={"error": error},
                        branch=s["active"],
                    )
                    return {"error": error}
                return self._apply(tx, q, op, 0)
        if work[0] == "call":
            try:
                result = self._compute(s, q)
            except Invalid as e:
                result = {"error": str(e)}
            with self.log.open(write=True) as tx:
                if tx.head != work[1]:
                    result = {"error": "state changed during dispatch"}
                tx.add(
                    "rejected" if "error" in result else "verified",
                    request=q,
                    result=result,
                    branch=s["active"],
                )
            return result
        return self._deliver(q, work[1], s["active"])

    def _deliver(self, q, adapter, branch):
        fn = adapter.send if q["op"] == "effect" else adapter.lookup
        try:
            status = fn(adapter.key, copy_json(adapter.payload))
            confirmed = type(status) is str and status == "confirmed"
        except Exception:  # noqa: BLE001 - keep private adapter failures out of the transcript
            confirmed = False
        with self.log.open(write=True) as tx:
            old = tx.state["effects"][q["name"]]["status"]
            result = {"status": "confirmed" if confirmed else old}
            tx.add("receipt", request=q, result=result, branch=branch)
            return result

    def reconcile(self, name):
        """Owner-only readback, including after exhaustion. No permission to resend."""
        with self.log.open(write=True) as tx:
            adapter = self.effects.get(name)
            s = tx.state
            require(
                adapter and adapter.spec() == s["policy"]["effects"].get(name),
                "operation not granted",
            )
            require(name in s["effects"], "no prior intent")
            if s["effects"][name]["status"] == "confirmed":
                return s["effects"][name]
            q = {"op": "reconcile", "name": name}
            tx.add("lookup", request=q, result={"owner": True})
        return self._deliver(q, adapter, s["active"])

    def run(self, model: Callable, *, delegates=None):
        """Drive the loop. A callback gets a fresh view, returns one JSON action.

        The fixed per-turn debit is committed before invoking a model. A concurrent
        host change invalidates outstanding decisions. Callbacks own any private I/O.
        """
        delegates = dict(delegates or {})
        while True:
            with self.log.open(write=True) as tx:
                view = self._view(tx)
                if view["status"] != "open" or view["remaining"] < 1:
                    return view
                tx.add(
                    "model", result={"role": view["role"], "view": digest(view)}, cost=1
                )
                ticket = tx.head
            try:
                request = delegates.get(view["role"], model)(view)
            except Exception:  # noqa: BLE001 - keep private adapter failures out of the transcript
                request = None
            self._dispatch(request, ticket=ticket)
