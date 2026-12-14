"""A single journal is authoritative. Branches never own a copy of it."""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

ZERO = "0" * 64
MAX_BYTES = 131072


class Invalid(ValueError):
    """A value has no supported copy semantics, or a request is invalid."""


class Corrupt(RuntimeError):
    """The execution record does not verify."""


def encode(value) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(value) -> str:
    return hashlib.sha256(encode(value).encode()).hexdigest()


def copy_json(value):
    """No pickle, user-defined copy hooks, stateful handles or ambiguous keys."""
    seen = set()
    nodes = 0

    def check(x, depth):
        nonlocal nodes
        nodes += 1
        if depth > 32 or nodes > 32768:
            raise Invalid("JSON shape limit")
        if type(x) in (str, int, bool, type(None)):
            if type(x) is str:
                x.encode("utf8")
            return
        if type(x) is float and math.isfinite(x):
            return
        if type(x) not in (dict, list) or id(x) in seen:
            raise Invalid("expected finite JSON tree")
        seen.add(id(x))
        if type(x) is dict:
            for k, v in x.items():
                if type(k) is not str:
                    raise Invalid("string keys required")
                check(k, depth + 1)
                check(v, depth + 1)
        else:
            for v in x:
                check(v, depth + 1)
        seen.remove(id(x))

    try:
        check(value, 0)
        raw = encode(value)
    except (ValueError, OverflowError, RecursionError) as exc:
        raise Invalid("unsupported JSON value") from exc
    if len(raw) > MAX_BYTES:
        raise Invalid("JSON byte limit")
    return json.loads(raw)


class Journal:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def open(self, *, create=False, write=False):
        """Serialize every admission before spending or dispatching."""
        if create:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        mode = "rw" if write or create else "ro"
        db = sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True, timeout=30)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE" if write or create else "BEGIN")
            if create:
                db.execute(
                    "CREATE TABLE records(n INTEGER PRIMARY KEY, body TEXT NOT NULL, sha TEXT NOT NULL)"
                )
            tx = Transaction(db)
            if not create and tx.n == 0:
                raise Corrupt("empty journal")
            yield tx
            db.commit()
        finally:
            db.close()

    def events(self, expected_head=None):
        with self.open() as tx:
            if expected_head is not None and tx.head != expected_head:
                raise Corrupt("head mismatch")
            return tx.events


class Transaction:
    def __init__(self, db):
        self.db = db
        self.events = []
        self.n, self.head = 0, ZERO
        self.state = {}
        for n, raw, sha in db.execute("SELECT n, body, sha FROM records ORDER BY n"):
            try:
                event = json.loads(raw)
                if type(event) is not dict:
                    raise ValueError("expected an event object")
                if encode(event) != raw:
                    raise ValueError("noncanonical event body")
            except (TypeError, ValueError, RecursionError) as e:
                raise Corrupt(f"bad body at {n}") from e
            if (
                n != self.n + 1
                or event.get("n") != n
                or event.get("prev") != self.head
                or digest(event) != sha
            ):
                raise Corrupt(f"broken journal at {n}")
            try:
                self._accept(event, sha)
            except (KeyError, TypeError, AttributeError, ValueError) as e:
                raise Corrupt(f"malformed event at {n}") from e

    def _accept(self, event, sha):
        self.n, self.head = event["n"], sha
        self.events.append(dict(event, sha=sha))
        fold(self.state, event)

    def add(self, kind, *, request=None, result=None, cost=0, branch=None):
        event = {
            "n": self.n + 1,
            "prev": self.head,
            "kind": kind,
            "at": time.time_ns(),
            "branch": branch or self.state.get("active", "main"),
            "request": request,
            "result": result,
            "cost": cost,
        }
        sha = digest(event)
        self.db.execute(
            "INSERT INTO records VALUES (?,?,?)", (event["n"], encode(event), sha)
        )
        self._accept(event, sha)
        return event


def fold(s, event):
    """Reconstruct the state solely from accepted events. Never run a tool on replay."""
    kind, q, r = event["kind"], event["request"], event["result"]
    if kind == "start":
        s.update(
            policy=r["policy"],
            inputs=dict(r["inputs"]),
            spent=0,
            active="main",
            branches={
                "main": {
                    "parent": None,
                    "role": "main",
                    "goal": "",
                    "context": [],
                    "bindings": {},
                    "status": "open",
                }
            },
            snapshots={},
            artifacts={},
            origins={},
            effects={},
            final=None,
            status="open",
        )
    cost = event["cost"]
    s["spent"] += cost
    if type(cost) is not int or cost < 0 or s["spent"] > s["policy"]["budget"]:
        raise Corrupt("invalid debit")
    b = s["branches"][event["branch"]]
    if kind == "context":
        b["context"] = q["value"]
    elif kind == "checkpoint":
        s["snapshots"][q["name"]] = {
            "branch": event["branch"],
            "context": b["context"],
            "bindings": dict(b["bindings"]),
        }
    elif kind in ("fork", "delegate"):
        point = s["snapshots"][q["from"]] if "from" in q else b
        name = q["name"]
        s["branches"][name] = {
            "parent": event["branch"],
            "role": q.get("role", b["role"]),
            "goal": q.get("goal", b["goal"]),
            "context": point["context"],
            "bindings": dict(point["bindings"]),
            "status": "open",
        }
        s["active"] = name
    elif kind == "switch":
        s["active"] = q["name"]
    elif kind in ("fail", "return"):
        b["status"] = "failed" if kind == "fail" else "returned"
        b["note"] = q.get("note", "")
        if r["next"] is None:
            s["status"] = "failed"
        else:
            s["active"] = r["next"]
    elif kind == "input":
        s["inputs"][q["name"]] = q["value"]
    elif kind == "verified":
        aid = r["id"]
        if aid != digest(r["artifact"]):
            raise Corrupt("bad artifact")
        s["artifacts"][aid] = r["artifact"]
        s["origins"].setdefault(aid, []).append(event["branch"])
        b["bindings"][q["as"]] = aid
    elif kind == "reuse":
        b["bindings"][q["as"]] = q["id"]
    elif kind in ("intent", "receipt"):
        s["effects"][q["name"]] = r
    elif kind == "finish":
        s["status"], b["status"], s["final"] = "finished", "finished", r
    elif kind not in (
        "start",
        "model",
        "rejected",
        "dispatch",
        "lookup",
        "duplicate",
        "validation",
    ):
        raise Corrupt(f"unknown event {kind}")


def replay(path, branch=None, *, expected_head=None):
    """Return an offline reconstruction, including the path leading to a child."""
    with Journal(path).open() as tx:
        if expected_head and tx.head != expected_head:
            raise Corrupt("head mismatch")
        if branch is None:
            return {"head": tx.head, "state": tx.state, "events": tx.events}
        if branch not in tx.state["branches"]:
            raise Invalid("unknown branch")
        lineage = []
        name = branch
        while name is not None:
            lineage.append(name)
            name = tx.state["branches"][name]["parent"]
        events = [
            e
            for e in tx.events
            if e["branch"] == branch
            or (e["kind"] in ("fork", "delegate") and e["request"]["name"] == branch)
        ]
        initial = {}
        # The creator and the author of the starting checkpoint may be different.
        for event in tx.events:
            fold(initial, event)
            if branch in initial["branches"]:
                break
        origin = events[0]["request"] or {}
        refs = set(initial["branches"][branch]["bindings"].values())
        for event in events:
            if event["kind"] in {"verified", "reuse"}:
                refs.add(event["result"]["id"])
        evidence = {}
        while refs:
            ref = refs.pop()
            a = tx.state["artifacts"][ref]
            evidence[ref] = a
            refs.update(set(a["parents"].values()) - evidence.keys())
        return {
            "head": tx.head,
            "lineage": lineage[::-1],
            "start": initial["branches"][branch],
            "checkpoint": initial["snapshots"].get(origin.get("from")),
            "sources_at_start": initial["inputs"],
            "source_updates": [
                e
                for e in tx.events
                if e["kind"] == "input" and events[0]["n"] < e["n"] <= events[-1]["n"]
            ],
            "artifacts": evidence,
            "branch": tx.state["branches"][branch],
            "events": events,
            "spent": sum(e["cost"] for e in events if e["branch"] == branch),
        }
