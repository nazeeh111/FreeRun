"""Fit the optional route selector on disclosed development tasks only."""

import argparse
import itertools
import json
from collections import defaultdict
from pathlib import Path

from bench.domain import execute
from bench.generate import dump, example

ROUTES = ("native", "adaptive", "retry", "branch", "prefix", "salvage")


def equivalence(domain):
    import random

    rng = random.Random("development-evaluation/" + domain)
    tests = [example(domain, rng) for _ in range(20)]
    return [[execute(domain, j, x) for x in tests] for j in range(64)]


def develop(base, out):
    answers = json.loads(Path("bench/data/dev-answers.json").read_text())
    tasks = json.loads(Path("bench/data/dev.json").read_text())
    tables = {d: equivalence(d) for d in ("coding", "science", "automation")}
    val = defaultdict(list)
    totals = defaultdict(lambda: [0, 0, 0])
    receipts = []
    for t, tier, arm, cap in itertools.product(
        tasks, ("medium", "large"), ROUTES, (48, 96)
    ):
        path = base / f"{t['id']}.{tier}.{arm}.17.{cap}.json"
        r = json.loads(path.read_bytes())
        level = r["attempts"][0]["stratum"]
        bank = tables[t["domain"]]
        # Independent of all test fixtures. Behavioral comparison on public development probes.
        from bench.domain import agrees

        success = all(
            v is not None
            and all(
                agrees(t["domain"], x, y)
                for x, y in zip(bank[v], bank[ref], strict=True)
            )
            for v, ref in zip(r["programs"], answers[t["id"]], strict=True)
        )
        val[(cap, level, arm)].append((int(success), r["spent"]))
        totals[arm][0] += int(success)
        totals[arm][1] += 1
        totals[arm][2] += r["spent"]
        receipts.append(
            {
                "id": path.stem,
                "stratum": level,
                "success": int(success),
                "spent": r["spent"],
                "elapsed_ns": r["elapsed_ns"],
                "cpu_ns": r["cpu_ns"],
                "programs": r["programs"],
            }
        )
    result = {}
    for cap, level in itertools.product((48, 96), range(4)):

        def objective(arm, cap=cap, level=level):
            rows = val[(cap, level, arm)]
            return sum(v for v, _ in rows), -sum(s for _, s in rows)

        result[f"{cap}/{level}"] = max(ROUTES, key=objective)
        print(
            cap,
            level,
            len(val[(cap, level, "native")]),
            [objective(r)[0] for r in ROUTES],
            result[f"{cap}/{level}"],
        )
    print(dict(totals))
    print("timed", sum(r["elapsed_ns"] for r in receipts) / 1e9)
    out.mkdir(parents=True, exist_ok=True)
    print(dump(out / "selector.json", result))
    print(dump(out / "development.json", receipts))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("base", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    develop(args.base, args.out)
