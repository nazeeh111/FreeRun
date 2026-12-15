"""Render a verified event stream as a portable, script-free spending receipt."""

from __future__ import annotations

import os
from collections import Counter
from xml.sax.saxutils import escape

from .inspector import status_text

PAIRS = {
    "dispatch": {"verified", "rejected"},
    "validation": {"finish", "reuse", "rejected"},
    "intent": {"receipt"},
    "lookup": {"receipt"},
}

STATUS = {
    "dispatch": ("Pending", "#885218"),
    "validation": ("Pending", "#885218"),
    "verified": ("Verified", "#006854"),
    "reuse": ("Imported", "#006854"),
    "rejected": ("Rejected", "#a13c31"),
    "fail": ("Failed", "#a13c31"),
    "finish": ("Finished", "#005948"),
    "duplicate": ("Suppressed", "#885218"),
    "input": ("Changed", "#885218"),
}


def groups(events):
    """A reservation and its immediate outcome share one row. Never infer a missing result."""
    i = 1
    while i < len(events):
        start = end = events[i]
        if i + 1 < len(events):
            nxt = events[i + 1]
            if (
                nxt["kind"] in PAIRS.get(start["kind"], set())
                and nxt["branch"] == start["branch"]
                and nxt["request"] == start["request"]
            ):
                end = nxt
                i += 1
        yield start, end
        i += 1


def describe(first, last):
    q = first["request"] if isinstance(first["request"], dict) else {}
    r = last["result"] or {}
    kind = last["kind"]
    title = {
        "model": "Model decision",
        "context": "Replace notes",
        "switch": "Resume branch",
        "fork": "Fork",
        "delegate": "Delegate",
        "fail": "Close branch",
        "return": "Return to parent",
        "checkpoint": "Save checkpoint",
        "input": "Refresh input",
        "finish": "Export selection",
        "lookup": "Read status",
        "intent": "Record intent",
        "duplicate": "Repeat request",
        "receipt": "Provider receipt",
        "rejected": "Request",
        "validation": "Reserve checks",
        "verified": "Build",
        "dispatch": "Dispatch",
        "reuse": "Import",
    }.get(kind, kind)
    extra = {
        "fork": q.get("from"),
        "delegate": q.get("role"),
        "model": r.get("role"),
        "input": q.get("name"),
        "checkpoint": q.get("name"),
        "switch": q.get("name"),
    }.get(kind)
    if kind in ("verified", "reuse", "rejected") and q.get("op") in (
        "call",
        "reuse",
    ):
        if isinstance(q.get("as"), str):
            title = ("Import" if q["op"] == "reuse" else "Build") + " " + q["as"]
    elif kind in {"fork", "delegate"}:
        title += " " + q["name"]
    if kind in ("intent", "lookup", "receipt", "duplicate"):
        extra = q.get("name")
        if q.get("op") == "reconcile":
            title = "Read status"
    if kind == "finish":
        count = len(r["artifacts"])
        extra = f"{count} output" + ("s" if count != 1 else "")
    if kind in ("verified", "reuse"):
        extra = r["id"][:10]
    word, color = STATUS.get(kind, ("Recorded", "#53655f"))
    if kind == "dispatch":
        extra = q.get("tool")
    if kind == "rejected":
        extra = r.get("error", "")
    if kind == "receipt":
        word = r["status"].capitalize()
        color = "#006854" if word == "Confirmed" else "#885218"
    return title, str(extra or ""), word, color


def render(data):
    events = data["events"]
    state = data["state"]
    cap = state["policy"]["budget"]
    spent = state["spent"]
    items = list(groups(events))
    height = 218 + len(items) * 36
    text = []

    def put(x, y, value, style="body", color="#182f2a", align="start", limit=28):
        s = str(value)
        s = "".join(c if " " <= c <= "~" else "?" for c in s)
        s = s if len(s) <= limit else s[: limit - 1] + "…"
        text.append(
            f'<text x="{x}" y="{y}" class="{style}" fill="{color}" text-anchor="{align}">{escape(s)}</text>'
        )

    def line(y):
        text.append(f'<path d="M32 {y}H1008" stroke="#dbe4df"/>')

    text.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="{height}" viewBox="0 0 1040 {height}" role="img" aria-labelledby="title desc">'
    )
    text.append('<title id="title">FreeRun execution receipt</title>')
    text.append(
        f'<desc id="desc">{len(events)} events charged {spent} of {cap} units. Adjacent reservations and results are grouped.</desc>'
    )
    text.append(
        "<style>text{font-family:Arial,sans-serif;font-size:16px}.mono{font:15px Menlo,Consolas,monospace}.big{font-size:26px;font-weight:600}.small{font-size:14px}.label{font-weight:600}</style>"
    )
    text.append(f'<rect width="1040" height="{height}" rx="12" fill="#fafbf9"/>')
    text.append(
        '<path d="M34 37h26M37 37c12 0 8 14 22 14" stroke="#006854" stroke-width="3" stroke-linecap="round" fill="none"/><circle cx="58" cy="37" r="4" stroke="#006854" fill="white" stroke-width="2"/><circle cx="58" cy="51" r="4" fill="#006854"/>'
    )
    put(76, 53, "Execution receipt", "big")
    put(1008, 53, f"{spent:,} / {cap:,} units", "big", align="end", limit=38)
    counts = Counter(e["kind"] for e in events)
    put(
        32,
        84,
        f"{len(events)} events    /    {counts['verified']} builds verified    /    {counts['reuse']} imports",
        "body",
        "#50645d",
        limit=80,
    )
    put(
        1008,
        84,
        status_text(state).capitalize(),
        "label",
        "#006854" if state["status"] == "finished" else "#53655f",
        "end",
        limit=44,
    )
    text.append('<rect x="32" y="103" width="976" height="8" fill="#e1e8e2"/>')
    for x, name in (
        (32, "Step"),
        (124, "Branch"),
        (262, "Action"),
        (496, "Evidence"),
        (730, "Outcome"),
        (918, "Charge"),
        (1008, "Left"),
    ):
        put(x, 145, name, "small", "#52645e", "end" if x >= 918 else "start")
    line(156)
    total = 0
    for i, (a, b) in enumerate(items):
        y = 156 + i * 36
        charge = a["cost"] + (b["cost"] if b is not a else 0)
        title, extra, word, color = describe(a, b)
        if charge:
            x = 32 + 976 * total / cap
            width = max(0.1, 976 * charge / cap - 1)
            text.append(
                f'<rect x="{x:.2f}" y="103" width="{width:.2f}" height="8" fill="{color}"/>'
            )
        total += charge
        if i % 2 == 1:
            text.append(
                f'<rect x="32" y="{y}" width="976" height="36" fill="#f0f4f1"/>'
            )
        step = f"{a['n']:02}" if a is b else f"{a['n']:02}-{b['n']:02}"
        put(32, y + 24, step, "mono", "#53655f", limit=9)
        put(124, y + 24, a["branch"], "mono", limit=13)
        put(262, y + 24, title, "body", limit=22)
        put(496, y + 24, extra, "mono", "#53655f", limit=22)
        put(730, y + 24, word, "label", color)
        put(918, y + 24, charge, "mono", align="end")
        put(1008, y + 24, cap - total, "mono", align="end")
    if total != spent:
        raise ValueError("charge mismatch")
    line(height - 60)
    put(
        32,
        height - 24,
        "Adjacent reservations and results share a row",
        "small",
        "#52645e",
        limit=75,
    )
    put(1008, height - 24, "Head " + data["head"][:16], "mono", "#52645e", "end")
    text.append("</svg>")
    return "\n".join(text) + "\n"


def export(data, path):
    page = render(data)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as out:
        out.write(page)
