"""Build a deterministic source-only tarball. Compile from a fresh extraction."""

import argparse
import gzip
import hashlib
import io
import re
import tarfile
from pathlib import Path


def contents(directory):
    pending = ["main.tex"]
    members = {}
    while pending:
        name = pending.pop()
        if name in members:
            continue
        if (
            not re.fullmatch(r"[a-z0-9-]+\.tex", name)
            or (directory / name).is_symlink()
        ):
            raise ValueError(f"unexpected source {name}")
        raw = (directory / name).read_bytes()
        doc = raw.decode("ascii")
        if any(
            x in doc
            for x in (
                "??",
                "TODO",
                "internal layout",
                "placeholder",
                "pending results",
                "/Users/",
            )
        ):
            raise ValueError(f"unfinished text in {name}")
        pending.extend(
            ref.removesuffix(".tex") + ".tex"
            for ref in re.findall(r"\\input\{([^}]+)\}", doc)
        )
        members[name] = raw
    body = b"\n".join(members.values()).decode("ascii")
    bib = re.findall(r"\\bibitem\{([^}]+)\}", body)
    cites = {
        item
        for group in re.findall(r"\\cite\{([^}]+)\}", body)
        for item in group.split(",")
    }
    if set(bib) != cites or len(bib) != len(set(bib)):
        raise ValueError("uncited or missing reference")
    labels = re.findall(r"\\label\{([^}]+)\}", body)
    refs = re.findall(r"\\(?:eq)?ref\{([^}]+)\}", body)
    if not set(refs) <= set(labels) or len(labels) != len(set(labels)):
        raise ValueError("inconsistent labels")
    return members


def bundle(directory, destination):
    members = contents(directory)
    with (
        destination.open("wb") as f,
        gzip.GzipFile(fileobj=f, mode="wb", filename="", mtime=0) as zipped,
        tarfile.open(fileobj=zipped, mode="w", format=tarfile.USTAR_FORMAT) as tar,
    ):
        for name, data in sorted(members.items()):
            entry = tarfile.TarInfo(name)
            entry.mode = 0o644
            entry.size = len(data)
            entry.mtime = 0
            tar.addfile(entry, io.BytesIO(data))
    with tarfile.open(destination) as tar:
        if {item.name: tar.extractfile(item).read() for item in tar} != members:
            raise ValueError("archive did not round trip")
    print(
        len(members), "TeX files", hashlib.sha256(destination.read_bytes()).hexdigest()
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path, default=Path("paper"), nargs="?")
    args = p.parse_args()
    bundle(args.directory, args.directory / "source.tar.gz")
