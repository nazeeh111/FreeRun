"""Portable evidence for read-only inspection, with no provider deserialization."""

import json
import os
import sqlite3
from pathlib import Path
from tempfile import NamedTemporaryFile

from .ledger import Corrupt, Invalid, encode, replay

VERSION = "freerun-1"


def snapshot(source, destination, *, expected_head=None):
    """Export all events, including task data. Only an owner should call this."""
    if Path(destination).suffix != ".frlog":
        raise Invalid("use a .frlog destination")
    data = replay(source, expected_head=expected_head)
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as out:
        out.write(
            encode(
                {
                    "schema": VERSION,
                    "head": data["head"],
                    "records": len(data["events"]),
                }
            )
            + "\n"
        )
        for event in data["events"]:
            out.write(encode(event) + "\n")
    return data["head"]


def read_record(path, branch=None, *, expected_head=None):
    """Reverify portable receipts with the same reducer and checks used on a live journal."""
    path = Path(path)
    if path.suffix != ".frlog":
        return replay(path, branch, expected_head=expected_head)
    # A private scratch database is discarded after readback and never opened as a Session.
    with NamedTemporaryFile() as temp, path.open(encoding="ascii") as f:
        connection = sqlite3.connect(temp.name)
        try:
            header = json.loads(f.readline())
            if (
                not isinstance(header, dict)
                or header.get("schema") != VERSION
                or type(header.get("records")) is not int
                or not isinstance(header.get("head"), str)
                or not header["head"]
            ):
                raise Corrupt("invalid portable header")
            if expected_head is not None and expected_head != header["head"]:
                raise Corrupt("head mismatch")
            connection.execute(
                "CREATE TABLE records(n INTEGER PRIMARY KEY,body TEXT NOT NULL,sha TEXT NOT NULL)"
            )
            count = 0
            for count, line in enumerate(f, 1):
                item = json.loads(line)
                if not isinstance(item, dict) or encode(item) + "\n" != line:
                    raise Corrupt(f"bad portable event {count}")
                sha = item.pop("sha")
                if type(sha) is not str:
                    raise Corrupt("missing digest")
                connection.execute(
                    "INSERT INTO records VALUES (?,?,?)", (count, encode(item), sha)
                )
            if count != header["records"]:
                raise Corrupt("incomplete portable record")
            connection.commit()
        except (TypeError, ValueError, KeyError, RecursionError) as exc:
            raise Corrupt("invalid portable record") from exc
        finally:
            connection.close()
        return replay(temp.name, branch, expected_head=header["head"])
