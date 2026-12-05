# SPDX-License-Identifier: MIT
"""Strengthen existing method IDs and score unseen requests after a recorded step."""

import argparse
import json
from pathlib import Path

from unseen_handoff import METHODS, START, execute, receipt, run

EFFECTS = {
    "oldest_first": "Earliest arrival; longest wait.",
    "newest_first": "Latest arrival; most recently submitted.",
    "highest_priority": "Highest urgency or priority rating.",
    "reject_batch": "Refuse whole invalid batch; import nothing.",
    "keep_valid_rows": "Import valid originals only; discard invalid rows.",
    "quarantine_batch": "Hold whole batch for human review.",
}

CONTRASTS = {
    "highest_priority": [
        "earliest_due_date",
        "highest_customer_value",
        "lowest_urgency",
        "rank_by_another_attribute",
    ],
    "keep_valid_rows": [
        "modify_invalid_rows_and_import_them",
        "import_and_notify",
        "additional_side_effects",
    ],
}


# Operator-provided meanings of counterexamples. They do not register a runnable method.
CONTRAST_MEANINGS = {
    "earliest_due_date": "Select by the earliest required completion or promised return time.",
    "highest_customer_value": "Select by the monetary value of a customer account.",
    "lowest_urgency": "Select the least urgent job, in ascending priority order.",
    "rank_by_another_attribute": "Rank jobs by a quantity other than arrival time or urgency.",
    "modify_invalid_rows_and_import_them": "Correct or substitute bad values, then import the modified rows.",
    "import_and_notify": "Send an acknowledgement or alert to a person as well as importing records.",
    "additional_side_effects": "Produce a separate artifact or perform another action outside the import.",
}


def checked_effect(goal):
    other = CONTRASTS.get(goal, [])
    return {
        "description": EFFECTS[goal],
        "alternatives": other,
        "contrast_descriptions": {name: CONTRAST_MEANINGS[name] for name in other},
    }


def reinforce_catalog(learn, known, first):
    queue = [
        {"id": i, "priority": p, "arrival": a, "previous_orders": orders}
        for i, p, a, orders in [("A", 2, 0, 99), ("B", 3, 1, 0), ("C", 1, 2, 1)]
    ]
    for goal, expected in [
        ("oldest_first", "A"),
        ("newest_first", "C"),
        ("highest_priority", "B"),
    ]:
        assert execute(goal, queue) == expected
    mixed = [{"id": "A", "valid": False}, {"id": "B", "valid": True}]
    for goal, expected in [
        ("reject_batch", "rejected"),
        ("keep_valid_rows", "accepted:B"),
        ("quarantine_batch", "held"),
    ]:
        assert execute(goal, mixed) == expected
    for family, rules in METHODS.items():
        for goal, (title, instruction, criterion) in rules.items():
            wf, cue = known[goal]
            proof = receipt(family, goal)
            result = learn.reinforce(
                cue,
                1,
                instruction,
                "Compared independent output cases",
                criterion,
                proof,
                checked_effect(goal),
            )
            assert result["cue"] == cue and result["version"] == 2
            work = f"reverify-{goal}"
            learn.observe(
                work, 1, START[family][0], None, "Input checked", cue=first[goal]
            )
            learn.observe(
                work,
                2,
                title,
                None,
                "Effect verified on service outputs",
                cue=cue,
                behavior=proof,
            )
            publication = learn.publish(
                work, 2, title, "Rechecked revised method", target=wf, expected_route=1
            )
            assert publication["workflow_cue"] == wf
    assert len(learn.atlas.documents().publication_pins) == len(known)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--model", default="gemma4:26b")
    parser.add_argument("--cold", action="store_true")
    args = parser.parse_args()
    data = run(args.model, args.port, args.cold, args.cases, reinforce_catalog)
    data.update(cold=args.cold, fixture=args.cases.name)
    args.out.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(data["summary"])
