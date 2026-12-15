"""Score fresh public replicas with new probes. Never used for the sealed comparison."""

import argparse
import random
from collections import Counter
from pathlib import Path

from bench.campaign import ARMS, BASE, check_record, hashfile, read
from bench.domain import agrees, execute
from bench.generate import example
from freerun.ledger import digest

from .audit import need


def score(folder, answers, *, check_demo=False):
    meta = read(folder / "contract.json")
    need(meta["stage"] == "replica", "requires a separate replica directory")
    responses = read(answers)
    scores = Counter()
    trials = Counter()
    outputs = []
    for path in sorted(folder.glob("*.json")):
        if path.name == "contract.json":
            continue
        row = read(path)
        check_record(row, path.stem, digest(meta))
        if check_demo:
            outputs.append(
                [
                    row[k]
                    for k in ("task", "tier", "seed", "cap", "arm", "programs", "spent")
                ]
            )
        dom = row["domain"]
        rng = random.Random("replica-examples/" + row["task"])
        cases = [example(dom, rng) for _ in range(32)]
        scores[row["arm"]] += all(
            c is not None
            and all(
                agrees(dom, execute(dom, c, x), execute(dom, ref, x)) for x in cases
            )
            for c, ref in zip(row["programs"], responses[row["task"]], strict=True)
        )
        trials[row["arm"]] += 1
    for arm in ARMS:
        if trials[arm]:
            print(arm, scores[arm], "/", trials[arm])
    print("Replica jobs", sum(trials.values()))
    if check_demo:
        spec = read(BASE.parent / "results/reproduction.json")["public_replica"]
        need(meta["tasks"] == spec["public_tasks_sha256"], "wrong public task set")
        need(
            hashfile(answers) == spec["public_answers_sha256"],
            "wrong public answer file",
        )
        need(len(outputs) == spec["jobs"] == 486, "incomplete public replay")
        need(
            digest(sorted(outputs)) == spec["selected_and_spent_sha256"],
            "different selections or charges",
        )
        print("Verified every public demonstration selection and debit.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("answers", type=Path)
    p.add_argument(
        "--check-demo",
        action="store_true",
        help="require all 486 selections and charges of the public demonstration replica",
    )
    args = p.parse_args()
    score(args.directory, args.answers, check_demo=args.check_demo)
