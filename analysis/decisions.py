"""Reconstruct each decision from public observations, without a grader or an LLM."""

from __future__ import annotations

import argparse
from pathlib import Path

from bench.campaign import BASE, TIERS, hashfile, read
from bench.runner import Policy, stratum

from .audit import load_locked, need


def replay_policy(task, weights, arm, seed, selector, run):
    """Replay the policy-facing projection of the compact log.

    audit_attempt checks the public compiler, verifier, dependencies, charges
    and terminal selection. Here the policy sees only the observed prefix.
    Nothing from the final selection or the grading directory enters its view.
    """
    policy = Policy(task, weights, arm, seed, run["cap"], selector)
    need(policy.route == run["route"], "wrong route")
    need(stratum(policy.logits) == run["stratum"], "wrong confidence bin")
    remaining = run["cap"]
    active = "main"
    saved, refs, values = {}, {}, {}
    points = {}
    last = None
    pending = None
    for kind, branch, cost, detail in run["log"]:
        need(active == branch, "branch mismatch")
        if kind in {"dispatch", "fork", "checkpoint", "fail", "validation"} or (
            kind == "finish" and not detail
        ):
            view = {
                "active": active,
                "bindings": {k: values[v] for k, v in refs.items()},
                "references": dict(refs),
                "last": last,
                "remaining": remaining,
                "checkpoints": list(points),
            }
            decision = policy(view)
        remaining -= cost
        want = None
        if kind == "dispatch":
            i, code = detail
            pending = {"slot": i, "code": code}
            want = {"op": "call", "tool": "compile", "as": f"f{i}", "args": pending}
        elif kind == "verified":
            refs[f"f{pending['slot']}"] = detail
            values[detail] = pending
            pending = None
        elif kind == "rejected":
            pending = None
        elif kind == "checkpoint":
            want = {"op": "checkpoint", "name": detail}
            points[detail] = refs.copy()
        elif kind == "fork":
            point, active = detail
            want = {"op": "fork", "name": active, "from": point}
            saved["main"] = refs
            refs = points[point].copy()
        elif kind == "fail":
            want = {"op": "fail", "note": "incomplete library"}
            active = "main"
            refs = saved["main"]
        elif kind == "reuse":
            label, ref = detail
            want = {"op": "reuse", "id": ref, "as": label}
            refs[label] = ref
        elif kind == "finish":
            want = {"op": "finish", "take": detail}
        elif kind != "validation":
            raise ValueError("unrecognized policy event")
        if want is not None:
            need(decision == want, f"decision mismatch at turn {policy.turns}")
        last = {"kind": kind, "error": detail if kind == "rejected" else None}
    need(policy.counters == run["counters"], "different scorer counts")
    need(policy.turns == run["turns"], "different policy call count")
    need(remaining == run["cap"] - run["spent"], "different final balance")
    return policy.turns


def check(base):
    data = BASE / "data"
    freeze = read(data / "freeze.json")
    weights = {}
    for tier in TIERS:
        path = data / f"{tier}.json"
        pin = (
            read(data / "qwen-pin.json")["sha256"]
            if tier == "qwen"
            else freeze["weights"][tier]
        )
        need(hashfile(path) == pin, "model file changed")
        weights[tier] = read(path)
    weights["qwen"]["scorer"] = "qwen3"
    tasks = {task["id"]: task for task in read(data / "test.json")}
    jobs = attempts = turns = 0
    for (name, tier, seed, _), block, _ in load_locked(base):
        for arm, row in block.items():
            jobs += 1
            for index, run in enumerate(row["attempts"]):
                attempts += 1
                turns += replay_policy(
                    tasks[name],
                    weights[tier],
                    arm,
                    f"{name}/{seed}/{index}",
                    freeze["selector"],
                    run,
                )
    print("Verified", jobs, "jobs,", attempts, "attempts and", turns, "decisions")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "directory", type=Path, nargs="?", default=BASE.parent / "results/run"
    )
    check(p.parse_args().directory)
