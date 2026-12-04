# SPDX-License-Identifier: MIT
"""Paired-version benchmark at the third or fourth step of a longer service routine."""

import argparse
import json
import tempfile
from pathlib import Path

from next_effects import checked_effect
from task_evidence import actual_tasks, handoff_gold
from unseen_handoff import METHODS, START, receipt

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning
from cueatlas.semantic import choose_local


def record_prefix(learn, work, family, shared=False):
    steps = [("Register job", "Open a work record.", "The work record exists.")]
    if family == "batch" and not shared:
        steps.append(
            (
                "Check envelope",
                "Check that the manifest opens.",
                "Manifest is readable.",
            )
        )
    steps.append(
        ("Inspect service request", "Inspect its input data.", "Input is ready.")
        if shared
        else START[family]
    )
    for pos, (title, instruction, criterion) in enumerate(steps, 1):
        learn.observe(
            work, pos, title, criterion, "Service check", instruction, distinct=True
        )
    return len(steps)


def catalog(learn, protected, shared=False):
    known = {}
    for family, rules in METHODS.items():
        for goal, (title, instruction, criterion) in rules.items():
            proof = receipt(family, goal)
            for phase in ("learn", "recheck"):
                work = f"{phase}-{goal}"
                depth = record_prefix(learn, work, family, shared)
                method = learn.observe(
                    work,
                    depth + 1,
                    title,
                    criterion,
                    "Checked output",
                    instruction,
                    distinct=True,
                    behavior=proof,
                    outcome=goal,
                )["cue"]
                learn.observe(
                    work,
                    depth + 2,
                    "Record result",
                    "Audit entry exists",
                    "Entry verified",
                    "Write the audit entry.",
                    distinct=True,
                )
                if phase == "learn":
                    wf = learn.publish(
                        work, depth + 2, title, "Sequence checked", distinct=True
                    )["workflow_cue"]
                    known[goal] = (wf, method)
                    if protected:
                        result = learn.reinforce(
                            method,
                            1,
                            instruction,
                            "Contrast tests checked",
                            criterion,
                            proof,
                            checked_effect(goal),
                        )
                        assert result["cue"] == method and result["version"] == 2
                else:
                    publication = learn.publish(
                        work,
                        depth + 2,
                        title,
                        "Rechecked sequence",
                        target=known[goal][0],
                        expected_route=1,
                    )
                    assert (publication["workflow_cue"], method) == known[goal]
    assert len(learn.atlas.documents().publication_pins) == 6
    return known


def measured_handoff(learn, work, request, decide, ranked):
    try:
        return learn.request_handoff(work, request, decide, ranked=ranked)
    except ValueError as exc:
        usage = getattr(exc, "usage", None)
        if usage is None:
            raise
        # A billed invalid decision counts as a loss, even for a negative case.
        return {"status": "invalid_decision", "usage": usage}


def measure(fixtures, model, port, protected, embedding_model=None, shared=False):
    dataset = json.loads(fixtures.read_text(encoding="utf8"))
    cases = dataset["cases"]
    rows = []
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        atlas = Atlas(root)
        atlas.init()
        learn = Learning(atlas)
        known = catalog(learn, protected, shared)
        accepted = {wf: goal for goal, (wf, _) in known.items()}
        names = {pair: goal for goal, pair in known.items()}
        for n, (project, family, request, expected) in enumerate(cases, 1):
            work = f"{project}-{n}"
            depth = record_prefix(learn, work, family, shared)
            reader = Learning(Atlas(root))
            assert reader.handoff(work, workflow_query=request)["status"] == "no_match"

            def decide(text, methods):
                assert len(methods) == (6 if shared else 3)
                return choose_local(
                    text, methods, model, port, embedding_model=embedding_model
                )

            rev = reader.atlas.documents().revision
            card = measured_handoff(
                reader, work, request, decide, bool(embedding_model)
            )
            assert reader.atlas.documents().revision == rev
            tasks = actual_tasks(card, request, names)
            exact = (
                (card.get("workflow"), card.get("cue")) == known[expected]
                if expected
                else card["status"] == "no_match"
            )
            if "task_boundaries" in dataset:
                exact = exact and tasks == handoff_gold(dataset, n, request, expected)
            rows.append(
                {
                    "case": n,
                    "project": project,
                    "observations": depth,
                    "expected": expected,
                    "selected": accepted.get(card.get("workflow")),
                    "status": card["status"],
                    "exact": exact,
                    "tasks": tasks,
                    **card["usage"],
                    **({"retrieval": card["retrieval"]} if "retrieval" in card else {}),
                }
            )
    return {
        "fixture": fixtures.name,
        "model": model,
        "embedding_model": embedding_model,
        "checked_effects": protected,
        "rows": rows,
        "eligible_exact": sum(r["exact"] for r in rows if r["expected"]),
        "abstained_correctly": sum(r["exact"] for r in rows if not r["expected"]),
        **{k: sum(r[k] for r in rows) for k in ("input", "output")},
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--model", default="gemma4:26b")
    p.add_argument("--port", type=int, default=11434)
    p.add_argument("--checked-effects", action="store_true")
    p.add_argument("--embedding-model")
    p.add_argument("--shared-prefix", action="store_true")
    a = p.parse_args()
    result = measure(
        a.cases, a.model, a.port, a.checked_effects, a.embedding_model, a.shared_prefix
    )
    a.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print({k: v for k, v in result.items() if k != "rows"})
