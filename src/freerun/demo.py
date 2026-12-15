"""Offline example with a separate provider database and a lost acknowledgement."""

import sqlite3
from contextlib import closing
from pathlib import Path

from .core import Effect, Session, Tool
from .ledger import encode, replay


def totals(inputs, args, parents):
    return {
        k: sum(row["count"] for row in inputs["rows"] if row["zone"] == k)
        for k in sorted({row["zone"] for row in inputs["rows"]})
    }


def check_totals(inputs, args, parents, result):
    expected = {}
    for row in inputs["rows"]:
        if type(row["count"]) is not int or type(row["zone"]) is not str:
            return False
        expected[row["zone"]] = expected.get(row["zone"], 0) + row["count"]
    return encode(expected) == encode(result)


def tools():
    return {
        "totals": Tool(
            "v1",
            ("rows",),
            totals,
            check_totals,
            cost=2,
            description="Sum integer counts by zone from rows.",
        ),
        "overall": Tool(
            "v1",
            (),
            lambda s, a, p: sum(p["grouped"].values()),
            lambda s, a, p, v: type(v) is int and v == sum(p["grouped"].values()),
            description="Sum the values in the grouped binding.",
        ),
    }


def provider(path):
    """A provider accepting one stable operation ID. Its connection never enters a snapshot."""

    def send(key, payload):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS deliveries(key TEXT PRIMARY KEY, data TEXT)"
            )
            db.execute("INSERT INTO deliveries VALUES (?, ?)", (key, encode(payload)))
        raise TimeoutError("provider committed before acknowledgement")

    def lookup(key, payload):
        with closing(sqlite3.connect(path)) as db, db:
            row = db.execute(
                "SELECT data FROM deliveries WHERE key=?", (key,)
            ).fetchone()
        return "confirmed" if row == (encode(payload),) else "unknown"

    return {
        "notify": Effect(
            "example:batch-19", {"batch": 19, "received": True}, send, lookup
        )
    }


ROWS = [
    {"zone": "east", "count": 7},
    {"zone": "west", "count": 4},
    {"zone": "east", "count": 5},
]


def demo(directory):
    """Demonstrate failure, salvage, invalidation, recomputation and readback."""
    directory = Path(directory)
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / "run.sqlite"
    target = directory / "provider.sqlite"
    if path.exists() or target.exists():
        raise FileExistsError("choose a new directory to preserve the previous run")
    opts = {"tools": tools(), "effects": provider(target)}
    run = Session.create(
        path,
        "Total the current batch by zone and acknowledge receipt once.",
        {"rows": ROWS},
        budget=30,
        **opts,
    )
    run.step({"op": "checkpoint", "name": "clean"})
    run.step({"op": "fork", "name": "batch", "from": "clean"})
    calc = {"op": "call", "tool": "totals", "as": "grouped"}
    aid = run.step(calc)["id"]
    # An incorrect assumption about the binding name fails the second stage.
    run.step({"op": "call", "tool": "overall", "as": "total", "uses": ["missing"]})
    run.step({"op": "fail", "note": "Cannot complete the downstream step"})
    reuse = {"op": "reuse", "id": aid, "as": "grouped"}
    imported = run.step(reuse)
    report = {"op": "call", "tool": "overall", "as": "total", "uses": ["grouped"]}
    previous = run.step(report)["id"]
    run.update_input("rows", [*ROWS, {"zone": "west", "count": 2}])
    stale = run.step(reuse)
    indirect = run.step({"op": "reuse", "id": previous, "as": "total"})
    run.step(calc)
    run.step(report)
    unknown = run.step({"op": "effect", "name": "notify"})
    resumed = Session(path, tools=tools(), effects=provider(target))
    blocked = resumed.step({"op": "effect", "name": "notify"})
    readback = resumed.step({"op": "reconcile", "name": "notify"})
    resumed.step({"op": "finish", "take": ["total", "grouped"]})
    final = resumed.view()
    with closing(sqlite3.connect(target)) as db, db:
        count = db.execute("SELECT count(*) FROM deliveries").fetchone()[0]
    return {
        "failed": replay(path, "batch")["branch"]["status"],
        "salvaged_from": imported["origins"],
        "direct": stale["error"],
        "indirect": indirect["error"],
        "initial": unknown["status"],
        "retry": blocked["status"],
        "lookup": readback["status"],
        "deliveries": count,
        "values": final["bindings"],
        "remaining": final["remaining"],
        "status": final["status"],
        "head": final["head"],
    }
