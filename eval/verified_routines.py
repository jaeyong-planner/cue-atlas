# SPDX-License-Identifier: MIT
"""Cross-project dispatch using independently checkable behavior on ticket fixtures."""

import json
import tempfile
from pathlib import Path

from cross_project import FIRST, RULES

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning

# The submitting projects supply checked input/output pairs, never method IDs.
# Each row is (arrival, priority). Answers are zero-based indices into the rows.
RECEIPTS = [
    ("warehouse", [(2, 5), (1, 3), (3, 4)], [1, 2, 0]),
    ("maintenance", [(6, 2), (4, 1), (5, 9)], [1, 0, 2]),
]
LABELS = {
    "oldest_first": "First In First Out",
    "newest_first": "최근 접수 우선",
    "highest_priority": "Highest Priority",
}
PROBES = [
    ("helpdesk", [(3, 4), (8, 2), (5, 9)], [0, 1, 2]),
    ("returns", [(6, 7), (4, 6), (9, 5)], [1, 2, 0]),
    ("appointments", [(5, 7), (9, 3), (3, 2)], [2, 1, 0]),
    ("intake", [(8, 4), (3, 6), (7, 8)], [1, 0, 2]),
]


def matches(rows, goal):
    col, fn = {
        "oldest_first": (0, min),
        "newest_first": (0, max),
        "highest_priority": (1, max),
    }[goal]
    wanted = fn(row[col] for row in rows)
    return [n for n, row in enumerate(rows) if row[col] == wanted]


def run():
    with tempfile.TemporaryDirectory() as directory:
        atlas = Atlas(Path(directory))
        atlas.init()
        learn = Learning(atlas)
        known = {}
        for project, tickets, observed in RECEIPTS:
            for i, selected in enumerate(observed):
                passing = [g for g in RULES if matches(tickets, g) == [selected]]
                assert len(passing) == 1
                goal = passing[0]
                work = f"{project}-{i}"
                title, method, criterion = RULES[goal]
                learn.observe(work, 1, FIRST[0], FIRST[2], "Fields checked", FIRST[1])
                end = learn.observe(
                    work,
                    2,
                    title,
                    criterion,
                    "Input/output checked",
                    method,
                    distinct=True,
                    outcome=goal,
                    finish_routine=True,
                    routine_label=LABELS[goal],
                )
                if "pattern" in end:
                    known[goal] = (end["pattern"]["workflow_cue"], end["cue"])
        assert len(known) == 3
        keys = ["FIFO", "ㅊㄱㅈㅅㅇㅅ", "HP"]
        decisions = []
        for project, tickets, expected in PROBES:
            learn.observe(
                project, 1, "접수 필드 검사", FIRST[2], "Fields present", FIRST[1]
            )
            for key, gold, index in zip(keys, RULES, expected, strict=True):
                card = learn.handoff(project, workflow_query=key)
                assert card["status"] == "ready"
                decisions.append(
                    (card["workflow"], card["cue"]) == known[gold]
                    and matches(tickets, card["outcome"]) == [index]
                )
        # An ambiguous behavioral receipt supports two methods. No new observations
        # or workflows should be written from this input.
        ambiguous = [(1, 9), (2, 3)]
        assert len([g for g in RULES if matches(ambiguous, g) == [0]]) == 2
        assert (
            learn.handoff("intake", workflow_query="random selection")["status"]
            == "no_match"
        )
        return {
            "stored_workflows": len(atlas.documents().publication_pins),
            "exact_handoffs_and_correct_outputs": sum(decisions),
            "total": len(decisions),
            "model_calls": 0,
            "scope": "three preimplemented validators and deterministic ticket selectors",
        }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
