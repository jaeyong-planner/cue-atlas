# SPDX-License-Identifier: MIT
"""Source-preserving task proposals for read-only handoff."""

import re
from dataclasses import dataclass

# Split at evidence boundaries, leaving all punctuation and connectors in the source.
# A phrase is only a candidate boundary: it may refine the preceding task.
CONNECTOR_WORD = (
    r"and|then|also|ensuite|puis|et|und|danach|luego|después(?!\s+de)|y|"
    r"depois(?!\s+d[aeo]s?\b)|그리고|그다음|이어서"
)
BOUNDARY = re.compile(
    r"(?<=[。！？；;])(?=\S)|(?<=[。！？；;.!?])\s+|\n+"
    rf"|\s+(?=(?:{CONNECTOR_WORD})\b)"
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
CHOICE_FRAME = re.compile(r"\b(?:between|entre|zwischen)\b", re.IGNORECASE)
CONNECTOR = re.compile(
    rf"(?:{CONNECTOR_WORD})(?:\s+(?:{CONNECTOR_WORD}))*", re.IGNORECASE
)


ADDITIVE = re.compile(
    r"^(?:(?:and|then|and then|et|puis|y|und|그리고)\s+)?"
    r"(?:also|additionally|in addition|en plus|également|además|zusätzlich|auch|또한|추가로)\b",
    re.IGNORECASE,
)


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
        # A named identifier such as ledger Y can also spell a conjunction.
        # Preserve the identifier before considering it as a phrase boundary.
        scope = SCOPE.match(masked[starts[-1] :])
        if scope and end == starts[-1] + scope.start("target"):
            continue
        if re.match(r"(?:if|when)\b", left, re.IGNORECASE) and re.match(
            r"then\b", masked[end:], re.IGNORECASE
        ):
            continue
        if CHOICE_FRAME.search(left) and re.match(
            r"(?:and|et|und|y)\b", masked[end:], re.IGNORECASE
        ):
            continue
        if re.search(r"\b(?:e\.g|i\.e|Dr|Mr|Ms)\.$", left, re.IGNORECASE):
            continue
        starts.append(end)
    return [Part(a, b) for a, b in zip(starts, starts[1:] + [len(text)], strict=True)]


def _literal(text, span):
    return text[span.start : span.end].strip().rstrip(".!?。！？;；").strip()


# A named scope at the start of the clause, followed by the operation.
# Only one identifier may vary; changes in the requested action stay on
# the ordinary semantic path.
SCOPE = re.compile(
    r"^(?:(?i:from|in|for|dans|pour|en|para|aus|für|em)\s+"
    r"(?:(?i:the|le|la|les|el|las|los|der|die|das|o|a)\s+)?[\w-]+\s+|[가-힣]+\s+)"
    r"(?P<target>[A-Z](?:\d+)?|\d+|\"[^\"\n]+\"|“[^”\n]+”)(?=[\s,:]|에서|의\s)"
)


def named_targets(request, spans):
    """Return a shared source template and its ordered target IDs, if unambiguous."""
    if len(spans) < 2:
        return None
    shapes, targets = set(), []
    template = None
    for span in spans:
        clause = _literal(request, span)
        match = SCOPE.match(clause)
        if not match or not clause[match.end() :].strip(" ,:"):
            return None
        shapes.add((clause[: match.start("target")], clause[match.end("target") :]))
        if template is None:
            # Keep the first clause's original punctuation in the model input.
            source = request[span.start : span.end].strip()
            template = (
                source[: match.start("target")]
                + "{target}"
                + source[match.end("target") :]
            )
        targets.append(match["target"])
    if len(shapes) == 1 and len(set(targets)) == len(spans):
        return template, targets
    return None


def parallel_scopes(request, spans):
    return named_targets(request, spans) is not None


def changed_target_starts(request, spans):
    """Preserve a change of named target even when intervening clauses have no ID."""
    previous = None
    starts = set()
    for position, span in enumerate(spans):
        scope = SCOPE.match(_literal(request, span))
        if scope is None:
            continue
        if previous is not None and previous != scope["target"]:
            starts.add(position)
        previous = scope["target"]
    return starts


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
