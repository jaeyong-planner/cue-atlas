# SPDX-License-Identifier: MIT
"""Reuse a witnessed request in a new project without an intent-classification call."""

import argparse
import json
import tempfile
from pathlib import Path

from cross_project import FIRST, HOLDOUT, RULES, ask, compact, train
from verified_routines import matches

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning


def run(port, model):
    with tempfile.TemporaryDirectory() as directory:
        atlas = Atlas(Path(directory))
        atlas.init()
        learning = Learning(atlas)
        library = train(learning)
        # Source records contain the accepted ticket position and the original request.
        # The three selectors yield different positions on this fixture.
        source = [(2, 9), (1, 3), (3, 4)]
        accepted = [2, 1, 0, 0, 2, 1, 1, 0, 2, 0, 1, 2]
        for i, ((_, request), position) in enumerate(
            zip(HOLDOUT, accepted, strict=True)
        ):
            verified = [goal for goal in RULES if matches(source, goal) == [position]]
            assert len(verified) == 1
            goal = verified[0]
            work = f"source-{i}"
            learning.observe(
                work, 1, FIRST[0], FIRST[2], "Source fields checked", FIRST[1]
            )
            assert (
                learning.handoff(work, workflow_query=request)["status"] == "no_match"
            )
            result = learning.observe(
                work,
                2,
                RULES[goal][0],
                None,
                "Accepted result uniquely matched",
                cue=library[goal]["cue"],
                outcome=goal,
                finish_routine=True,
                routine_label=request,
            )
            assert result["pattern"]["workflow_cue"] == library[goal]["workflow"]
        assert len(atlas.documents().publication_pins) == len(RULES)
        endpoint = f"http://127.0.0.1:{port}"
        rows = []
        for i, (goal, request) in enumerate(HOLDOUT):
            work = f"next-{i}"
            learning.observe(
                work, 1, FIRST[0], FIRST[2], "New fields checked", FIRST[1]
            )
            card = Learning(Atlas(Path(directory))).handoff(
                work, workflow_query=request
            )
            exact = (card.get("workflow"), card.get("cue")) == (
                library[goal]["workflow"],
                library[goal]["cue"],
            )
            tickets = [
                {
                    "id": chr(65 + j),
                    "arrival": 11 + (j + i) % 3,
                    "priority": 21 + (j + i + 1) % 3,
                }
                for j in range(3)
            ]
            expected = matches([(t["arrival"], t["priority"]) for t in tickets], goal)
            expected_id = tickets[expected[0]]["id"]

            def method(c):
                return {k: c[k] for k in ("outcome", "instruction", "criterion")}

            arms = {
                "flat": [method(c) for c in library.values()],
                "indexed": method(card),
            }
            row = {"case": i + 1, "cue_exact": exact}
            for name in list(arms) if i % 2 else reversed(arms):
                prompt = (
                    "Select the ticket using the request and supplied methods. Return its id as ticket.\n"
                    + compact([{"request": request, "tickets": tickets}, arms[name]])
                )
                answer, counts = ask(
                    endpoint, model, prompt, "ticket", [t["id"] for t in tickets]
                )
                row[name] = dict(counts, correct=answer.get("ticket") == expected_id)
            rows.append(row)
        summary = {
            arm: {
                k: sum(row[arm][k] for row in rows)
                for k in ("input", "output", "correct")
            }
            for arm in ("flat", "indexed")
        }
        return {
            "model": model,
            "seen_phrases": len(accepted),
            "stored_workflows": len(RULES),
            "exact": sum(row["cue_exact"] for row in rows),
            "summary": summary,
            "rows": rows,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--model", default="gemma4:latest")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.port, args.model)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(result["summary"])
