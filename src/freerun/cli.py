import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .core import Session
from .demo import demo, tools
from .inspector import status_text
from .ledger import Corrupt, Invalid
from .portable import read_record, snapshot


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="freerun", description="Run and audit a budgeted task."
    )
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser(
        "demo", help="run an offline failure and recovery scenario"
    ).add_argument("directory")
    recovery = sub.add_parser(
        "recover", help="reconstruct and repair the recorded numeric pipeline"
    )
    recovery.add_argument("directory")
    recovery.add_argument("trace", type=Path)
    start = sub.add_parser("start", help="create a journal from a public JSON task")
    start.add_argument("path")
    start.add_argument("task", type=Path)
    start.add_argument("--budget", type=int, default=32)
    mode = start.add_mutually_exclusive_group()
    mode.add_argument(
        "--single", action="store_true", help="disable branching and delegation"
    )
    mode.add_argument(
        "--role",
        action="append",
        metavar="NAME",
        default=[],
        help="grant a delegate role to the client handling drive (repeatable)",
    )
    drive = sub.add_parser(
        "drive", help="stream views out and model actions in, one JSON per line"
    )
    drive.add_argument("path")
    inspect = sub.add_parser("inspect", help="verify and display an execution timeline")
    inspect.add_argument("path")
    inspect.add_argument("--head")
    formats = inspect.add_mutually_exclusive_group()
    formats.add_argument(
        "--svg", type=Path, help="save a static branch and cost receipt"
    )
    formats.add_argument(
        "--html", type=Path, help="save a standalone sensitive copy of all events"
    )
    dump = sub.add_parser(
        "snapshot", help="save an entire execution as a sensitive .frlog file"
    )
    dump.add_argument("path")
    dump.add_argument("output")
    dump.add_argument("--head")
    play = sub.add_parser("replay", help="reconstruct a branch offline")
    play.add_argument("path")
    play.add_argument("--branch")
    play.add_argument("--head")
    a = p.parse_args(argv)
    try:
        if a.command == "demo":
            result = demo(a.directory)
        elif a.command == "recover":
            from .recovery import recover

            result = recover(a.directory, a.trace)
        elif a.command == "start":
            task = json.loads(a.task.read_text())
            result = Session.create(
                a.path,
                task["instructions"],
                task.get("inputs"),
                budget=a.budget,
                tools=tools() if "rows" in (task.get("inputs") or {}) else {},
                mode="single" if a.single else "free",
                roles=a.role,
            ).view()
        elif a.command == "drive":
            run = Session(a.path, tools=tools())
            while True:
                v = run.view()
                print(json.dumps(v), flush=True)
                if v["status"] != "open" or not v["remaining"]:
                    break
                line = sys.stdin.readline()
                if not line:
                    break
                try:
                    action = json.loads(line)
                except (ValueError, RecursionError):
                    action = None
                run.step(action, expected_head=v["head"])
            return 0
        elif a.command == "snapshot":
            result = {"head": snapshot(a.path, a.output, expected_head=a.head)}
        elif a.command == "replay":
            result = read_record(a.path, a.branch, expected_head=a.head)
        else:
            data = read_record(a.path, expected_head=a.head)
            if a.svg:
                from .receipt import export as export_receipt

                export_receipt(data, a.svg)
                print(f"Wrote {len(data['events'])} verified events to {a.svg}")
                return 0
            if a.html:
                from .inspector import export

                export(data, a.html)
                print(f"Wrote {len(data['events'])} verified events to {a.html}")
                return 0
            s = data["state"]
            print(
                f"{status_text(s)}   {s['spent']}/{s['policy']['budget']} units   {data['head']}"
            )
            print("step   branch             event          cost   detail")
            for e in data["events"]:
                r, q = e["result"] or {}, e["request"] or {}
                if not isinstance(q, dict):
                    q = {}
                detail = (
                    r.get("error")
                    or r.get("status")
                    or r.get("id", "")[:12]
                    or q.get("name", "")
                )
                print(
                    f"{e['n']:>4}   {e['branch']:<18} {e['kind']:<14} {e['cost']:>4}   "
                    f"{json.dumps(detail) if detail else ''}"
                )
            return 0
        print(json.dumps(result, indent=2))
        return 0
    except (Corrupt, Invalid, KeyError, ValueError, OSError, sqlite3.Error) as err:
        p.error(str(err))
