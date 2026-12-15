"""One direct, offline model-controlled FreeRun job, separate from the paired experiment."""

import argparse
import hashlib
import json
import os
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from freerun import Session, replay
from freerun.models import JSONPolicy
from freerun.recovery import tools

WEIGHT = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"
TASK = (
    "Return the distinct integer IDs from text, in ascending order, one copy per ID. "
    "Give a JSON array as your answer or export the checked ids binding. "
    "Each line of text is a decimal integer."
)
DATA = "20\n3\n-1\n3\n0\n20\n11\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("decoder", type=Path)
    p.add_argument("model", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument(
        "--resume-head", help="reopen an interrupted run at this pinned head"
    )
    args = p.parse_args()
    with args.model.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != WEIGHT:
            raise ValueError("wrong model")
    folder = args.folder
    folder.mkdir(exist_ok=bool(args.resume_head), parents=True)
    reg = tools()
    reg["sort"] = replace(
        reg["sort"],
        description="Sort the integer lines numerically, preserving duplicates. Bind as ordered.",
    )
    reg["distinct"] = replace(
        reg["distinct"],
        description='Use uses=["ordered"], args={"only_singletons":false} and as="ids" to keep one copy of every ID.',
    )
    path = folder / "run.sqlite"
    calls = []
    if args.resume_head:
        past = replay(path, expected_head=args.resume_head)
        state = past["state"]
        cfg = state["policy"]
        if (
            (folder / "receipt.json").exists()
            or state["status"] != "open"
            or state["inputs"] != {"text": DATA}
            or cfg["instructions"] != TASK
            or cfg["budget"] != 12
            or cfg["tools"] != {k: t.spec() for k, t in reg.items()}
            or cfg["effects"]
            or cfg["roles"] != ["peer"]
        ):
            raise ValueError("incompatible or closed journal")
        if (folder / "calls.jsonl").exists():
            calls = [
                json.loads(line)
                for line in (folder / "calls.jsonl").read_text().splitlines()
            ]
        job = Session(path, tools=reg)
    else:
        job = Session.create(
            path, TASK, {"text": DATA}, tools=reg, budget=12, roles=["peer"]
        )
    start_ns = time.time_ns()
    prior_calls = len(calls)
    with (
        (folder / "decoder.log").open("ab") as err,
        subprocess.Popen(
            [args.decoder.resolve(), args.model.resolve()],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
        ) as proc,
    ):

        def complete(messages):
            prompt = (
                "".join(
                    f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n"
                    for m in messages
                )
                + "<|im_start|>assistant\n<think>\n\n</think>\n\n"
            ).encode()
            start = time.monotonic()
            proc.stdin.write(f"{len(prompt)} 64\n".encode() + prompt)
            proc.stdin.flush()
            header = proc.stdout.readline()
            if not header:
                raise SystemExit("decoder stopped before returning a response")
            nt, nc, no, size = map(int, header.split())
            reply = proc.stdout.read(size)
            row = {
                "input_tokens": nt,
                "cached": nc,
                "output_tokens": no,
                "seconds": time.monotonic() - start,
                "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
                "response_sha256": hashlib.sha256(reply).hexdigest(),
            }
            with (folder / "calls.jsonl").open("a") as f:
                f.write(json.dumps(row) + "\n")
                f.flush()
                os.fsync(f.fileno())
            calls.append(row)
            return reply.decode()

        model = JSONPolicy(complete)
        view = job.run(model, delegates={"peer": model})
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("decoder failed")
    events = replay(path)["events"]
    expected = sorted(set(map(int, DATA.splitlines())))
    final = view["final"] or {}
    answer = final.get("answer")
    if "ids" in final.get("artifacts", {}):
        answer = view["bindings"]["ids"]
    report = {
        "task": TASK,
        "input": DATA,
        "weights": WEIGHT,
        "calls": calls,
        "head": view["head"],
        "events": [
            {k: e[k] for k in ("kind", "branch", "cost", "request")} for e in events
        ],
        "cap": 12,
        "remaining": view["remaining"],
        "status": view["status"] if view["final"] else "no answer",
        "verified": answer == expected and all(type(x) is int for x in answer),
        "observed": answer,
        "human": 0,
        "fees_usd": 0,
        "elapsed_s": (time.time_ns() - events[0]["at"]) / 1e9,
        "completed_decode_s": sum(c["seconds"] for c in calls),
        "calls_without_usage": sum(e["kind"] == "model" for e in events) - len(calls),
        "resume_head": args.resume_head,
        "calls_before_restart": prior_calls,
        "last_process_s": (time.time_ns() - start_ns) / 1e9,
    }
    (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["status"], report["verified"], len(calls), view["remaining"])


if __name__ == "__main__":
    main()
