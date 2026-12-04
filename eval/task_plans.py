# SPDX-License-Identifier: MIT
"""Verify every proposed task, the whole handoff and coverage of its source."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from resumed_effects import (
    Atlas,
    Learning,
    catalog,
    choose_local,
    measured_handoff,
    record_prefix,
)
from task_evidence import actual_tasks, expected_tasks


def measure(fixtures, port, model, embedding_model=None, shared=False):
    dataset = json.loads(fixtures.read_text(encoding="utf8"))
    cases = dataset["cases"]
    rows = []
    with TemporaryDirectory() as directory:
        atlas = Atlas(Path(directory))
        atlas.init()
        learn = Learning(atlas)
        known = catalog(learn, True, shared)
        names = {pair: name for name, pair in known.items()}
        for i, (family, request, expected) in enumerate(cases, 1):
            work = f"plan-{i}"
            record_prefix(learn, work, family, shared)
            revision = atlas.documents().revision
            card = measured_handoff(
                learn,
                work,
                request,
                lambda text, methods: choose_local(
                    text, methods, model, port, embedding_model=embedding_model
                ),
                ranked=bool(embedding_model),
            )
            assert revision == atlas.documents().revision
            tasks = actual_tasks(card, request, names)
            predicted = [t["selected"] for t in tasks]
            boundaries = dataset.get("task_boundaries")
            expected_status = (
                "no_match"
                if None in expected
                else "ready"
                if len(expected) == 1
                else "split_required"
            )
            exact = (
                card["status"] == expected_status
                and predicted == expected
                and [t["status"] for t in tasks]
                == ["ready" if op else "no_match" for op in expected]
            )
            if boundaries is not None:
                exact = exact and tasks == expected_tasks(
                    request, expected, boundaries.get(str(i), [])
                )
            rows.append(
                {
                    "case": i,
                    "expected": expected,
                    "actual": predicted,
                    "tasks": tasks,
                    "status": card["status"],
                    "exact": exact,
                    **card["usage"],
                    **({"retrieval": card["retrieval"]} if "retrieval" in card else {}),
                }
            )
    return {
        "fixture": fixtures.name,
        "model": model,
        "embedding_model": embedding_model,
        "exact": sum(r["exact"] for r in rows),
        "total": len(rows),
        "rows": rows,
        **{k: sum(r[k] for r in rows) for k in ("input", "output")},
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--port", type=int, default=11434)
    p.add_argument("--model", default="gemma4:26b")
    p.add_argument("--embedding-model")
    p.add_argument("--shared-prefix", action="store_true")
    args = p.parse_args()
    result = measure(
        args.cases, args.port, args.model, args.embedding_model, args.shared_prefix
    )
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print({k: v for k, v in result.items() if k != "rows"})
