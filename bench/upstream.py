"""Upstream Agent.run with the matched feature model and a typed tool bridge."""

import json
import shutil
from pathlib import Path

from freehand.runtime import agent

from .freehand_run import call, message


def play(root, session, policy, cap):
    class Bridge(agent.Agent):
        def call_model(self):
            v = session.view()
            self.admission = v["head"]
            decision = policy(v)
            if decision["op"] == "finish":
                response = message(json.dumps(decision))
            else:
                response = call(json.dumps(decision), self.meta["turn"])
            return {"output": [response], "usage": {"cost_usd": 0}}

        def tool_bash(self, args, k):
            # Execute the same DSL instrument as all arms. Never invoke a host shell.
            result = session.step(
                json.loads(args["command"]), expected_head=self.admission
            )
            return json.dumps({"error": result.get("error"), "id": result.get("id")})

    folder = root / "freehand"
    folder.mkdir()
    source = Path(agent.__file__).resolve().parents[1]
    shutil.copyfile(source / "prompt.md", folder / "prompt.md")
    (folder / "task.md").write_text(json.dumps(session.view()))
    (folder / "config.json").write_text(
        json.dumps(
            {
                "model": "local-program-policy",
                "max_turns": cap,
                "workdir": str(root.resolve()),
            }
        )
    )
    a = Bridge(folder)
    a.log_to_stderr = False
    if a.run() != 0 or a.meta["status"] != "done":
        raise RuntimeError("upstream did not finish")
    result = session.step(
        json.loads(a.meta["finish_summary"]), expected_head=a.admission
    )
    if "error" in result:
        raise RuntimeError(result)
    return {
        "turns": a.meta["turn"],
        "model_calls": a.meta["model_calls"],
        "tools": a.meta["tool_calls"],
        "status": a.meta["status"],
    }
