# SPDX-License-Identifier: MIT
"""Replay the original model's assignments with and without independent synthetic probes."""

import json
import tempfile
from pathlib import Path

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning


def run():
    source = Path(__file__).with_name("raw-routine-results.json")
    proposals = json.loads(source.read_text(encoding="utf8"))["observations"]
    # Added service-test evidence, unavailable in the original text-only run.
    # Two different queues separate field inspection, first, last and urgent dispatch.
    evidence = [
        ("valid", "valid"),
        ("B", "C"),
        ("valid", "valid"),
        ("C", "A"),
        ("valid", "valid"),
        ("A", "B"),
        ("valid", "valid"),
        ("A", "B"),
        ("valid", "valid"),
        ("B", "C"),
        ("valid", "valid"),
        ("C", "A"),
    ]
    rows = []
    for guarded in (False, True):
        with tempfile.TemporaryDirectory() as directory:
            atlas = Atlas(Path(directory))
            atlas.init()
            learn = Learning(atlas, require_behavior=guarded)
            owners, registered = {}, []
            for n, (row, outputs) in enumerate(zip(proposals, evidence, strict=True)):
                signature = {
                    "suite": "two-queues-v1",
                    "results": dict(zip(("X", "Y"), outputs, strict=True)),
                }
                match = row["match"]
                args = {"title": f"Action {n}", "evidence": "Observed service reply"}
                if match == "new":
                    args.update(
                        instruction=f"Initial method {n}",
                        criterion=f"Checked result {n}",
                        distinct=True,
                    )
                else:
                    args.update(cue=registered[int(match) - 1], criterion=None)
                revision = atlas.documents().revision
                result = learn.observe(
                    f"observation-{n}",
                    1,
                    behavior=signature if guarded else None,
                    **args,
                )
                key = result.get("cue")
                if match == "new":
                    registered.append(key)
                    owners[key] = row["truth"]
                held = result["status"] == "review_existing"
                if held:
                    assert atlas.documents().revision == revision
                rows.append(
                    {
                        "case": n + 1,
                        "guarded": guarded,
                        "status": "held"
                        if held
                        else "correct"
                        if owners[key] == row["truth"]
                        else "wrong_merge",
                    }
                )
    return {
        mode: {
            status: sum(r["status"] == status for r in rows if r["guarded"] == flag)
            for status in ("correct", "wrong_merge", "held")
        }
        for mode, flag in (("unprotected", False), ("protected", True))
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
