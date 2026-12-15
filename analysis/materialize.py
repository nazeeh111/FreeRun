"""Check every prompt and logit before admitting the Qwen scorer."""

import argparse
import hashlib
import json
import math

from bench.campaign import BASE, hashfile, read, write_record
from bench.score_qwen import WEIGHT, prompts

from .audit import need


def verify_rows(rows_path, weights_path):
    frozen = read(BASE / "data" / "freeze.json")["code"]
    for name in ("bench/score_qwen.py", "bench/domain.py", "bench/greedy.cpp"):
        need(hashfile(BASE.parent / name) == frozen[name], "readout contract changed")
    weights = read(weights_path)
    data = {d: [{}, {}] for d in ("coding", "science", "automation")}
    rows = [json.loads(line) for line in rows_path.read_bytes().splitlines()]
    need(len(rows) == 240 and len({r["binary"] for r in rows}) == 1, "readout set")
    for row, (domain, index, text, prompt) in zip(rows, prompts(), strict=True):
        need(
            (row["domain"], row["head"], row["text"]) == (domain, index, text),
            "clause order",
        )
        need(row["prompt"] == hashlib.sha256(prompt).hexdigest(), "wrong prompt")
        need(
            row["weight"] == WEIGHT and 0 <= row["cached"] < row["input_tokens"],
            "invalid accounting",
        )
        need(row["readouts"] == 1 and row["elapsed_s"] > 0, "invalid readout")
        need(
            len(row["logits"]) == 8 and all(math.isfinite(y) for y in row["logits"]),
            "non-finite",
        )
        data[domain][index][text] = row["logits"]
    need(weights == data, "materialized logits do not match")
    return {
        "sha256": hashfile(weights_path),
        "readouts_sha256": hashfile(rows_path),
        "model": WEIGHT,
        "binary": rows[0]["binary"],
        "llama_cpp": "aa16847d7c49c1094d076dc8e1cdd2413b485a98",
        "input_tokens": sum(r["input_tokens"] for r in rows),
        "cached_tokens": sum(r["cached"] for r in rows),
        "readouts": len(rows),
        "elapsed_s": sum(r["elapsed_s"] for r in rows),
        "fees_usd": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pin", action="store_true")
    opts = p.parse_args()
    d = BASE / "data"
    report = verify_rows(
        BASE.parent / "results" / "qwen-readouts.jsonl", d / "qwen.json"
    )
    if opts.pin:
        write_record(d / "qwen-pin.json", report)
    need(read(d / "qwen-pin.json") == report, "pin differs")
    print(report)
