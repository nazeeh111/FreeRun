"""Split generation. The execution harness receives redacted tasks only."""

import hashlib
import json
import random
from pathlib import Path

from .domain import DOMAINS, LEXICON, execute


def split_codes(domain, part):
    choices = list(range(64))
    random.Random("compositions-v1-" + domain).shuffle(choices)
    return {"train": choices[:38], "dev": choices[38:48], "test": choices[48:]}[part]


def describe(domain, code, rng):
    a, b = divmod(code, 8)
    return " then ".join(
        rng.choice(lex[i].split("|")) for lex, i in zip(LEXICON[domain], (a, b))
    )


def example(domain, rng):
    if domain == "coding":
        return "".join(rng.choices("aAbBXZ223! ? ", k=rng.randint(3, 10)))
    if domain == "science":
        return [rng.randint(-6, 7) / 2 for _ in range(rng.randint(3, 7))]
    return [
        [
            f"e{i}",
            rng.choice("abc"),
            bool(rng.getrandbits(1)),
            rng.choice(["sale", "refund"]),
            rng.choice(["E", "W"]),
            rng.randint(1, 5),
        ]
        for i in range(rng.randint(2, 6))
    ]


def tasks(part, count, seed, size=4):
    for domain in DOMAINS:
        for i in range(count):
            name = f"{part}-{domain}-{i:03}"
            rng = random.Random(f"{seed}/{name}")
            slots = []
            programs = rng.sample(split_codes(domain, part), size)
            for code in programs:
                text = describe(domain, code, rng)
                inputs = [example(domain, rng) for _ in range(2)]
                slots.append(
                    {
                        "spec": text,
                        "examples": [[x, execute(domain, code, x)] for x in inputs],
                    }
                )
            yield {"id": name, "domain": domain, "slots": slots}, programs


def dump(path, value):
    raw = (json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n").encode()
    Path(path).write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("part", choices=["dev", "test"])
    parser.add_argument("count", type=int)
    parser.add_argument("seed")
    parser.add_argument("public", type=Path)
    parser.add_argument("answers", type=Path)
    args = parser.parse_args()
    rows = list(tasks(args.part, args.count, args.seed))
    print("public", dump(args.public, [t for t, _ in rows]))
    print("answers", dump(args.answers, {t["id"]: codes for t, codes in rows}))
