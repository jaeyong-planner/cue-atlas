# SPDX-License-Identifier: MIT
"""Resolve explicitly marked Markdown blocks in committed Git blobs."""

import hashlib
import re
import subprocess
from pathlib import Path, PurePosixPath

from .model import Anchor, safe


def git(root, *args):
    try:
        return subprocess.run(
            [
                "git",
                "--no-replace-objects",
                "--literal-pathspecs",
                "-C",
                str(root),
                *args,
            ],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=12,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("source repository or revision unavailable") from exc


def read_lines(root, commit, path):
    safe(path)
    rel = PurePosixPath(path)
    if (
        not path
        or path != rel.as_posix()
        or rel.is_absolute()
        or rel.suffix.lower() != ".md"
        or any(x.startswith(".") for x in rel.parts)
        or any(ord(c) < 32 or c in "\\:" for c in path)
    ):
        raise ValueError(
            "expected a relative Markdown path in the configured source directory"
        )
    entry = git(root, "ls-tree", "-z", commit, "--", path).rstrip(b"\0")
    meta, sep, name = entry.partition(b"\t")
    if (
        not sep
        or name != path.encode()
        or not meta.startswith((b"100644 blob ", b"100755 blob "))
    ):
        raise ValueError("source Markdown file missing")
    blob = meta.split()[-1].decode()
    if int(git(root, "cat-file", "-s", blob)) > 8 * 1024 * 1024:
        raise ValueError("source file exceeds size limit")
    return git(root, "cat-file", "blob", blob).decode("utf-8-sig").splitlines()


def head(root):
    return git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()


def extract(lines, path, marker, commit):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", marker):
        raise ValueError("invalid anchor ID")
    start = f"<!-- cue:{marker} -->"
    finish = f"<!-- /cue:{marker} -->"
    starts = [i for i, line in enumerate(lines) if line.strip() == start]
    ends = [i for i, line in enumerate(lines) if line.strip() == finish]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise ValueError("anchor missing, ambiguous or malformed")
    section = safe("\n".join(lines[starts[0] + 1 : ends[0]]))
    anchor = Anchor(
        path=path,
        marker=marker,
        commit=commit,
        digest=hashlib.sha256(section.encode()).hexdigest(),
    )
    return anchor, section, starts[0] + 2


def locate(root: Path | None, path: str, marker: str):
    if root is None:
        raise ValueError("configure a Git source directory with --sources")
    commit = head(root)
    return extract(read_lines(root, commit, path), path, marker, commit)


def inspect_many(root, anchors):
    status = "unverified" if root is None else "unavailable"
    results = {
        key: {**anchor.model_dump(), "status": status}
        for key, anchor in anchors.items()
    }
    if not anchors or root is None:
        return results
    try:
        commit = head(root)
    except ValueError:
        return results
    groups = {}
    for key, anchor in anchors.items():
        groups.setdefault(anchor.path, []).append((key, anchor))
    for path, group in groups.items():
        try:
            lines = read_lines(root, commit, path)
        except ValueError:
            continue
        for key, anchor in group:
            try:
                current, _, line = extract(lines, path, anchor.marker, commit)
            except ValueError:
                continue
            results[key].update(
                status="current" if current.digest == anchor.digest else "changed",
                current_commit=commit,
                line=line,
            )
    return results


def inspect(root, anchor):
    return inspect_many(root, {"source": anchor})["source"]
