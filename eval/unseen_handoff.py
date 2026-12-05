# SPDX-License-Identifier: MIT
"""Paired one-call handoffs on a frozen set. No aliases or target outcomes in requests."""

import argparse
import json
import tempfile
from pathlib import Path

from cross_project import FIRST, RULES

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning
from cueatlas.semantic import choose_local

ROOT = Path(__file__).parent
START = {
    "queue": FIRST,
    "batch": (
        "Inspect batch",
        "Validate the input rows.",
        "Every row has a validation result.",
    ),
}
METHODS = {
    "queue": RULES,
    "batch": {
        "reject_batch": (
            "Reject batch",
            "Reject the entire submission if any row is invalid.",
            "No records are imported and the submission is marked rejected.",
        ),
        "keep_valid_rows": (
            "Keep valid rows",
            "Import the valid rows and discard invalid rows.",
            "Every valid row and no invalid row is imported.",
        ),
        "quarantine_batch": (
            "Quarantine batch",
            "Hold the whole invalid batch for human review.",
            "Nothing is imported until the reviewer releases the batch.",
        ),
    },
}


def execute(method, data):
    if method in RULES:
        field, extreme = {
            "oldest_first": ("arrival", min),
            "newest_first": ("arrival", max),
            "highest_priority": ("priority", max),
        }[method]
        return extreme(data, key=lambda r: r[field])["id"]
    if all(row["valid"] for row in data):
        return "accepted:" + ",".join(row["id"] for row in data)
    if method == "keep_valid_rows":
        return "accepted:" + ",".join(row["id"] for row in data if row["valid"])
    return {"reject_batch": "rejected", "quarantine_batch": "held"}[method]


def inputs(family, n):
    if family == "batch":
        return [{"id": chr(65 + j), "valid": (j + n) % 3 != 0} for j in range(3)]
    return [
        {"id": chr(65 + j), "arrival": (j + n) % 3, "priority": (j + n + 1) % 3}
        for j in range(3)
    ]


def receipt(family, method):
    return {
        "suite": family + "-v1",
        "results": {f"case-{n}": execute(method, inputs(family, n)) for n in (0, 1, 2)},
    }


def setup(learn):
    known = {}
    first_cues = {}
    for source in ("operations", "intake"):
        for family, rules in METHODS.items():
            name, act, test = START[family]
            for method, (label, instruction, criterion) in rules.items():
                work = f"{source}-{method}"
                first = learn.observe(
                    work, 1, name, test, "Fields checked", act, distinct=True
                )
                first_cues[method] = first["cue"]
                result = learn.observe(
                    work,
                    2,
                    label,
                    criterion,
                    "Service output checked",
                    instruction,
                    outcome=method,
                    distinct=True,
                    behavior=receipt(family, method),
                    finish_routine=True,
                )
                if source == "intake":
                    known[method] = (result["pattern"]["workflow_cue"], result["cue"])
    return known, first_cues


def run(
    model,
    port,
    cold=False,
    cases_file=ROOT / "unseen-projects.json",
    prepare_catalog=None,
):
    cases = json.loads(cases_file.read_text(encoding="utf8"))["cases"]
    with tempfile.TemporaryDirectory() as folder:
        atlas = Atlas(Path(folder))
        atlas.init()
        learn = Learning(atlas)
        known, first_cues = setup(learn)
        if prepare_catalog is not None:
            prepare_catalog(learn, known, first_cues)
        workflows = {workflow: method for method, (workflow, _) in known.items()}
        wrong_proposals = 0
        before = atlas.documents().revision
        for family, rules in METHODS.items():
            for expected in rules:
                for incorrect in rules.keys() - {expected}:
                    result = learn.observe(
                        "crosscheck",
                        1,
                        "Checked",
                        None,
                        "Service output checked",
                        cue=known[incorrect][1],
                        behavior=receipt(family, expected),
                        finish_routine=True,
                    )
                    assert result["status"] == "review_existing" and result[
                        "candidates"
                    ] == [known[expected][1]]
                    wrong_proposals += 1
        assert atlas.documents().revision == before
        rows = []
        for n, (project, family, request, expected) in enumerate(cases):
            work = f"{project}-{n}"
            name, act, test = START[family]
            if not cold:
                learn.observe(work, 1, name, test, "New project fields checked", act)
            assert learn.handoff(work, workflow_query=request)["status"] == "no_match"
            row = {
                "case": n + 1,
                "project": project,
                "family": family,
                "expected": expected,
            }
            revision = atlas.documents().revision
            for arm in ("full", "compact") if n % 2 else ("compact", "full"):
                card = learn.request_handoff(
                    work,
                    request,
                    lambda q, m, full=(arm == "full"): choose_local(
                        q, m, model, port, full=full
                    ),
                )
                exact = (
                    (card.get("workflow"), card.get("cue"))
                    == (
                        known[expected][0],
                        first_cues[expected] if cold else known[expected][1],
                    )
                    if expected
                    else card["status"] == "no_match"
                )
                row[arm] = {
                    **card["usage"],
                    "selected": workflows.get(card.get("workflow")),
                    "status": card["status"],
                    "exact": exact,
                }
                if expected and card["status"] == "ready" and not cold:
                    # Record actual service result separately from method selection.
                    row[arm]["result"] = execute(card["outcome"], inputs(family, n + 7))
            assert atlas.documents().revision == revision
            rows.append(row)
            print(model, n + 1, flush=True)
        summary = {}
        for arm in ("full", "compact"):
            summary[arm] = {
                "eligible_exact": sum(r[arm]["exact"] for r in rows if r["expected"]),
                "controls_abstained": sum(
                    r[arm]["exact"] for r in rows if not r["expected"]
                ),
                **{key: sum(r[arm][key] for r in rows) for key in ("input", "output")},
                "eligible_tokens": sum(
                    r[arm]["input"] + r[arm]["output"] for r in rows if r["expected"]
                ),
            }
        return {
            "model": model,
            "wrong_merges_blocked": wrong_proposals,
            "workflows": len(known),
            "summary": summary,
            "cases": rows,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cases", type=Path, default=ROOT / "unseen-projects.json")
    parser.add_argument(
        "--cold",
        action="store_true",
        help="pass only the unseen request into an empty target work",
    )
    args = parser.parse_args()
    result = run(args.model, args.port, args.cold, args.cases)
    result["cold"] = args.cold
    result["fixture"] = args.cases.name
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(result["summary"])
