"""Materialize the frozen grammar's lexical scores once. No task or label files."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import time
from pathlib import Path

from .domain import DOMAINS, LEXICON
from .generate import dump

WEIGHT = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"


def prompts():
    for domain in DOMAINS:
        for head, group in enumerate(LEXICON[domain]):
            labels = "\n".join(
                f"{chr(65 + i)}. {words.split('|')[0]}" for i, words in enumerate(group)
            )
            for text in sorted(
                {word for phrase in group for word in phrase.split("|")}
            ):
                prompt = (
                    "<|im_start|>system\nChoose the option that matches the requested operation. "
                    "Answer with one letter only.<|im_end|>\n<|im_start|>user\n"
                    + labels
                    + "\nRequest: "
                    + text
                    + "\nAnswer with A, B, C, D, E, F, G or H. /no_think"
                    "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
                ).encode()
                yield domain, head, text, prompt


def main():
    p = argparse.ArgumentParser()
    p.add_argument("decoder", type=Path)
    p.add_argument("model", type=Path)
    p.add_argument("rows", type=Path)
    p.add_argument("weights", type=Path)
    args = p.parse_args()
    with args.model.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != WEIGHT:
            raise ValueError("wrong model")
    with args.decoder.open("rb") as f:
        binary = hashlib.file_digest(f, "sha256").hexdigest()
    data = {domain: [{}, {}] for domain in DOMAINS}
    old = (
        [json.loads(s) for s in args.rows.read_text().splitlines()]
        if args.rows.exists()
        else []
    )
    count = 0
    t0 = time.monotonic()
    with (
        args.rows.open("a", encoding="utf8") as log,
        subprocess.Popen(
            [args.decoder.resolve(), args.model.resolve()],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as proc,
    ):
        for idx, (domain, h, text, prompt) in enumerate(prompts()):
            sha = hashlib.sha256(prompt).hexdigest()
            if idx < len(old):
                row = old[idx]
                if (row["prompt"], row["binary"], row["weight"]) != (
                    sha,
                    binary,
                    WEIGHT,
                ):
                    raise ValueError("checkpoint differs")
            else:
                start = time.monotonic()
                proc.stdin.write(f"{len(prompt)} 1\n".encode() + prompt)
                proc.stdin.flush()
                nt, nc, no, size = map(int, proc.stdout.readline().split())
                logits = json.loads(proc.stdout.read(size))
                if (
                    len(logits) != 8
                    or any(not math.isfinite(x) for x in logits)
                    or no != 1
                ):
                    raise ValueError("invalid logits")
                row = {
                    "domain": domain,
                    "head": h,
                    "text": text,
                    "prompt": sha,
                    "weight": WEIGHT,
                    "binary": binary,
                    "input_tokens": nt,
                    "cached": nc,
                    "readouts": no,
                    "logits": logits,
                    "elapsed_s": time.monotonic() - start,
                }
                log.write(json.dumps(row, sort_keys=True) + "\n")
                log.flush()
                os.fsync(log.fileno())
                if idx % 5 == 0:
                    print(
                        idx + 1,
                        domain,
                        h,
                        text,
                        nt,
                        nc,
                        round(time.monotonic() - t0, 2),
                        flush=True,
                    )
            data[domain][h][text] = row["logits"]
            count += 1
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("decoder failure")
    print(count, dump(args.weights, data), round(time.monotonic() - t0, 2))


if __name__ == "__main__":
    main()
