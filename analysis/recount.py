"""Independent standard-library recount of the release. Never imports the experiment code."""

import argparse
import csv
import gzip
import hashlib
import json
import math
import random
from collections import defaultdict
from pathlib import Path


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def table(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def verify_hash(path, expected):
    with path.open("rb") as f:
        check(hashlib.file_digest(f, "sha256").hexdigest() == expected, path.name)


def key(r):
    return r["task"], r["tier"], int(r["seed"]), int(r["cap"]), r["arm"]


def crosscheck(root):
    """Join every grade directly to the lock and recompute action debits."""
    run = root / "run"
    lock = read_json(run / "selection-lock.json")
    grading = read_json(run / "grading.json")
    verify_hash(run / "selection-lock.json", grading["selection_lock"])
    verify_hash(run / "selections.jsonl.gz", lock["sha256"])
    verify_hash(run / "grades.json", grading["sha256"])
    bits = read_json(run / "grades.json")
    cases = table(root / "jobs.csv")
    rows = {key(r): r for r in cases}
    check(len(rows) == len(cases) == len(bits) == lock["jobs"] == 19440, "size")
    remaining = set(rows)
    with gzip.open(run / "selections.jsonl.gz", "rt") as stream:
        for line in stream:
            job = json.loads(line)
            k = key(job)
            remaining.remove(k)
            name, tier, seed, cap, arm = k
            encoded = json.dumps(
                [name, tier, arm, seed, cap, job["programs"]], separators=(",", ":")
            )
            uid = hashlib.sha256(encoded.encode()).hexdigest()
            r = rows[k]
            check(bits.pop(uid) == int(r["passed"]), "incorrect grade join")
            check(int(r["complete"]) == int(None not in job["programs"]), "completion")
            cost = failed = imports = builds = turns = checks = 0
            for trial in job["attempts"]:
                events = trial["log"]
                closed = {b for kind, b, _, _ in events if kind == "fail"}
                # Fork charges live on the parent, one unit per failed child.
                failed += len(closed) + sum(c for _, b, c, _ in events if b in closed)
                for kind, _, fee, v in events:
                    cost += fee
                    builds += int(kind == "dispatch")
                    checks += int(kind == "dispatch") + (
                        v if kind == "validation" else 0
                    )
                    imports += int(kind == "reuse")
                    turns += int(
                        kind
                        in ("dispatch", "fork", "checkpoint", "reuse", "fail", "finish")
                    )
            names = ("spent", "failed_spend", "imports", "builds", "turns", "checks")
            check(
                [cost, failed, imports, builds, turns, checks]
                == [int(r[i]) for i in names],
                "inconsistent costs",
            )
            check(cost == turns + 2 * builds + checks, "unassigned units")
            check(
                cost + int(r["interrupted_units"]) == int(r["charged_units"]) <= cap,
                "cap",
            )
    check(not bits and not remaining, "unmatched data")
    return rows


def compare(root, rows):
    """Check every pass rate and discordance count including both budget levels."""
    groups = defaultdict(dict)
    for k, r in rows.items():
        for g in (
            "all",
            "domain=" + r["domain"],
            "tier=" + r["tier"],
            "cap=" + r["cap"],
            r["tier"] + "/" + r["cap"],
        ):
            groups[g][k] = int(r["passed"])
            if k[-1] == "salvage":
                groups[g][(*k[:-1], "price3")] = int(r["price3"])
    levels, contrasts = table(root / "completion.csv"), table(root / "contrasts.csv")
    check(len(levels) == 135 and len(contrasts) == 333, "incomplete tables")
    for r in levels:
        y = [v for k, v in groups[r["group"]].items() if k[-1] == r["arm"]]
        check((sum(y), len(y)) == (int(r["passed"]), int(r["n"])), "wrong counts")
        check(math.isclose(sum(y) / len(y), float(r["rate"])), "wrong rate")
    for r in contrasts:
        g = groups[r["group"]]
        if r["contrast"] == "arm":
            diff = [
                v - g[(*k[:-1], r["right"])] for k, v in g.items() if k[-1] == r["left"]
            ]
        else:
            diff = [
                v - g[(*k[:3], int(r["right"]), k[-1])]
                for k, v in g.items()
                if k[-1] == r["contrast"] and k[3] == int(r["left"])
            ]
        check(
            [diff.count(i) for i in (1, 0, -1)]
            == [int(r[j]) for j in ("wins", "ties", "losses")],
            "unpaired counts",
        )
        check(
            math.isclose(
                100 * sum(diff) / len(diff), float(r["delta_pp"]), abs_tol=1e-12
            ),
            "delta",
        )
    return groups["all"]


def sensitivity(points):
    """An independent diagnostic using direct draws rather than multinomial weights."""
    tasks = defaultdict(int)
    for (name, tier, seed, cap, arm), v in points.items():
        if arm == "salvage":
            tasks[name] += v - points[name, tier, seed, cap, "branch"]
    pools = [
        [v for k, v in tasks.items() if k.startswith("test-" + domain + "-")]
        for domain in ("coding", "science", "automation")
    ]
    check([len(p) for p in pools] == [40] * 3, "unbalanced strata")
    rng = random.Random(283411)
    draws = sorted(
        100 * sum(sum(rng.choices(p, k=40)) for p in pools) / 2160 for _ in range(50000)
    )
    return {
        "positive_tasks": sum(v > 0 for v in tasks.values()),
        "difference_pp": 100 * sum(tasks.values()) / 2160,
        "alternative_50000_draw_bounds_pp": [draws[1250], draws[48749]],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path, nargs="?", default=Path("results"))
    base = p.parse_args().root
    records = crosscheck(base)
    print("Checked all", len(records), "grade joins and charges", flush=True)
    outcomes = compare(base, records)
    print("Checked completion and paired contrast tables", flush=True)
    print(json.dumps(sensitivity(outcomes), indent=2))
    print("Total units", sum(int(r["charged_units"]) for r in records.values()))
