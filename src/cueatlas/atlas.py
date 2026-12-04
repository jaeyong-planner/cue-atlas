# SPDX-License-Identifier: MIT
"""Versioned local reference files. The ledger replacement commits a revision."""

import hashlib
import json
import os
import re
import tempfile
import time
from collections import ChainMap
from collections.abc import Mapping
from copy import copy
from functools import lru_cache
from pathlib import Path

from filelock import FileLock

from .discovery import (
    card,
    fold,
    indexed_method_fingerprint,
    initials,
    method_terms,
    ranked,
    revision_card,
    workflow_index,
)
from .model import KEY, Cue, Resolve, Route, Task, dependencies, reference, safe, units
from .sources import inspect
from .tasks import assemble


class AtlasError(ValueError):
    """Invalid stored material or protocol request."""


def atomic(path: Path, data: bytes) -> None:
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(7):
            try:
                os.replace(temporary, path)
                break
            except PermissionError as exc:
                # Windows readers can briefly deny replacement of an open file.
                if getattr(exc, "winerror", None) not in {5, 32, 33} or attempt == 6:
                    raise
                time.sleep(0.005 * 2**attempt)
    finally:
        Path(temporary).unlink(missing_ok=True)


def encode(doc: Cue | Route | Task) -> bytes:
    meta = doc.model_dump(exclude={"body"}, exclude_none=True)
    body = doc.body if isinstance(doc, Cue) else ""
    return ("---\n" + json.dumps(meta, ensure_ascii=False) + "\n---\n" + body).encode()


def decode(raw: bytes) -> Cue | Route | Task:
    header, divider, body = raw.decode().partition("\n---\n")
    if not divider or not header.startswith("---\n"):
        raise AtlasError("invalid document front matter")
    meta = json.loads(header[4:])
    if not isinstance(meta, dict):
        raise AtlasError("invalid metadata")
    if meta.get("kind") == "cue":
        return Cue(**meta, body=body)
    if not body and meta.get("kind") == "task":
        return Task(**meta)
    if body or meta.get("kind") != "route":
        raise AtlasError("invalid route document")
    return Route(**meta)


def update_postings(index, key, before, after):
    """Keep snapshot membership immutable across ledger revisions."""
    old, new = set(before), set(after)
    for term in old - new:
        remaining = index[term] - {key}
        if remaining:
            index[term] = remaining
        else:
            del index[term]
    for term in new - old:
        index[term] = index.get(term, frozenset()) | {key}


class Documents(Mapping):
    """Read immutable documents on demand from one ledger snapshot."""

    def __init__(self, atlas, events, base=None):
        self.atlas = atlas
        self.latest = dict(base.latest) if base is not None else {}
        self.publication_pins = dict(base.publication_pins) if base is not None else {}
        self.routes_by_first_cue = (
            dict(base.routes_by_first_cue) if base is not None else {}
        )
        self.observed_labels = dict(base.observed_labels) if base is not None else {}
        self.methods_by_behavior = (
            dict(base.methods_by_behavior) if base is not None else {}
        )
        self.works_by_token = dict(base.works_by_token) if base is not None else {}
        self.workflows_by_alias = (
            dict(base.workflows_by_alias) if base is not None else {}
        )
        self.revision = (base.revision if base is not None else 0) + len(events)
        self.revision_owners = base.revision_owners if base is not None else {}
        updated_alias_sets = set()
        for event in events:
            key = event["key"]
            row = event.get("card", {})
            previous = self.latest.get(key, {}).get("card", {})
            if "behavior_digest" in row or "behavior_digest" in previous:
                update_postings(
                    self.methods_by_behavior,
                    key,
                    [previous["behavior_digest"]]
                    if "behavior_digest" in previous
                    else (),
                    [row["behavior_digest"]] if "behavior_digest" in row else (),
                )
            if key.startswith("PT-"):
                update_postings(
                    self.routes_by_first_cue,
                    key,
                    previous.get("references", [])[:1],
                    row.get("references", [])[:1],
                )
            if "observations" in row or "observations" in previous:
                update_postings(
                    self.works_by_token,
                    key,
                    previous.get("observations", []),
                    row.get("observations", []),
                )
            if key.startswith("ACT-") and row.get("criterion") and key in self.latest:
                old = self.latest[key].get("card", {})
                prior = indexed_method_fingerprint(key, old)
                fingerprint = indexed_method_fingerprint(key, row)
                if old.get("criterion") and prior != fingerprint:
                    if (
                        base is not None
                        and self.revision_owners is base.revision_owners
                    ):
                        self.revision_owners = dict(base.revision_owners)
                    for changed in (prior, fingerprint):
                        self.revision_owners[changed] = self.revision_owners.get(
                            changed, frozenset()
                        ) | {key}
            if "observed_label" in row:
                cue_key, label = row["observed_label"]
                labels = self.observed_labels.get(cue_key, {})
                if label not in labels:
                    if cue_key.startswith("WF-"):
                        terms = {fold(label)} | {
                            term for term in initials(label) if len(term) >= 2
                        }
                        update_postings(self.workflows_by_alias, cue_key, (), terms)
                    if cue_key not in updated_alias_sets:
                        labels = self.observed_labels[cue_key] = dict(labels)
                        updated_alias_sets.add(cue_key)
                    labels[label] = None
            if (
                (event["version"] == 1 or "workflow" in row)
                and row.get("kind") == "route"
                and key.startswith("PT-")
            ):
                # v0.3/v0.4 cards do not store pins. Replay to the publication point.
                self.publication_pins[key] = {
                    ref: self.latest[ref]["version"]
                    for ref in row["references"]
                    if ref in self.latest
                }
            self.latest[key] = event
        self.cache = {}

    def __iter__(self):
        return iter(self.latest)

    def __len__(self):
        return len(self.latest)

    def version(self, key):
        return self.latest[key]["version"]

    def at_version(self, key, version):
        """Read the immutable revision pinned by an observation."""
        latest = self.version(key)
        if version == latest:
            return self[key]
        if 1 <= version < latest:
            for event in self.atlas.events():
                if event["key"] == key and event["version"] == version:
                    return self.atlas.read(event)
        raise AtlasError("unknown document revision")

    def __getitem__(self, key):
        if key not in self.cache:
            self.cache[key] = self.atlas.read(self.latest[key])
        return self.cache[key]


class Atlas:
    def _ledger_signature(self):
        stat = self.path("gate.log").stat()
        return stat.st_size, stat.st_mtime_ns, stat.st_ino

    def documents(self):
        signature = self._ledger_signature()
        cached = self._document_index
        if cached is None or cached[0] != signature:
            index = Documents(self, self.events())
            if signature == self._ledger_signature():
                self._document_index = signature, index
        else:
            index = cached[1]
        view = copy(index)
        view.cache = {}  # Verify selected document bytes independently on every request.
        return view

    def plan(self, key, offset=0, limit=20):
        if offset < 0 or not 1 <= limit <= 100:
            raise AtlasError("use offset >= 0 and limit between 1 and 100")
        plan = assemble(self.documents(), key)
        steps = plan["steps"]
        return {
            "key": key,
            "total": len(steps),
            "offset": offset,
            "steps": steps[offset : offset + limit],
            "versions": plan["versions"],
        }

    def __init__(self, root: Path):
        self.root = root.resolve()
        self._catalog_cache = None
        self._document_index = None
        self.legacy_method_terms = lru_cache(maxsize=512)(self._read_method_terms)
        self.legacy_workflow_index = lru_cache(maxsize=512)(self._read_workflow_index)

    def _read_method_terms(self, key, version, sha256):
        cue = self.read({"key": key, "version": version, "sha256": sha256})
        return method_terms(cue.body)

    def _read_workflow_index(self, key, version, sha256, pins):
        route = self.read({"key": key, "version": version, "sha256": sha256})
        return workflow_index(route, dict(pins))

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
            if not isinstance(row, dict) or (set(row) - {"card"}) != {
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
            if not isinstance(row["evidence"], str) or units(row["evidence"]) > 1000:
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

    def snapshot(self, *, history=False) -> dict[str, Cue | Route | Task]:
        events = self.events()
        current = {}
        if not history:
            events = list({e["key"]: e for e in events}.values())
        for event in events:
            doc = self.read(event)
            if history:
                if "card" in event and event["card"] != (
                    revision_card(doc, current)
                    if "workflow" in event["card"]
                    or "method_fingerprint" in event["card"]
                    or "observed_label" in event["card"]
                    else card(doc)
                ):
                    raise AtlasError("search metadata mismatch")
                self.validate(doc, current)
            current[doc.key] = doc
        return current

    @staticmethod
    def validate(doc, current):
        old = current.get(doc.key)
        if (
            isinstance(old, Cue)
            and old.behavior_digest
            and (
                not isinstance(doc, Cue)
                or old.behavior_digest != doc.behavior_digest
                or old.verified_outcome != doc.verified_outcome
            )
        ):
            raise AtlasError("a protected method must retain its verified behavior")
        if old and type(old) is not type(doc):
            raise AtlasError("cannot change document kind")
        if (
            isinstance(doc, Cue)
            and doc.anchor
            and hashlib.sha256(doc.body.encode()).hexdigest() != doc.anchor.digest
        ):
            raise AtlasError("anchor digest differs from the pinned body")
        if (
            isinstance(old, Route)
            and old.trace
            and (
                not doc.trace
                or doc.trace.work != old.trace.work
                or doc.steps[:-1] != old.steps
                or doc.trace.versions[:-1] != old.trace.versions
            )
        ):
            raise AtlasError("observations are append-only")
        if isinstance(doc, Route) and doc.method_pins is not None:
            if not isinstance(old, Route) or not re.fullmatch(
                r"PT-[A-F0-9]{32}", doc.key
            ):
                raise AtlasError("only an existing learned workflow can be reinforced")
            pins = {
                reference(r): current[reference(r)].version
                for step in doc.steps
                for r in step.cues
            }
            if workflow_index(doc, pins) is None:
                raise AtlasError("reinforcement requires a verified linear workflow")
        if isinstance(doc, Route) and doc.trace:
            if doc.version != len(doc.steps) or (old and not old.trace):
                raise AtlasError("invalid observation revision")
            latest_cue = current.get(reference(doc.steps[-1].cues[0]))
            if (
                not isinstance(latest_cue, Cue)
                or latest_cue.version != doc.trace.versions[-1]
            ):
                raise AtlasError("observation requires the current Cue revision")
        if isinstance(doc, Task):
            assemble(ChainMap({doc.key: doc}, current), doc.key)
        for dep in dependencies(doc):
            if not isinstance(current.get(dep), Cue):
                raise AtlasError("reference must identify an existing Cue")

    @staticmethod
    def index(current, *, kind="cue", query=""):
        return ranked((card(d) for d in current.values()), query, kind)

    def discover(self, query="", kind=None, *, prefer_exact=False):
        signature = self._ledger_signature()
        cached = self._catalog_cache
        if cached is None or cached[0] != signature:
            snapshot = self.documents()
            rows = {
                key: event.get("card") or card(self.read(event))
                for key, event in snapshot.latest.items()
            }
            for key, labels in snapshot.observed_labels.items():
                if key in rows:
                    rows[key] = {
                        **rows[key],
                        "labels": list(dict.fromkeys([*rows[key]["labels"], *labels])),
                    }
            self._catalog_cache = (signature, rows)
        else:
            rows = cached[1]
        key = query.strip().upper()
        if key.startswith("[[") and key.endswith("]]"):
            key = key[2:-2]
        candidates = (
            [rows[key]]
            if prefer_exact
            and key in rows
            and (kind is None or rows[key]["kind"] == kind)
            else rows.values()
        )
        results = [
            dict(row)
            for row in ranked(candidates, query, kind, prefer_exact=prefer_exact)
        ]
        for row in results:
            row.pop("observations", None)
            row.pop("observed_label", None)
            row.pop("workflow", None)
            row.pop("method_fingerprint", None)
            row.pop("method_terms", None)
            if row["kind"] == "route":
                row["sources"] = [
                    rows[key]["source"]
                    for key in row["references"]
                    if "source" in rows[key]
                ]
        return results

    def source(self, key, root):
        doc = self.documents().get(key)
        if not isinstance(doc, Cue) or not doc.anchor:
            raise AtlasError("select an anchored Cue")
        return {
            "key": doc.key,
            "version": doc.version,
            "body": doc.body,
            **inspect(root, doc.anchor),
        }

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
        current = self.documents()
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

    def record(self, doc: Cue | Route | Task, *, expected: int, evidence: str) -> dict:
        def prepare(current):
            return [(doc, expected)], {"key": doc.key, "version": doc.version}

        return self.transaction(prepare, evidence)

    def transaction(self, prepare, evidence):
        """Prepare related revisions under one lock and publish one ledger replacement."""
        safe(evidence)
        if units(evidence) > 1000:
            raise AtlasError("evidence exceeds 1000 bytes")
        atlas = self.atlas
        with FileLock(atlas.path(".write.lock"), timeout=10):
            snapshot = atlas.documents()
            revisions, result = prepare(snapshot)
            current = ChainMap({}, snapshot)
            if not revisions:
                return result
            rows = []
            pending = []
            for doc, expected in revisions:
                old = current.get(doc.key)
                if (
                    expected != (old.version if old else 0)
                    or doc.version != expected + 1
                ):
                    raise AtlasError("version conflict")
                atlas.validate(doc, current)
                raw = encode(doc)
                row = {
                    "key": doc.key,
                    "version": doc.version,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "card": revision_card(doc, current),
                    "evidence": evidence,
                }
                rows.append(row)
                pending.append((atlas.revision(doc.key, doc.version), raw))
                current[doc.key] = doc
            for path, raw in pending:
                atomic(path, raw)
            log = atlas.path("gate.log")
            encoded = "".join(json.dumps(row, ensure_ascii=True) + "\n" for row in rows)
            index = Documents(atlas, rows, base=snapshot)
            atomic(log, log.read_bytes() + encoded.encode())
            atlas._document_index = atlas._ledger_signature(), index
            return result
