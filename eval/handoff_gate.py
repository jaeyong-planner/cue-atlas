# SPDX-License-Identifier: MIT
"""Compare paired next-Cue decisions. Exit 1 when an accuracy or token gate fails."""

import argparse
import json
from pathlib import Path


def scores(path, fixtures):
    data = json.loads(path.read_text(encoding="utf8"))
    rows = data["rows"]
    if len(rows) != len(fixtures):
        raise ValueError("incomplete cohort")
    correct = abstained = tokens = 0
    for i, (row, (project, _, _, expected)) in enumerate(
        zip(rows, fixtures, strict=True), 1
    ):
        if (row["case"], row["project"], row["expected"]) != (i, project, expected):
            raise ValueError("case mismatch")
        if any(type(row[k]) is not int or row[k] < 0 for k in ("input", "output")):
            raise ValueError("missing token usage")
        tokens += row["input"] + row["output"]
        if expected is not None:
            correct += (
                row["exact"] is True
                and row["status"] == "ready"
                and row["selected"] == expected
            )
        else:
            abstained += (
                row["exact"] is True
                and row["status"] == "no_match"
                and row["selected"] is None
            )
    return data["fixture"], data["model"], correct, abstained, tokens


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cases", "before", "after"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf8"))["cases"]
    before = scores(args.before, cases)
    after = scores(args.after, cases)
    if before[:2] != after[:2] or before[0] != args.cases.name:
        raise ValueError("comparison requires the same fixture and model")
    positives = sum(c[3] is not None for c in cases)
    eligible, abstained, tokens = after[2:]
    controls = len(cases) - positives
    passed = (
        0 < positives == eligible and 0 < controls == abstained and tokens < before[4]
    )
    print(
        f"{'PASS' if passed else 'FAIL'} | exact {eligible}/{positives} | abstained {abstained}/{controls} | tokens {before[4]} -> {tokens}"
    )
    raise SystemExit(0 if passed else 1)
