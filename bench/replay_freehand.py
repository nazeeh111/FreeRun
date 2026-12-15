"""Re-run the pinned runtime with the three recorded decoder responses offline.

This replays the file task in a fresh temporary directory, never against the
original worker. It permits only the one fixed local ID transformation.
"""

import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
from contextlib import chdir
from pathlib import Path
from types import SimpleNamespace

from .campaign import BASE, read
from .freehand_run import IDS, REV, TASK, WEIGHT, Local, agent

PIPELINE = "cat ids.txt | sort -n | uniq -u > sorted.txt"


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def decoder(calls):
    """The same length-prefixed transport as the CPU decoder, with no inference."""
    stream = io.BytesIO()
    for r in calls:
        response = r["text"].encode()
        header = [r["input_tokens"], r["cached"], r["output_tokens"], len(response)]
        stream.write((" ".join(map(str, header)) + "\n").encode())
        stream.write(response)
    stream.seek(0)
    return SimpleNamespace(stdin=io.BytesIO(), stdout=stream)


def check_prompts(stream, calls):
    """Compare after execution. The runtime always gets the real current clock."""
    stream.seek(0)
    for index, original in enumerate(calls):
        length, _ = map(int, stream.readline().split())
        prompt = stream.read(length)
        if index:
            # The original file task's transcript reports a 0.1 s command
            # and 5.1 minutes elapsed. Only restore these two clock fields.
            prompt, tools = re.subn(rb"\[exit 0, [0-9.]+s\]", b"[exit 0, 0.1s]", prompt)
            prompt, meters = re.subn(
                rb"\| [0-9.]+ min elapsed", b"| 5.1 min elapsed", prompt
            )
            require(tools == meters == 1, "unexpected clock fields")
        require(
            hashlib.sha256(prompt).hexdigest() == original["prompt_sha256"],
            "different prompt",
        )
    require(not stream.read(), "extra prompt")


def replay(source, config):
    record = read(BASE.parent / f"results/freehand/{config}.json")
    for k, value in (
        ("freehand", REV),
        ("weights", WEIGHT),
        ("input", IDS),
        ("task", TASK),
    ):
        require(record[k] == value, f"unexpected {k}")
    native = config != "line"
    tolerant = config == "tolerant"
    root = Path("qwen-native" if native else "qwen-run")
    folder = root / "session"
    cwd = (root / "task").resolve()
    folder.mkdir(parents=True)
    cwd.mkdir()
    (cwd / "ids.txt").write_text(IDS)
    shutil.copyfile(source / "prompt.md", folder / "prompt.md")
    (folder / "task.md").write_text(TASK)
    opts = {
        "model": "local-qwen3-0.6b",
        "workdir": str(cwd),
        "max_turns": 3,
        "shell_environment_policy": {
            "inherit": "none",
            "set": {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(cwd)},
        },
    }
    (folder / "config.json").write_text(json.dumps(opts))
    a = Local(folder)
    a.log_to_stderr = False
    a.native = native
    a.tolerant = tolerant
    a.trace_rows = []
    a.progress = root / "calls.json"
    a.proc = decoder(record["calls"])
    a.pre_bash_hook = lambda cmd: (
        None if tolerant and cmd == PIPELINE else "outside the recorded file task"
    )
    require(a.run() == 0 and a.meta["status"] == record["status"], "runtime status")
    require(a.meta["tool_calls"] == record["tools"] == int(tolerant), "tool count")
    require(a.meta["model_calls"] == len(record["calls"]), "call count")
    check_prompts(a.proc.stdin, record["calls"])
    for saved, observed in zip(record["calls"], a.trace_rows, strict=True):
        for k in ("text", "command", "input_tokens", "cached", "output_tokens"):
            require(saved[k] == observed[k], f"changed {k}")
    target = cwd / "sorted.txt"
    actual = target.read_text() if target.exists() else None
    expected = "".join(f"{i}\n" for i in sorted(set(map(int, IDS.splitlines()))))
    require((cwd / "ids.txt").read_text() == IDS, "source changed")
    require(actual == record["output"], "different output on disk")
    require((actual == expected) == record["verified"], "different file check")
    print(
        config,
        "verified prompts after clock normalization",
        len(a.trace_rows),
        "tools",
        record["tools"],
        "verified",
        record["verified"],
        "output",
        repr(actual),
    )


def main():
    source = Path(agent.__file__).resolve().parents[1]
    rev = subprocess.check_output(
        ["git", "-C", source, "rev-parse", "HEAD"], text=True
    ).strip()
    require(rev == REV, "unexpected Freehand revision")
    subprocess.run(
        ["git", "-C", source, "diff", "--exit-code", "HEAD", "--", "."], check=True
    )
    for config in ("line", "tagged", "tolerant"):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            replay(source, config)


if __name__ == "__main__":
    main()
