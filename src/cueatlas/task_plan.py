# SPDX-License-Identifier: MIT
"""Source-preserving task proposals for read-only handoff."""

import re
from dataclasses import dataclass

# Split at evidence boundaries, leaving all punctuation and connectors in the source.
# A phrase is only a candidate boundary: it may refine the preceding task.
BOUNDARY = re.compile(
    r"(?<=[。！？；;])(?=\S)|(?<=[。！？；;.!?])\s+|\n+"
    r"|\s+(?=(?:and(?:\s+then)?|then|also|ensuite|puis|et|und|danach|"
    r"luego|después(?!\s+de)|y|depois(?!\s+d[aeo]s?\b)|그리고|그다음|이어서)\b)"
    r"|(?:(?<=하고)|(?<=오고)|(?<=리고)|(?<=찾고)|(?<=넣고)|(?<=한 뒤)|(?<=한 후))\s+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Part:
    start: int
    end: int


@dataclass(frozen=True)
class TaskPlan:
    # Each group has one candidate key or None and one or more original spans.
    groups: tuple[tuple[str | None, tuple[Part, ...]], ...]
    retrieval: dict | None = None


QUOTED = re.compile(r'`[^`]*`|"[^"]*"|“[^”]*”|「[^」]*」|『[^』]*』')
CONNECTOR = re.compile(r"(?:and|et|und|y|그리고)", re.IGNORECASE)


def parts(text):
    # Mask literal text without changing offsets; operations quoted as content
    # are not task boundaries. All spans partition the untouched original.
    masked = QUOTED.sub(lambda m: "x" * len(m[0]), text)
    last = len(text.rstrip())
    starts = [0]
    for match in BOUNDARY.finditer(masked):
        end = match.end()
        left = masked[starts[-1] : end].strip()
        if end >= last or not left or CONNECTOR.fullmatch(left):
            continue
        if re.search(r"\b(?:between|entre|zwischen)\b", left, re.IGNORECASE) and re.match(
            r"(?:and|et|und|y)\b", masked[end:], re.IGNORECASE
        ):
            continue
        if re.search(r"\b(?:e\.g|i\.e|Dr|Mr|Ms)\.$", left, re.IGNORECASE):
            continue
        starts.append(end)
    return [Part(a, b) for a, b in zip(starts, starts[1:] + [len(text)], strict=True)]


def _literal(text, span):
    return text[span.start : span.end].strip().rstrip(".!?。！？;；").strip()


def group_parts(text, spans, selections, retrieval=None):
    groups = []
    for part, (key, refines) in zip(spans, selections, strict=True):
        if groups and key == groups[-1][0]:
            previous = groups[-1][1][-1]

            if refines or _literal(text, part) == _literal(text, previous):
                groups[-1][1].append(part)
                continue
        groups.append((key, [part]))
    return TaskPlan(tuple((key, tuple(group)) for key, group in groups), retrieval)
