# SPDX-License-Identifier: MIT
"""Protocol types, validation and deterministic context budgeting."""

import re
import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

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


class Step(Model):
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


class Cue(Document):
    kind: Literal["cue"] = "cue"
    body: str

    @field_validator("body")
    @classmethod
    def check_body(cls, value):
        return safe(value)


class Route(Document):
    kind: Literal["route"] = "route"
    steps: list[Step] = Field(min_length=1, max_length=128)


def dependencies(doc: Cue | Route) -> set[str]:
    found = refs(doc.summary)
    if isinstance(doc, Cue):
        return found | refs(doc.body)
    for step in doc.steps:
        found.update(refs(step.title))
        found.update(reference(item) for item in step.cues)
    return found


class Resolve:
    """Reserve minimum summaries, then expand in priority order."""

    @staticmethod
    def render(cues: list[Cue], budget: int) -> dict:
        if budget < 0:
            raise ValueError("negative budget")
        blocks = [f"[[{cue.key}]] {cue.summary}" for cue in cues]
        size = units("\n".join(blocks))
        if size > budget:
            raise ValueError("budget does not fit all requested summaries")
        expanded = []
        for i, cue in enumerate(cues):
            delta = units(cue.body) + 1
            if size + delta <= budget:
                blocks[i] += "\n" + cue.body
                size += delta
                expanded.append(cue.key)
        return {"text": "\n".join(blocks), "units": size, "expanded": expanded}
