"""Audit public Qwen readouts and the cache-free position diagnostic."""

import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from bench.campaign import BASE, read

from .audit import need
from .check_positions import checks


def summarize(raw):
    rows = [json.loads(line) for line in Path(raw).read_text().splitlines()]
    need(len(rows) == 12, "expected one original and reversed readout per head")
    weights = read(BASE / "data" / "qwen.json")

    def top(scores):
        return max(range(8), key=scores.__getitem__)

    original = Counter(
        top(values)
        for heads in weights.values()
        for head in heads
        for values in head.values()
    )
    matches = flips = cached = 0
    changes = []
    for i, (obs, expected) in enumerate(zip(rows, checks(), strict=True)):
        d, part, clause, target, prompt = expected
        need(
            hashlib.sha256(prompt).hexdigest() == obs["prompt"],
            "prompt digest mismatch",
        )
        need(
            (obs["domain"], obs["head"], obs["clause"], obs["target"])
            == (d, part, clause, target),
            "wrong item",
        )
        need(
            len(obs["logits"]) == 8 and all(math.isfinite(v) for v in obs["logits"]),
            "invalid logits",
        )
        need(top(obs["logits"]) == obs["predicted"], "wrong choice")
        matches += int(obs["predicted"] == target)
        if not i % 2:
            original_logits = weights[d][part][clause]
            cached += int(top(original_logits) == obs["predicted"])
            changes.append(
                max(
                    abs(a - b)
                    for a, b in zip(original_logits, obs["logits"], strict=True)
                )
            )
        else:
            flips += int(rows[i - 1]["predicted"] == obs["predicted"])
    return {
        "original_top_position": {chr(65 + i): original[i] for i in range(8)},
        "original_endpoint_choices": original[0] + original[7],
        "original_readouts": sum(original.values()),
        "cold_checks": len(changes),
        "cold_agreement": cached,
        "cold_max_logit_change": max(changes),
        "same_position_after_reversal": flips,
        "correct_across_both_orders": matches,
        "probe_count": len(rows),
        "probe_tokens": sum(r["tokens"] for r in rows),
        "probe_seconds": sum(r["seconds"] for r in rows),
        "probe_fees_usd": 0,
    }


if __name__ == "__main__":
    base = BASE.parent / "results"
    result = summarize(base / "position-checks.jsonl")
    (base / "diagnostics.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n"
    )
    print(result)
