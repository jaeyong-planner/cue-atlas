# SPDX-License-Identifier: MIT
"""Protocol types, validation and deterministic context budgeting."""

import re
import unicodedata
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

KEY = r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*"
REF = re.compile(r"\[\[(" + KEY + r")\]\]")
Key = Annotated[str, Field(pattern="^" + KEY + "$", max_length=64)]
BLOCK = re.compile(
    r"ignore\s+(?:(?:all|the)\s+)?(?:previous|prior|system)\s+instructions|"
    r"(?:이전|시스템)\s*지시.{0,8}무시|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?:gh[pousr]_|sk-)[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|"
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)01[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)",
    re.IGNORECASE,
)


def units(text: str) -> int:
    return len(text.encode("utf-8"))


def safe(text: str) -> str:
    if not text.strip() or units(text) > 65536:
        raise ValueError("empty or oversized text")
    if BLOCK.search(unicodedata.normalize("NFKC", text)) or any(
        unicodedata.category(ch) in {"Cc", "Cf"} and ch not in "\n\r\t" for ch in text
    ):
        raise ValueError("content rejected by local input checks")
    return text


def reference(text: str) -> str:
    match = REF.fullmatch(text)
    if match is None or len(match[1]) > 64:
        raise ValueError("expected a bracketed Cue key")
    return match[1]


def refs(text: str) -> set[str]:
    remainder = REF.sub("", text)
    if "[[" in remainder or "]]" in remainder:
        raise ValueError("malformed reference")
    return set(REF.findall(text))


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


ProbeValue = Annotated[str, Field(min_length=1, max_length=96), AfterValidator(safe)]


class BehaviorReceipt(Model):
    """Versioned, host-executed contrast cases and their normalized outputs."""

    suite: ProbeValue
    results: dict[ProbeValue, ProbeValue] = Field(min_length=2, max_length=64)

    def fingerprint(self):
        from .discovery import digest

        return digest([self.suite, sorted(self.results.items())])


class Anchor(Model):
    path: str
    marker: str
    commit: str = Field(pattern=r"^(?:[a-f0-9]{40}|[a-f0-9]{64})$")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Choice(Model):
    key: Key
    label: str
    reason: str
    next_step: int | None = Field(default=None, ge=1)
    recommend_when: Literal["default", "after_failure"] | None = None

    @field_validator("label", "reason")
    @classmethod
    def check_text(cls, value):
        if units(value) > 500:
            raise ValueError("choice text exceeds 500 bytes")
        return safe(value)


Outcome = Annotated[
    str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$", max_length=64), AfterValidator(safe)
]


class Step(Model):
    outcome: Outcome | None = None
    choices: list[Choice] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def unique_choices(self):
        keys = [c.key for c in self.choices]
        rules = [c.recommend_when for c in self.choices if c.recommend_when]
        if len(keys) != len(set(keys)) or len(rules) != len(set(rules)):
            raise ValueError(
                "choice keys and recommendation rules must be unique per step"
            )
        return self

    criterion: str | None = None
    on_fail: int | None = Field(default=None, ge=1)
    max_retries: int = Field(default=2, ge=0, le=20)

    @field_validator("criterion")
    @classmethod
    def check_criterion(cls, value):
        return safe(value) if value is not None else None

    title: str
    cues: list[str] = Field(min_length=1, max_length=128)

    @field_validator("title")
    @classmethod
    def check_title(cls, value):
        return safe(value)

    @field_validator("cues")
    @classmethod
    def check_refs(cls, value):
        for item in value:
            reference(item)
        return value


class Document(Model):
    labels: list[str] = Field(default_factory=list, max_length=40)

    @field_validator("labels")
    @classmethod
    def check_labels(cls, values):
        for label in values:
            safe(label)
            if units(label) > 160 or label.splitlines() != [label]:
                raise ValueError("invalid discovery label")
        return list(dict.fromkeys(values))

    key: Key
    summary: str
    version: int = Field(ge=1)

    @field_validator("key")
    @classmethod
    def portable_key(cls, value):
        if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]", value):
            raise ValueError("reserved filesystem key")
        return value

    @field_validator("summary")
    @classmethod
    def check_summary(cls, value):
        if units(value) > 40 or value.splitlines() != [value]:
            raise ValueError("summary must fit 40 UTF-8 bytes on one line")
        return safe(value)


class DecisionEffect(Model):
    description: Annotated[str, Field(max_length=160), AfterValidator(safe)]
    alternatives: list[Outcome] = Field(default_factory=list, max_length=6)
    contrast_descriptions: dict[
        Outcome, Annotated[str, Field(max_length=160), AfterValidator(safe)]
    ] = Field(default_factory=dict, max_length=6)

    @model_validator(mode="after")
    def known_contrasts(self):
        if not self.contrast_descriptions.keys() <= set(self.alternatives):
            raise ValueError("a contrast description must name a declared alternative")
        return self


class Cue(Document):
    behavior_digest: str | None = Field(default=None, pattern=r"^[A-F0-9]{32}$")
    decision_effect: DecisionEffect | None = None
    verified_outcome: Outcome | None = None
    learned_criterion: str | None = None
    verified_workflow_label: str | None = None

    @model_validator(mode="after")
    def check_workflow_label(self):
        if self.decision_effect is not None:
            if (
                not self.behavior_digest
                or not self.learned_criterion
                or not self.key.startswith("ACT-")
            ):
                raise ValueError(
                    "a decision effect requires a behavior-checked learned method"
                )
            self.check_labels([self.decision_effect.description])
        if self.verified_outcome is not None and not self.behavior_digest:
            raise ValueError("a verified method outcome requires checked behavior")
        if self.verified_workflow_label is not None:
            if not re.fullmatch(r"WF-[A-F0-9]{32}", self.key):
                raise ValueError("a verified workflow label requires a workflow Cue")
            self.check_labels([self.verified_workflow_label])
        return self

    @field_validator("learned_criterion")
    @classmethod
    def check_learned_criterion(cls, value):
        return safe(value) if value is not None else None

    anchor: Anchor | None = None
    kind: Literal["cue"] = "cue"
    body: str

    @field_validator("body")
    @classmethod
    def check_body(cls, value):
        return safe(value)


class ObservationTrace(Model):
    required_outcome: Outcome | None = None
    work: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$")
    versions: list[Annotated[int, Field(ge=1)]] = Field(min_length=1, max_length=128)


class Route(Document):
    method_pins: list[Annotated[int, Field(ge=1)]] | None = Field(
        default=None, min_length=1, max_length=128
    )
    trace: ObservationTrace | None = None

    @model_validator(mode="after")
    def check_trace(self):
        if self.trace:
            safe(self.trace.work)
            if len(self.trace.versions) != len(self.steps) or any(
                len(s.cues) != 1 for s in self.steps
            ):
                raise ValueError("each observed step requires one pinned Cue")
        return self

    kind: Literal["route"] = "route"
    steps: list[Step] = Field(min_length=1, max_length=128)

    @field_validator("steps")
    @classmethod
    def check_targets(cls, steps):
        for number, step in enumerate(steps, 1):
            for choice in step.choices:
                if (
                    choice.next_step is not None
                    and not number < choice.next_step <= len(steps)
                ):
                    raise ValueError(
                        "choice destination must be a later step in this Route"
                    )
            if step.on_fail is not None and step.on_fail > number:
                raise ValueError("failure must return to this or an earlier step")
        return steps


class Task(Document):
    kind: Literal["task"] = "task"
    routes: list[Key] = Field(min_length=1, max_length=128)
    needs: list[Key] = Field(default_factory=list, max_length=128)
    origins: list[str] = Field(default_factory=list, max_length=40)

    @field_validator("origins")
    @classmethod
    def check_origins(cls, values):
        for item in values:
            safe(item)
            if len(item) > 100 or not re.fullmatch(r"[\w.:-]+", item):
                raise ValueError("use an opaque message reference")
        return list(dict.fromkeys(values))

    @field_validator("routes", "needs")
    @classmethod
    def unique(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("duplicate task dependency or Route")
        return values


def dependencies(doc: Cue | Route | Task) -> set[str]:
    found = refs(doc.summary)
    if isinstance(doc, Task):
        return found
    if isinstance(doc, Cue):
        return found | refs(doc.body) | refs(doc.learned_criterion or "")
    for step in doc.steps:
        found.update(refs(step.title))
        if step.criterion:
            found.update(refs(step.criterion))
        for choice in step.choices:
            found.update(refs(choice.label))
            found.update(refs(choice.reason))
        found.update(reference(item) for item in step.cues)
    return found


class SummaryBudgetError(ValueError):
    def __init__(self, minimum):
        self.minimum = minimum
        super().__init__(
            f"budget does not fit all requested summaries (minimum {minimum})"
        )


class Resolve:
    """Reserve minimum summaries, then expand in priority order."""

    @staticmethod
    def render(cues: list[Cue], budget: int) -> dict:
        if budget < 0:
            raise ValueError("negative budget")
        blocks = [f"[[{cue.key}]] {cue.summary}" for cue in cues]
        size = units("\n".join(blocks))
        if size > budget:
            raise SummaryBudgetError(size)
        expanded = []
        for i, cue in enumerate(cues):
            delta = units(cue.body) + 1
            if size + delta <= budget:
                blocks[i] += "\n" + cue.body
                size += delta
                expanded.append(cue.key)
        return {"text": "\n".join(blocks), "units": size, "expanded": expanded}
