"""A learned two-head lexical policy over executable two-op programs."""

import itertools
import json
import math
import random
import re
from collections import defaultdict
from pathlib import Path

from .domain import DOMAINS
from .generate import describe, dump, split_codes

TIERS = {"small": 32, "medium": 64, "large": 128}


def features(clause):
    words = re.findall(r"[a-z0-9]+", clause.lower())
    return sorted(set(words + [u + " " + v for u, v in itertools.pairwise(words)]))


def logsoftmax(x):
    offset = max(x)
    total = math.log(sum(math.exp(y - offset) for y in x))
    return [y - offset - total for y in x]


def fit(n, domain):
    """SGD on independent conditional softmax heads. Training is independent of task labels at test time."""
    rng = random.Random("train-01-" + domain)
    data = []
    for _ in range(n):
        y = rng.choice(split_codes(domain, "train"))
        spec = describe(domain, y, rng)
        data.append(([features(part) for part in spec.split(" then ")], divmod(y, 8)))
    heads = [defaultdict(lambda: [0.0] * 8) for _ in range(2)]
    for epoch in range(15):
        rng.shuffle(data)
        for parts, labels in data:
            for part, label, head in zip(parts, labels, heads, strict=True):
                logits = [sum(head[f][j] for f in part) for j in range(8)]
                errors = [
                    float(j == label) - math.exp(v)
                    for j, v in enumerate(logsoftmax(logits))
                ]
                for f in part:
                    for j, e in enumerate(errors):
                        head[f][j] += 0.24 * e / (epoch + 1) ** 0.3
    return [
        {f: [round(v, 8) for v in row] for f, row in head.items()} for head in heads
    ]


def scores(task, weights):
    result = []
    for slot in task["slots"]:
        parts = slot["spec"].split(" then ")
        logits = []
        for part, head in zip(parts, weights[task["domain"]], strict=True):
            if weights.get("scorer") == "qwen3":
                logits.append(logsoftmax(head[part]))
                continue
            feats = [f for f in features(part) if f in head]
            logits.append(
                logsoftmax([sum(head[f][j] for f in feats) for j in range(8)])
            )
        result.append([x + y for x in logits[0] for y in logits[1]])
    return result


def sample_order(logits, seed, temperature):
    """Common Gumbel draws for all matched stochastic arms."""
    rng = random.Random(seed)
    return [
        sorted(
            range(64),
            key=lambda k: (
                row[k] - temperature * math.log(-math.log(max(rng.random(), 1e-15)))
            ),
            reverse=True,
        )
        for row in logits
    ]


def assign(logits, rejected, accepted):
    """Exact max-posterior assignment of distinct programs, conditional on each public rejection.

    Only the best k remaining candidates per unsolved slot matter for k slots.
    At most k-1 higher ranked candidates could be occupied by other slots.
    """
    todo = sorted(set(range(len(logits))) - accepted.keys())
    occupied = set(accepted.values())
    if not todo:
        return {}
    valid = {}
    for i in todo:
        valid[i] = sorted(
            set(range(64)) - occupied - rejected[i], key=lambda j: (-logits[i][j], j)
        )[: len(todo)]
    best = -math.inf
    chosen = None

    def visit(at, cost, chosen_so_far):
        nonlocal best, chosen
        if cost <= best:
            return
        if at == len(todo):
            best, chosen = cost, chosen_so_far.copy()
            return
        i = todo[at]
        for j in valid[i]:
            if j not in chosen_so_far.values():
                chosen_so_far[i] = j
                visit(at + 1, cost + logits[i][j], chosen_so_far)
                del chosen_so_far[i]

    visit(0, 0.0, {})
    return chosen


if __name__ == "__main__":
    base = Path(__file__).parent / "data"
    dev = json.loads((base / "dev.json").read_text())
    answers = json.loads((base / "dev-answers.json").read_text())
    for tier, n in TIERS.items():
        weights = {d: fit(n, d) for d in DOMAINS}
        print(tier, dump(base / f"{tier}.json", weights))
        for domain in DOMAINS:
            for temp in (0, 0.6, 1.0):
                ranks = [
                    order.index(k) + 1
                    for t in dev
                    if t["domain"] == domain
                    for order, k in zip(
                        sample_order(scores(t, weights), t["id"], temp),
                        answers[t["id"]],
                        strict=True,
                    )
                ]
                print(
                    domain,
                    temp,
                    len(ranks),
                    "top1",
                    ranks.count(1),
                    "top3",
                    sum(x <= 3 for x in ranks),
                    "mean",
                    sum(ranks) / len(ranks),
                )
