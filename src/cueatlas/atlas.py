# SPDX-License-Identifier: MIT
"""Versioned local reference files. The ledger replacement commits a revision."""

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from filelock import FileLock

from .model import KEY, Cue, Resolve, Route, dependencies, reference, safe, units


class AtlasError(ValueError):
    """Invalid stored material or protocol request."""


def atomic(path: Path, data: bytes) -> None:
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def encode(doc: Cue | Route) -> bytes:
    meta = doc.model_dump(exclude={"body"})
    body = doc.body if isinstance(doc, Cue) else ""
    return ("---\n" + json.dumps(meta, ensure_ascii=False) + "\n---\n" + body).encode()


def decode(raw: bytes) -> Cue | Route:
    header, divider, body = raw.decode().partition("\n---\n")
    if not divider or not header.startswith("---\n"):
        raise AtlasError("invalid document front matter")
    meta = json.loads(header[4:])
    if not isinstance(meta, dict):
        raise AtlasError("invalid metadata")
    if meta.get("kind") == "cue":
        return Cue(**meta, body=body)
    if body or meta.get("kind") != "route":
        raise AtlasError("invalid route document")
    return Route(**meta)


class Atlas:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, relative: str) -> Path:
        path = self.root / relative
        if path.resolve() != path or not path.is_relative_to(self.root):
            raise AtlasError("unexpected redirected atlas path")
        return path

    def init(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with FileLock(self.path(".write.lock"), timeout=10):
            self.path("history").mkdir(exist_ok=True)
            attributes = self.path(".gitattributes")
            if not attributes.exists():
                atomic(attributes, b"history/*.md -text\ngate.log -text\n")
            log = self.path("gate.log")
            if not log.exists():
                atomic(log, b"")

    def events(self) -> list[dict]:
        events = []
        versions = {}
        for line in self.path("gate.log").read_text("utf-8").splitlines():
            row = json.loads(line)
            if not isinstance(row, dict) or set(row) != {
                "key",
                "version",
                "sha256",
                "evidence",
            }:
                raise AtlasError("invalid gate event")
            key = row["key"]
            if not isinstance(key, str) or not re.fullmatch(KEY, key) or len(key) > 64:
                raise AtlasError("invalid ledger key")
            if (
                type(row["version"]) is not int
                or row["version"] != versions.get(key, 0) + 1
            ):
                raise AtlasError("nonconsecutive revision")
            if not isinstance(row["sha256"], str) or not re.fullmatch(
                "[0-9a-f]{64}", row["sha256"]
            ):
                raise AtlasError("invalid revision digest")
            if not isinstance(row["evidence"], str):
                raise AtlasError("invalid evidence")
            safe(row["evidence"])
            events.append(row)
            versions[key] = row["version"]
        return events

    def revision(self, key, version):
        return self.path(f"history/{key}.v{version}.md")

    def read(self, event):
        raw = self.revision(event["key"], event["version"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != event["sha256"]:
            raise AtlasError("revision digest mismatch")
        doc = decode(raw)
        if (doc.key, doc.version) != (event["key"], event["version"]):
            raise AtlasError("revision identity mismatch")
        return doc

    def snapshot(self, *, history=False) -> dict[str, Cue | Route]:
        events = self.events()
        current = {}
        if not history:
            events = list({e["key"]: e for e in events}.values())
        for event in events:
            doc = self.read(event)
            if history:
                self.validate(doc, current)
            current[doc.key] = doc
        return current

    @staticmethod
    def validate(doc, current):
        old = current.get(doc.key)
        if old and type(old) is not type(doc):
            raise AtlasError("cannot change document kind")
        for dep in dependencies(doc):
            if not isinstance(current.get(dep), Cue):
                raise AtlasError("reference must identify an existing Cue")

    @staticmethod
    def index(current, *, kind="cue", query=""):
        needle = query.casefold().strip()
        return [
            {
                "key": d.key,
                "summary": d.summary,
                "version": d.version,
                "summary_units": units(d.summary),
            }
            for d in sorted(current.values(), key=lambda d: d.key)
            if d.kind == kind and needle in (d.key + " " + d.summary).casefold()
        ]

    @staticmethod
    def resolve(current, references, budget):
        cues = []
        for key in dict.fromkeys(reference(r) for r in references):
            doc = current.get(key)
            if not isinstance(doc, Cue):
                raise AtlasError("unknown Cue")
            cues.append(doc)
        return Resolve.render(cues, budget)

    def route(self, name, budget):
        current = self.snapshot()
        doc = current.get(name)
        if not isinstance(doc, Route):
            raise AtlasError("unknown Route")
        return {
            "key": doc.key,
            "version": doc.version,
            "steps": [
                {"title": s.title, **self.resolve(current, s.cues, budget)}
                for s in doc.steps
            ],
        }


class VersionGate:
    def __init__(self, atlas: Atlas):
        self.atlas = atlas

    def record(self, doc: Cue | Route, *, expected: int, evidence: str) -> dict:
        safe(evidence)
        if units(evidence) > 1000:
            raise AtlasError("evidence exceeds 1000 bytes")
        atlas = self.atlas
        with FileLock(atlas.path(".write.lock"), timeout=10):
            current = atlas.snapshot()
            old = current.get(doc.key)
            if expected != (old.version if old else 0) or doc.version != expected + 1:
                raise AtlasError("version conflict")
            atlas.validate(doc, current)
            raw = encode(doc)
            row = {
                "key": doc.key,
                "version": doc.version,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "evidence": evidence,
            }
            log = atlas.path("gate.log")
            ledger = (
                log.read_bytes() + (json.dumps(row, ensure_ascii=True) + "\n").encode()
            )
            atomic(atlas.revision(doc.key, doc.version), raw)
            atomic(log, ledger)
            return {"key": doc.key, "version": doc.version}
