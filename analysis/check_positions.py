"""Post-hoc public grammar diagnostic. No task data, policy selection or grading."""

import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from bench.campaign import BASE, hashfile, read
from bench.domain import LEXICON
from bench.score_qwen import WEIGHT, prompts

from .audit import need


def checks():
    # Fix the same interior option in all six lists. The exact text is also in the request.
    for domain, head, clause, original in prompts():
        labels = [line.split("|")[0] for line in LEXICON[domain][head]]
        if clause != labels[2]:
            continue

        def listing(words):
            return "\n".join(
                chr(65 + i) + ". " + label for i, label in enumerate(words)
            ).encode()

        need(listing(labels) in original, "unrecognized prompt")
        yield domain, head, clause, 2, original
        yield (
            domain,
            head,
            clause,
            5,
            original.replace(listing(labels), listing(labels[::-1])),
        )


def cold(decoder, model, prompt):
    start = time.monotonic()
    p = subprocess.run(
        [decoder.resolve(), model.resolve()],
        input=f"{len(prompt)} 1\n".encode() + prompt,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    header, payload = p.stdout.split(b"\n", 1)
    nt, nc, no, ns = map(int, header.split())
    need(nc == 0 and no == 1 and ns == len(payload), "uncached readout expected")
    return {
        "tokens": nt,
        "seconds": time.monotonic() - start,
        "logits": json.loads(payload),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("decoder", type=Path)
    p.add_argument("model", type=Path)
    p.add_argument("rows", type=Path)
    opts = p.parse_args()
    pin = read(BASE / "data" / "qwen-pin.json")
    need(
        hashfile(opts.decoder) == pin["binary"] and hashfile(opts.model) == WEIGHT,
        "runtime differs",
    )
    cache = read(BASE / "data" / "qwen.json")
    previous = (
        [json.loads(line) for line in opts.rows.read_text().splitlines()]
        if opts.rows.exists()
        else []
    )
    for i, (domain, head, clause, target, prompt) in enumerate(checks()):
        sha = hashlib.sha256(prompt).hexdigest()
        if i < len(previous):
            need(sha == previous[i]["prompt"], "probe drift")
            continue
        row = cold(opts.decoder, opts.model, prompt)
        pred = max(range(8), key=row["logits"].__getitem__)
        row.update(
            domain=domain,
            head=head,
            clause=clause,
            target=target,
            predicted=pred,
            prompt=sha,
        )
        if target == 2:
            stored = cache[domain][head][clause]
            row["cached_choice"] = max(range(8), key=stored.__getitem__)
            row["max_abs_change"] = max(
                abs(x - y) for x, y in zip(row["logits"], stored, strict=True)
            )
        with opts.rows.open("a") as output:
            output.write(json.dumps(row, sort_keys=True) + "\n")
            output.flush()
            os.fsync(output.fileno())
        print(
            i + 1,
            domain,
            head,
            clause,
            target,
            pred,
            round(row["seconds"], 2),
            flush=True,
        )


if __name__ == "__main__":
    main()
