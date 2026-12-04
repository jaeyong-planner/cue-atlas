# SPDX-License-Identifier: MIT
"""Compare paired next-Cue decisions. Exit 1 when an accuracy or token gate fails."""

import argparse
import json
from pathlib import Path

from task_evidence import expected_tasks, handoff_gold


def scores(path, dataset, *, historical_baseline=False):
    fixtures = dataset["cases"]
    data = json.loads(path.read_text(encoding="utf8"))
    rows = data["rows"]
    if len(rows) != len(fixtures):
        raise ValueError("incomplete cohort")
    correct = abstained = tokens = 0
    for i, (row, case) in enumerate(zip(rows, fixtures, strict=True), 1):
        request, expected = case[-2:]
        if row["case"] != i or row["expected"] != expected:
            raise ValueError("case mismatch")
        if any(type(row[k]) is not int or row[k] < 0 for k in ("input", "output")):
            raise ValueError("missing token usage")
        tokens += row["input"] + row["output"]
        if len(case) == 3:
            gold = expected_tasks(
                request, expected, dataset["task_boundaries"].get(str(i), [])
            )
            status = (
                "no_match"
                if None in expected
                else "ready"
                if len(expected) == 1
                else "split_required"
            )
            correct += row["status"] == status and row.get("tasks") == gold
            continue
        if row["project"] != case[0]:
            raise ValueError("project mismatch")
        if not historical_baseline and row.get("tasks") != handoff_gold(
            dataset, i, request, expected
        ):
            continue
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
    dataset = json.loads(args.cases.read_text(encoding="utf8"))
    cases = dataset["cases"]
    before = scores(args.before, dataset, historical_baseline=True)
    after = scores(args.after, dataset)
    if before[:2] != after[:2] or before[0] != args.cases.name:
        raise ValueError("comparison requires the same fixture and model")
    eligible, abstained, tokens = after[2:]
    if cases and len(cases[0]) == 3:
        accurate = eligible == len(cases)
        counts = f"task plans {eligible}/{len(cases)}"
    else:
        positives = sum(c[3] is not None for c in cases)
        controls = len(cases) - positives
        accurate = 0 < positives == eligible and 0 < controls == abstained
        counts = f"exact {eligible}/{positives} | abstained {abstained}/{controls}"
    passed = accurate and tokens < before[4]
    print(f"{'PASS' if passed else 'FAIL'} | {counts} | tokens {before[4]} -> {tokens}")
    raise SystemExit(0 if passed else 1)
