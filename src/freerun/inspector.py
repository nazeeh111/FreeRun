"""Generate a self-contained, read-only copy of a verified journal."""

import json
import os
from importlib.resources import files


def render(data):
    # The payload is JSON text, never executable script or HTML markup. Store
    # nanosecond timestamps as strings to preserve their exact integer values.
    rows = [{**e, "at": str(e["at"])} for e in data["events"]]
    payload = json.dumps(rows, separators=(",", ":"), allow_nan=False)
    payload = (
        payload.replace("<", r"\u003c").replace("&", r"\u0026").replace(">", r"\u003e")
    )
    template = files("freerun").joinpath("inspector.html").read_text(encoding="utf8")
    return template.replace("__JOURNAL__", payload)


def export(data, path):
    page = render(data)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as out:
        out.write(page)
