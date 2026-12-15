"""One held-out job. This module never imports or receives a final grader."""

from __future__ import annotations

import math
import time
from pathlib import Path

from freerun import Session, Tool, replay

from .domain import agrees, execute
from .model import assign, sample_order, scores

ARMS = (
    "native",
    "freehand",
    "repeated",
    "retry",
    "adaptive",
    "branch",
    "prefix",
    "salvage",
    "choice",
)
BUDGETS = (48, 96)
TEMPERATURE = 0.8
COMPILE = 4
IMPORT = 2
STATEMENT = (
    "Implement each specification as a two-instruction program. The four intended "
    "programs are distinct. Return four programs that work on new inputs."
)


def build(src, args, _):
    task = src["task"]
    slot, code = args["slot"], args["code"]
    if (
        type(code) is not int
        or not 0 <= code < 64
        or type(slot) is not int
        or not 0 <= slot < len(task["slots"])
    ):
        raise ValueError("bad program")
    return {
        "slot": slot,
        "code": code,
        "outputs": [
            execute(task["domain"], code, x) for x, _ in task["slots"][slot]["examples"]
        ],
    }


def verify(src, args, _, v):
    task = src["task"]
    examples = task["slots"][args["slot"]]["examples"]
    return (
        v["slot"] == args["slot"]
        and v["code"] == args["code"]
        and len(v["outputs"]) == len(examples)
        and all(
            agrees(task["domain"], out, y)
            for out, (_, y) in zip(v["outputs"], examples, strict=True)
        )
    )


COMPILER = Tool(
    "dsl-1",
    ("task",),
    build,
    verify,
    2,
    "Build a two-op function and run the public examples.",
)


def key(i):
    return f"f{i}"


def confidence(logits):
    return sum(math.exp(max(row)) for row in logits) / len(logits)


def stratum(logits):
    return sum(confidence(logits) > x for x in (0.20, 0.50, 0.80))


class Policy:
    def __init__(self, task, weights, arm, seed, cap, selector=None):
        self.logits = scores(task, weights)
        self.n = len(self.logits)
        self.route = (
            selector[f"{cap}/{stratum(self.logits)}"] if arm == "choice" else arm
        )
        self.orders = sample_order(self.logits, seed, TEMPERATURE)
        self.accepted = {}
        self.failed = [set() for _ in self.orders]
        self.touched = set()
        self.tree = self.route in {"retry", "branch", "prefix", "salvage"}
        self.previous = None
        self.receipts = {}
        self.prefix = 0
        self.rounds = 0
        self.turns = 0
        self.counters = {"rank_calls": 1, "assignments": 0}

    def __call__(self, v):
        self.turns += 1
        if self.previous is not None:
            i, code = self.previous
            if key(i) in v["bindings"]:
                self.accepted[i] = code
                self.receipts[i] = v["references"][key(i)]
            else:
                if (v["last"] or {}).get("error") != "verification failed":
                    raise RuntimeError("unexpected checker failure")
                self.failed[i].add(code)
            self.previous = None
        left = v["remaining"]
        current = {b["slot"]: b["code"] for b in v["bindings"].values()}
        take = [key(i) for i in sorted(current)]
        if len(take) == self.n:
            return {"op": "finish", "take": take}
        stop = {"op": "finish", "take": take if left >= len(take) + 1 else []}
        if self.tree:
            if not v["checkpoints"]:
                return {"op": "checkpoint", "name": "base"}
            if v["active"] == "main":
                cost = sum(
                    IMPORT
                    if self.route == "salvage" and i in self.accepted
                    else COMPILE
                    for i in range(self.prefix, self.n)
                )
                if left < 1 + cost + self.n + 1:
                    return stop
                self.rounds += 1
                self.touched = set(range(self.prefix))
                point = f"p{self.prefix}" if self.prefix else "base"
                return {"op": "fork", "from": point, "name": f"b{self.rounds}"}
            if (
                self.route == "prefix"
                and len(current) > self.prefix
                and self.touched == current.keys()
                and left >= 1 + (self.n - len(current)) * COMPILE + self.n + 1
            ):
                self.prefix = len(current)
                return {"op": "checkpoint", "name": f"p{self.prefix}"}
            if len(self.touched) == self.n or (
                self.route == "retry" and self.touched - current.keys()
            ):
                return {"op": "fail", "note": "incomplete library"}
            i = min(set(range(self.n)) - self.touched)
            self.touched.add(i)
            if self.route == "salvage" and i in self.receipts:
                return {"op": "reuse", "id": self.receipts[i], "as": key(i)}
        else:
            if left < (self.n - len(current)) * COMPILE + self.n + 1:
                return stop
            i = min(set(range(self.n)) - current.keys())
        if self.route == "adaptive":
            self.counters["assignments"] += 1
            joint = assign(self.logits, self.failed, self.accepted)
            if not joint:
                return stop
            i = min(joint, key=lambda j: (self.logits[j][joint[j]], j))
            code = joint[i]
        else:
            code = self.accepted.get(i)
            if code is None:
                code = next(
                    (
                        j
                        for j in self.orders[i]
                        if j not in self.failed[i] and j not in self.accepted.values()
                    ),
                    None,
                )
            if code is None:
                return stop
        self.previous = (i, code)
        return {
            "op": "call",
            "tool": "compile",
            "as": key(i),
            "args": {"slot": i, "code": code},
        }


def history(events):
    # Compact public receipts retain every failed tool, branch, validation reservation and import.
    rows = []
    for e in events:
        k, q, r = e["kind"], e["request"] or {}, e["result"] or {}
        if k == "start":
            continue
        detail = None
        if k == "dispatch":
            detail = [q["args"]["slot"], q["args"]["code"]]
        elif k == "verified":
            detail = r["id"]
        elif k == "validation":
            detail = r["checks"]
        elif k == "rejected":
            detail = r["error"]
        elif k == "reuse":
            detail = [q["as"], q["id"]]
        elif k == "finish":
            detail = q.get("take", [])
        elif k in {"checkpoint", "fork"}:
            detail = q["name"] if k == "checkpoint" else [q["from"], q["name"]]
        rows.append([k, e["branch"], e["cost"], detail])
    return rows


def one(root, task, arm, weights, seed, cap, selector=None):
    start = time.monotonic_ns()
    cpu = time.process_time_ns()
    path = root / "journal.sqlite"
    root.mkdir(parents=True, exist_ok=False)
    policy = Policy(task, weights, arm, seed, cap, selector)
    session = Session.create(
        path,
        STATEMENT,
        {"task": task},
        budget=cap,
        mode="free" if policy.tree else "single",
        tools={"compile": COMPILER},
    )
    if arm in ("freehand", "repeated"):
        from .upstream import play

        fh = play(root, session, policy, cap)
    else:
        fh = None
        while True:
            view = session.view()
            if not view["remaining"] or view["status"] != "open":
                break
            decision = policy(view)
            result = session.step(decision, expected_head=view["head"])
            if "error" in result and result["error"] != "verification failed":
                raise RuntimeError((decision, result))
    reconstruction = replay(path)
    s = reconstruction["state"]
    final = [None] * len(task["slots"])
    status = s["status"]
    if status == "open" and s["spent"] >= cap:
        status = "expired"
    if status not in {"finished", "failed", "expired"}:
        raise RuntimeError("infrastructure interruption before termination")
    for ref in (s["final"] or {"artifacts": {}})["artifacts"].values():
        a = s["artifacts"][ref]["value"]
        final[a["slot"]] = a["code"]
    compact = history(reconstruction["events"])
    if sum(row[2] for row in compact) != s["spent"] or policy.turns != sum(
        e[0] in {"dispatch", "checkpoint", "fork", "fail", "reuse", "finish"}
        for e in compact
    ):
        raise RuntimeError("accounting mismatch")
    return {
        "terminal": status,
        "route": policy.route,
        "stratum": stratum(policy.logits),
        "cap": cap,
        "spent": s["spent"],
        "turns": policy.turns,
        "counters": policy.counters,
        "freehand": fh,
        "log": compact,
        "selected": final,
        "head": reconstruction["head"],
        "elapsed_ns": time.monotonic_ns() - start,
        "cpu_ns": time.process_time_ns() - cpu,
    }


def job(root, task, tier, weights, arm, seed, cap, selector=None):
    start = time.monotonic_ns()
    n = 2 if arm == "repeated" else 1
    runs = [
        one(
            Path(root) / str(i),
            task,
            arm,
            weights,
            f"{task['id']}/{seed}/{i}",
            cap // n,
            selector,
        )
        for i in range(n)
    ]
    # Never inspect a hidden pass bit. Tie-break by order, including on complete proposals.
    chosen = max(
        range(n), key=lambda i: sum(x is not None for x in runs[i]["selected"])
    )
    return {
        "task": task["id"],
        "domain": task["domain"],
        "tier": tier,
        "arm": arm,
        "seed": seed,
        "cap": cap,
        "chosen": chosen,
        "programs": runs[chosen]["selected"],
        "spent": sum(r["spent"] for r in runs),
        "attempts": runs,
        "elapsed_ns": time.monotonic_ns() - start,
        "cpu_ns": sum(r["cpu_ns"] for r in runs),
        "human": 0,
        "fees_usd": 0,
    }
