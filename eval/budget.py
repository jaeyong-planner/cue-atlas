# SPDX-License-Identifier: MIT
"""Reproducible context-size comparison on a small table-review fixture."""

import tempfile
from pathlib import Path

import tiktoken

from cueatlas.atlas import Atlas, VersionGate
from cueatlas.model import Cue, Route, Step

CARDS = {
    "HEADINGS": (
        "Check column units",
        (
            "Read the unit beside each numeric column heading before comparing totals. "
            "For this fixture the input reports distance in metres. Record the unit as metres. "
            "Treat a missing unit as an error and ask for a labelled table."
        ),
    ),
    "DATES": (
        "Check date format",
        (
            "Read dates in year-month-day order and flag ambiguous fields for review. "
            "Retain the original string beside the normalized date. Verify chronological order only after parsing."
        ),
    ),
    "ROUNDING": (
        "Check rounding",
        (
            "Use the precision in the column heading. Round the displayed value once, "
            "after computing the aggregate from the original values. Keep the original precision for later checks."
        ),
    ),
    "SOURCES": (
        "Check source labels",
        (
            "Inspect the source label for each imported table and record the edition. "
            "When two tables disagree, preserve both original labels until the reviewer identifies the source of record."
        ),
    ),
}


def main():
    tokenizer = tiktoken.get_encoding("cl100k_base")
    with tempfile.TemporaryDirectory() as folder:
        atlas = Atlas(Path(folder))
        atlas.init()
        gate = VersionGate(atlas)
        for key, (summary, body) in CARDS.items():
            gate.record(
                Cue(key=key, summary=summary, body=body, version=1),
                expected=0,
                evidence="Checked the fixture",
            )
        title = "Read the unit used by the distance column."
        gate.record(
            Route(
                key="UNIT-REVIEW",
                version=1,
                summary="Inspect table units",
                steps=[Step(title=title, cues=["[[HEADINGS]]"])],
            ),
            expected=0,
            evidence="Checked the step",
        )
        current = atlas.snapshot()
        keys = [f"[[{key}]]" for key in CARDS]
        raw_bodies = "\n".join([title, *(current[key].body for key in CARDS)])
        resolved = title + "\n" + atlas.resolve(current, keys, 2000)["text"]
        index = "\n".join(
            f"[[{row['key']}]] {row['summary']}" for row in atlas.index(current)
        )
        wanted = atlas.route("UNIT-REVIEW", 2000)["steps"][0]
        selective = title + "\n" + index + "\n" + wanted["text"]
        all_needed = (
            title + "\n" + index + "\n" + atlas.resolve(current, keys, 2000)["text"]
        )
        for label, text in [
            ("bodies_only", raw_bodies),
            ("all_resolved", resolved),
            ("index_and_selected", selective),
            ("index_and_all", all_needed),
        ]:
            assert "Record the unit as metres." in text
            print(label, len(tokenizer.encode(text)))


if __name__ == "__main__":
    main()
