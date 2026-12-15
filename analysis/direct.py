"""Verify the published direct-model demonstration without rerunning inference."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

from freerun import Session
from freerun.ledger import ZERO, digest, fold
from freerun.models import messages
from freerun.portable import read_record

from .audit import need

BASE = Path(__file__).resolve().parents[1]
MODEL = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"


def model_inputs(record, interrupted):
    """Reconstruct model inputs from the event prefix, including the previous feedback."""
    snapshots = []
    tx = SimpleNamespace(head=ZERO, state={}, events=[])
    observer = Session(record)
    data = read_record(record)
    for event in data["events"]:
        if event["kind"] == "model":
            view = observer._view(tx)
            need(digest(view) == event["result"]["view"], "view hash changed")
            prompt = (
                "".join(
                    f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n"
                    for m in messages(view)
                )
                + "<|im_start|>assistant\n<think>\n\n</think>\n\n"
            )
            if event["sha"] != interrupted:
                snapshots.append(hashlib.sha256(prompt.encode()).hexdigest())
        fold(tx.state, event)
        tx.head = event["sha"]
        tx.events.append(event)
    return snapshots


def verify(record, receipt):
    report = json.loads(receipt.read_bytes())
    data = read_record(record, expected_head=report["head"])
    s, events = data["state"], data["events"]
    cfg = s["policy"]
    calls = report["calls"]
    need(
        report["status"] == (s["status"] if s["final"] else "no answer"),
        "stop state differs",
    )
    boundary = next((e for e in events if e["sha"] == report["resume_head"]), None)
    need(
        boundary is not None
        and boundary["n"] < len(events)
        and boundary["kind"] == "model"
        and events[boundary["n"]]["kind"] == "model",
        "missing interrupted turn",
    )
    need(
        sum(e["kind"] == "model" for e in events[: boundary["n"] - 1])
        == report["calls_before_restart"],
        "incorrect initial count",
    )
    need(
        report["task"] == cfg["instructions"]
        and s["inputs"] == {"text": report["input"]},
        "task drift",
    )
    need(
        cfg["budget"] == report["cap"] == 12 and s["spent"] + report["remaining"] == 12,
        "charge mismatch",
    )
    need(
        not cfg["effects"] and not s["effects"] and report["weights"] == MODEL,
        "wrong adapter",
    )
    need(
        report["events"]
        == [{k: e[k] for k in ("kind", "branch", "cost", "request")} for e in events],
        "different events",
    )
    need(
        sum(e["kind"] == "model" for e in events) - len(calls)
        == report["calls_without_usage"]
        == 1,
        "missing usage",
    )
    need(
        model_inputs(record, report["resume_head"])
        == [c["prompt_sha256"] for c in calls],
        "different prompt",
    )
    for c in calls:
        need(
            0 <= c["cached"] <= c["input_tokens"] and 0 < c["output_tokens"] <= 64,
            "invalid reported tokens",
        )
    seconds = sum(c["seconds"] for c in calls)
    need(
        math.isclose(seconds, report["completed_decode_s"])
        and report["elapsed_s"] >= seconds,
        "decode clock mismatch",
    )
    expected = sorted(set(map(int, report["input"].splitlines())))
    result = (s["final"] or {}).get("answer")
    if "ids" in (s["final"] or {}).get("artifacts", {}):
        ref = s["final"]["artifacts"]["ids"]
        result = s["artifacts"][ref]["value"]
    ok = result == expected and all(type(i) is int for i in result)
    need(result == report["observed"] and ok == report["verified"], "grade mismatch")
    return {
        "charged_units": s["spent"],
        "verified": ok,
        "complete_prompts_checked": len(calls),
        "distinct_response_digests": len({c["response_sha256"] for c in calls}),
        "turns_with_unknown_usage": report["calls_without_usage"],
        "known_usage": {
            k: sum(c[k] for c in calls)
            for k in ("input_tokens", "cached", "output_tokens", "seconds")
        },
        "elapsed_s": report["elapsed_s"],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--record", type=Path, default=BASE / "examples/model.frlog")
    p.add_argument("--receipt", type=Path, default=BASE / "results/direct-engine.json")
    a = p.parse_args()
    print(json.dumps(verify(a.record, a.receipt), indent=2))
