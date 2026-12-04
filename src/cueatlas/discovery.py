# SPDX-License-Identifier: MIT
"""Locale-neutral discovery with Hangul and word-initial shortcuts."""

import hashlib
import json
import re
import unicodedata

CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


def fold(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def initials(label):
    label = unicodedata.normalize("NFC", label)
    words = re.findall(r"[^\W_]+", label, flags=re.UNICODE)
    local = "".join(
        CHO[(ord(c) - 0xAC00) // 588] if "가" <= c <= "힣" else c
        for word in words
        for c in word
    )
    return {fold(local), fold("".join(word[0] for word in words))}


def digest(parts):
    canonical = unicodedata.normalize(
        "NFC", json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    )
    return hashlib.sha256(canonical.encode()).hexdigest()[:32].upper()


def outcome_suffix(step):
    return [step.outcome] if step.outcome is not None else []


def recipe_digest(steps):
    return digest([[s.cues[0], s.criterion, *outcome_suffix(s)] for s in steps])


def step_tokens(steps, versions):
    return [
        digest([step.cues[0], version, step.criterion, *outcome_suffix(step)])
        for step, version in zip(steps, versions, strict=True)
    ]


def trace_tokens(route):
    return step_tokens(route.steps, route.trace.versions)


def card(doc):
    from .model import Cue, units

    row = {
        "key": doc.key,
        "kind": doc.kind,
        "summary": doc.summary,
        "summary_units": units(doc.summary),
        "version": doc.version,
        "labels": doc.labels,
    }
    if isinstance(doc, Cue) and doc.learned_criterion:
        row["criterion"] = doc.learned_criterion
        if doc.behavior_digest:
            row["behavior_digest"] = doc.behavior_digest
    if isinstance(doc, Cue) and doc.anchor:
        row["source"] = doc.anchor.model_dump()
    elif doc.kind == "route":
        row["references"] = list(
            dict.fromkeys(r[2:-2] for step in doc.steps for r in step.cues)
        )
    if doc.kind == "route" and doc.trace:
        row["observations"] = trace_tokens(doc)
    if doc.kind == "task":
        row.update(routes=doc.routes, needs=doc.needs, origins=doc.origins)
    return row


def workflow_index(route, pins):
    """Describe a published linear Route using its original Cue revisions."""
    if route.trace or any(
        len(step.cues) != 1
        or step.choices
        or step.on_fail is not None
        or step.max_retries != 2
        for step in route.steps
    ):
        return None
    keys = [step.cues[0][2:-2] for step in route.steps]
    if any(key not in pins for key in keys):
        return None
    versions = [pins[key] for key in keys]
    tokens = step_tokens(route.steps, versions)
    if route.method_pins is None:
        if route.key != "PT-" + digest(tokens):
            return None
    elif route.method_pins != versions:
        return None
    return {
        "keys": keys,
        "versions": versions,
        "tokens": tokens,
        "recipe": recipe_digest(route.steps),
        **(
            {"outcomes": [s.outcome for s in route.steps]}
            if any(s.outcome for s in route.steps)
            else {}
        ),
    }


def method_fingerprint(instruction, criterion):
    return digest([instruction, criterion])


def indexed_method_fingerprint(key, card):
    """Early learned Cue cards encoded the original fingerprint only in the key."""
    return card.get("method_fingerprint", key[4:])


def method_terms(instruction):
    # Compact, language-neutral lexical hints. Only a host can confirm equivalence.
    words = set(re.findall(r"[^\W_]+", fold(instruction)))
    return sorted(
        hashlib.sha256(w.encode()).hexdigest()[:12] for w in words if len(w) > 1
    )[:48]


def revision_card(doc, current):
    row = card(doc)
    if (
        doc.kind == "route"
        and (doc.version == 1 or doc.method_pins is not None)
        and re.fullmatch(r"PT-[A-F0-9]{32}", doc.key)
    ):
        pins = {key: current[key].version for key in row["references"]}
        index = workflow_index(doc, pins)
        if index is not None:
            row["workflow"] = index
    if doc.kind == "route" and doc.trace:
        step = doc.steps[-1]
        row["observed_label"] = [step.cues[0][2:-2], step.title]
    if doc.kind == "cue" and doc.verified_workflow_label is not None:
        row["observed_label"] = [doc.key, doc.verified_workflow_label]
    if doc.kind == "cue" and doc.learned_criterion:
        row["method_fingerprint"] = method_fingerprint(doc.body, doc.learned_criterion)
        row["method_terms"] = method_terms(doc.body)
    return row


def match_label(query, row):
    labels = [row["summary"], row["key"].replace("-", " "), *row.get("labels", [])]
    names = [(label, fold(label)) for label in labels + row.get("origins", [])]
    for label, name in names:
        if query == name:
            return 4, label
    compact = query.replace(" ", "")
    for label in labels:
        if compact in initials(label):
            return 3, label
    for label, name in names:
        if name.startswith(query):
            return 2, label
    for label, name in names:
        if query in name or (len(name) >= 3 and f" {name} " in f" {query} "):
            return 1, label
    return 0, None


def ranked(rows, query, kind=None, *, prefer_exact=False):
    query = fold(query)
    matches = []
    for row in rows:
        if kind and row["kind"] != kind:
            continue
        key = fold(row["key"])
        matched = None
        if not query:
            rank = 0
        elif query in (key, "[[" + key + "]]"):
            rank = 5
        else:
            rank, matched = match_label(query, row)
            if not rank:
                continue
        labels = row.get("labels", [])
        if len(labels) > 40:
            row = {**row, "labels": labels[:40], "label_total": len(labels)}
            if matched in labels and matched not in row["labels"]:
                row["matched_label"] = matched
        matches.append((-rank, row["key"], row))
    matches.sort(key=lambda m: m[:2])
    if prefer_exact and matches and matches[0][0] <= -4:
        best = matches[0][0]
        return [row for score, _, row in matches if score == best]
    return [row for _, _, row in matches]
