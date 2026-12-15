"""Generate a self-contained, read-only copy of a verified journal."""

import json
import os
from importlib.resources import files


def status_text(state):
    """Present exhaustion and uncertainty without changing the replayed lifecycle."""
    label = {"open": "open", "failed": "failed", "finished": "finished"}[
        state["status"]
    ]
    if label == "open" and state["spent"] == state["policy"]["budget"]:
        label = "budget exhausted"
    if any(v["status"] == "unknown" for v in state["effects"].values()):
        label += " / outcome unknown"
    return label


def render(data):
    # The payload is JSON text, never executable script or HTML markup. Store
    # nanosecond timestamps as strings to preserve their exact integer values.
    rows = [{**e, "at": str(e["at"])} for e in data["events"]]
    payload = json.dumps(rows, separators=(",", ":"), allow_nan=False)
    payload = (
        payload.replace("<", r"\u003c").replace("&", r"\u0026").replace(">", r"\u003e")
    )
    template = files("freerun").joinpath("inspector.html").read_text(encoding="utf8")
    status = status_text(data["state"]).capitalize()
    return template.replace("__OUTCOME__", status).replace("__JOURNAL__", payload)


def export(data, path):
    page = render(data)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as out:
        out.write(page)
