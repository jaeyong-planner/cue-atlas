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


def step_tokens(steps, versions):
    return [
        digest([step.cues[0], version, step.criterion])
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


def ranked(rows, query, kind=None, *, prefer_exact=False):
    query = fold(query)
    matches = []
    for row in rows:
        if kind and row["kind"] != kind:
            continue
        key = fold(row["key"])
        labels = [row["summary"], row["key"].replace("-", " "), *row.get("labels", [])]
        names = [fold(s) for s in labels + row.get("origins", [])]
        if not query:
            rank = 0
        elif query in (key, "[[" + key + "]]"):
            rank = 5
        elif query in names:
            rank = 4
        elif any(query.replace(" ", "") in initials(s) for s in labels):
            rank = 3
        elif any(n.startswith(query) for n in names):
            rank = 2
        elif any(query in n for n in names) or any(
            len(n) >= 3 and f" {n} " in f" {query} " for n in names
        ):
            rank = 1
        else:
            continue
        matches.append((-rank, row["key"], row))
    matches.sort(key=lambda m: m[:2])
    if prefer_exact and matches and matches[0][0] <= -4:
        best = matches[0][0]
        return [row for score, _, row in matches if score == best]
    return [row for _, _, row in matches]
