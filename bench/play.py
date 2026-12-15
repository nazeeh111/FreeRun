"""Run a fitted action policy on one development task with no network access."""

import argparse
from pathlib import Path

from .campaign import BASE, ROUTES, TIERS, read
from .runner import BUDGETS, one


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--task", default="dev-coding-000")
    p.add_argument("--tier", choices=TIERS, default="medium")
    p.add_argument("--arm", choices=("choice", *ROUTES), default="choice")
    p.add_argument("--cap", choices=BUDGETS, default=48, type=int)
    p.add_argument("--seed", type=int, default=17)
    opts = p.parse_args()
    data = BASE / "data"
    tasks = {t["id"]: t for t in read(data / "dev.json")}
    if opts.task not in tasks:
        p.error("choose a development task id from bench/data/dev.json")
    weights = read(data / f"{opts.tier}.json")
    if opts.tier == "qwen":
        weights["scorer"] = "qwen3"
    trial = one(
        opts.directory,
        tasks[opts.task],
        opts.arm,
        weights,
        f"{opts.task}/{opts.seed}/0",
        opts.cap,
        read(data / "selector.json"),
    )
    print(
        "Task",
        opts.task,
        "· route",
        trial["route"],
        "· spent",
        trial["spent"],
        "of",
        opts.cap,
    )
    print("Selected programs", trial["selected"])
    print("Journal", opts.directory / "journal.sqlite")
    print("Head", trial["head"])


if __name__ == "__main__":
    main()
