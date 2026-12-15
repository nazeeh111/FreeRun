"""A small, local Freehand run on a real file. See docs/study.md for build steps."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

from freehand.runtime import agent

WEIGHT = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"
REV = "a5e3ebefb17393649549ff855551e4fd74bccadc"
TASK = (
    "In the current directory, ids.txt contains one integer per line. Write the distinct "
    "IDs in ascending numeric order to sorted.txt. Use a single bash line. "
    "Available commands are cat, sort and uniq. Then reply briefly."
)
WIRE = (
    "\nUse one line per turn. For a tool call write bash: followed by the command. "
    "For a final answer write final: followed by your answer."
)
IDS = "20\n3\n-1\n3\n0\n20\n11\n"
SAFE = re.compile(
    r"(?:cat (?:ids|sorted)\.txt|(?:cat ids\.txt *\| *)?"
    r"sort(?: -[nur]+)*(?: ids\.txt)?(?: *\| *uniq(?: -[ud])?)?(?: *> *sorted\.txt)?)"
)


def message(text):
    return {
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": text}],
    }


def call(cmd, n):
    return {
        "type": "function_call",
        "name": "bash",
        "call_id": f"call_{n}",
        "arguments": json.dumps(
            {"command": cmd, "description": "Process the ID file", "timeout_s": 5}
        ),
    }


def prompt_for(a):
    # Convert the editable items, including tool results and the upstream meter, to ChatML.
    def part(role, body):
        return f"<|im_start|>{role}\n{body}<|im_end|>\n"

    wire = WIRE
    if a.native:
        spec = {
            "type": "function",
            "function": {
                "name": "bash",
                "description": "Execute one shell command in the working directory.",
                "parameters": {
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                    "required": ["command"],
                },
            },
        }
        wire = (
            "\n\n# Tools\n\nYou may call a function to assist with the user query.\n"
            "<tools>\n" + json.dumps(spec) + "\n</tools>\n"
            'For a function call, return <tool_call>\n{"name": "bash", '
            '"arguments": {"command": "<command>"}}\n</tool_call>'
        )
    out = part("system", a.prompt + wire)
    for item in a.items:
        if item["type"] == "function_call":
            cmd = json.loads(item["arguments"])["command"]
            out += part(
                "assistant",
                "<tool_call>\n"
                + json.dumps({"name": "bash", "arguments": {"command": cmd}})
                + "\n</tool_call>"
                if a.native
                else "bash: " + cmd,
            )
        elif item["type"] == "function_call_output":
            result = str(item["output"])
            out += (
                part("user", "<tool_response>\n" + result + "\n</tool_response>")
                if a.native
                else part("tool", result)
            )
        else:
            content = item["content"]
            if isinstance(content, list):
                content = "".join(i.get("text", "") for i in content)
            if a.native and item["role"] == "user":
                content += " /no_think"
            out += part(
                item["role"] if item["role"] != "developer" else "system", content
            )
    return (out + "<|im_start|>assistant\n<think>\n\n</think>\n\n").encode()


class Local(agent.Agent):
    def call_model(self):
        prompt = prompt_for(self)
        t0 = time.monotonic()
        self.proc.stdin.write(
            f"{len(prompt)} {72 if self.native else 40}\n".encode() + prompt
        )
        self.proc.stdin.flush()
        nt, nc, no, size = map(int, self.proc.stdout.readline().split())
        raw = self.proc.stdout.read(size).decode().strip()
        elapsed = time.monotonic() - t0
        line = re.sub(r"^(?:bash: *|\$ *)", "", raw, flags=re.IGNORECASE).strip("` ")
        tool = raw.lower().startswith("bash:") or SAFE.fullmatch(line)
        match = re.search(r"<tool_call>(.*?)</tool_call>", raw, re.DOTALL)
        if self.native and (match or self.tolerant):
            try:
                data = json.loads(match[1] if match else raw)
                if data["name"] == "bash" and isinstance(
                    data["arguments"]["command"], str
                ):
                    line, tool = data["arguments"]["command"], True
            except (KeyError, ValueError, TypeError):
                pass
        item = call(line, self.meta["turn"]) if tool else message(raw or "(empty)")
        self.meta["model_latency_s"] += elapsed
        self.trace_rows.append(
            {
                "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
                "input_tokens": nt,
                "cached": nc,
                "output_tokens": no,
                "text": raw,
                "command": line if tool else None,
                "seconds": elapsed,
            }
        )
        self.progress.write_text(json.dumps(self.trace_rows, indent=2) + "\n")
        return {
            "output": [item],
            "usage": {
                "input_tokens": nt,
                "output_tokens": no,
                "input_tokens_details": {"cached_tokens": nc},
                "cost_usd": 0,
            },
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("decoder", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--native", action="store_true", help="Qwen tool tags")
    parser.add_argument(
        "--tolerant", action="store_true", help="also accept a plain JSON call"
    )
    opts = parser.parse_args()
    with opts.model.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != WEIGHT:
            raise ValueError("wrong weights")
    source = Path(agent.__file__).resolve().parents[1]
    if (
        subprocess.check_output(
            ["git", "-C", source, "rev-parse", "HEAD"], text=True
        ).strip()
        != REV
    ):
        raise ValueError("wrong Freehand revision")
    root = opts.directory
    root.mkdir(parents=True, exist_ok=True)
    session = root / "session"
    cwd = (root / "task").resolve()
    cwd.mkdir(exist_ok=True)
    if not session.exists():
        if list(cwd.iterdir()):
            raise ValueError("use an empty task directory")
        session.mkdir()
        (cwd / "ids.txt").write_text(IDS)
        shutil.copyfile(source / "prompt.md", session / "prompt.md")
        (session / "task.md").write_text(TASK)
        (session / "config.json").write_text(
            json.dumps(
                {
                    "model": "local-qwen3-0.6b",
                    "workdir": str(cwd),
                    "max_turns": 3,
                    "shell_environment_policy": {
                        "inherit": "none",
                        "set": {
                            "PATH": "/usr/bin:/bin",
                            "LC_ALL": "C",
                            "HOME": str(cwd),
                        },
                    },
                }
            )
        )
    a = Local(session)
    a.native = opts.native
    a.tolerant = opts.tolerant
    a.progress = root / "calls.json"
    a.trace_rows = json.loads(a.progress.read_text()) if a.progress.exists() else []
    if a.trace_rows:
        raise RuntimeError(
            "existing checkpoint, preserve it and select a fresh output directory"
        )
    a.pre_bash_hook = lambda cmd: (
        None if SAFE.fullmatch(cmd) else "command outside fixture"
    )
    t0 = time.monotonic()
    with (
        (root / "inference.log").open("wb") as log,
        subprocess.Popen(
            [opts.decoder.resolve(), opts.model.resolve()],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
        ) as proc,
    ):
        a.proc = proc
        a.run()
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("decoder error")
    actual = (cwd / "sorted.txt").read_text() if (cwd / "sorted.txt").exists() else None
    expected = "".join(f"{i}\n" for i in sorted(set(map(int, IDS.splitlines()))))
    report = {
        "freehand": REV,
        "weights": WEIGHT,
        "task": TASK,
        "input": IDS,
        "calls": a.trace_rows,
        "status": a.meta["status"],
        "tools": a.meta["tool_calls"],
        "elapsed_s": time.monotonic() - t0,
        "interventions": 0,
        "fees_usd": 0,
        "output": actual,
        "verified": actual == expected and (cwd / "ids.txt").read_text() == IDS,
    }
    (root / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
