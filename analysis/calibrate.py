"""Measure scorer accuracy on public development slots and verify the training recipe."""

import json
import time
from pathlib import Path

from bench.campaign import BASE, TIERS, read
from bench.domain import DOMAINS
from bench.model import TIERS as sizes
from bench.model import fit, scores

from .audit import need


def calibration(refit=False):
    data = BASE / "data"
    tasks = read(data / "dev.json")
    answers = read(data / "dev-answers.json")
    result = {}
    for tier in ("small", *TIERS):
        params = read(data / f"{tier}.json")
        entry = {}
        if tier == "qwen":
            params["scorer"] = "qwen3"
        elif refit:
            begin = time.monotonic()
            trained = {d: fit(sizes[tier], d) for d in DOMAINS}
            elapsed = time.monotonic() - begin
            need(trained == params, "failed to regenerate lexical weights")
            print(tier, "verified refit in seconds", elapsed, flush=True)
        for d in DOMAINS:
            ranked = [
                sorted(range(64), key=lambda j: -row[j]).index(code) + 1
                for t in tasks
                if t["domain"] == d
                for row, code in zip(scores(t, params), answers[t["id"]], strict=True)
            ]
            entry[d] = {
                "slots": len(ranked),
                "first": ranked.count(1),
                "top3": sum(i <= 3 for i in ranked),
            }
        entry["all"] = {
            k: sum(entry[d][k] for d in DOMAINS) for k in ("slots", "first", "top3")
        }
        result[tier] = entry
    return result


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--refit", action="store_true")
    p.add_argument("--out", type=Path)
    opts = p.parse_args()
    values = calibration(opts.refit)
    print(values)
    if opts.out:
        opts.out.write_text(json.dumps(values, indent=2, sort_keys=True) + "\n")
