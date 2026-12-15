"""A checked, non-shell reconstruction of a pipeline from the Freehand trace."""

import json
from collections import Counter
from itertools import groupby, pairwise
from pathlib import Path

from .core import Session, Tool
from .ledger import replay


def read_ids(sources):
    return [int(item) for item in sources["text"].splitlines()]


def ordered(src, args, parents, output):
    return Counter(read_ids(src)) == Counter(output) and all(
        u <= v for u, v in pairwise(output)
    )


def distinct(src, args, parents):
    return [
        v
        for v, group in groupby(parents["ordered"])
        if not args["only_singletons"] or len(list(group)) == 1
    ]


def verified_ids(src, args, parents, result):
    return result == sorted(set(read_ids(src)))


def tools():
    return {
        "sort": Tool(
            "numeric-1", ("text",), lambda s, a, p: sorted(read_ids(s)), ordered, 2
        ),
        "distinct": Tool("lines-1", ("text",), distinct, verified_ids, 1),
    }


def recover(path, trace):
    """Read the public fixture as data. No command from the journal is executed."""
    source = json.loads(Path(trace).read_text())
    if source["calls"][0]["command"] != "cat ids.txt | sort -n | uniq -u > sorted.txt":
        raise ValueError(
            "this demonstration supports the recorded numeric pipeline only"
        )
    folder = Path(path)
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "run.sqlite"
    run = Session.create(
        db, source["task"], {"text": source["input"]}, tools=tools(), budget=36
    )
    run.step({"op": "checkpoint", "name": "start"})
    run.step({"op": "fork", "name": "pipeline", "from": "start"})
    order = {"op": "call", "tool": "sort", "as": "ordered"}
    ref = run.step(order)["id"]
    base = {"op": "call", "tool": "distinct", "uses": ["ordered"], "as": "ids"}
    wrong = {**base, "args": {"only_singletons": True}}
    # The original command's actual output, independently compared to this re-execution.
    observed = [int(line) for line in source["output"].splitlines()]
    if distinct({}, wrong["args"], run.view()["bindings"]) != observed:
        raise ValueError("execution disagrees with the recorded output")
    bad = run.step(wrong)
    if bad.get("error") != "verification failed":
        raise ValueError("expected the original pipeline to fail")
    run.step({"op": "fail", "note": "Repeated IDs disappeared from the output"})
    resumed = Session(db, tools=tools())
    first = replay(db, "pipeline")
    imp = {"op": "reuse", "id": ref, "as": "ordered"}
    resumed.step(imp)
    fix = {**base, "args": {"only_singletons": False}}
    fixed = resumed.step(fix)
    before = resumed.view()["bindings"]["ids"]
    resumed.update_input("text", source["input"] + "8\n")
    rejected = resumed.step(imp)
    rejected_final = resumed.step({"op": "reuse", "id": fixed["id"], "as": "ids"})
    if (rejected.get("error"), rejected_final.get("error")) != (
        "dependency changed",
    ) * 2:
        raise ValueError("stale import accepted")
    resumed.step(order)
    resumed.step(fix)
    resumed.step({"op": "finish", "take": ["ids"]})
    result = resumed.view()
    if result["status"] != "finished":
        raise ValueError("recovery incomplete")
    return {
        "failed": first["branch"]["status"],
        "observed": observed,
        "restored": before,
        "rejected": rejected["error"],
        "rejected_derived": rejected_final["error"],
        "after_input_change": result["bindings"]["ids"],
        "head": result["head"],
        "remaining": result["remaining"],
    }
