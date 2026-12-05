# SPDX-License-Identifier: MIT
"""Compare a target-limited lookup contract in both orders using the local selector."""

import argparse
import json
from pathlib import Path

from cueatlas.model import DecisionEffect
from cueatlas.semantic import SemanticResponseError, choose_local


def measure(port, model, embedding_model):
    rows = []
    for summarized in (False, True):
        method = {
            "instruction": "Only in drawer B, look up the entry.",
            "criterion": "The requested entry is found in drawer B.",
            "outcome": "lookup",
        }
        if summarized:
            method["effect"] = DecisionEffect(description="Look up the entry.")
        for order in ("AB", "BA"):
            clauses = [f"In drawer {target} find the entry." for target in order]
            request = " ".join(clauses)
            try:
                plan, usage = choose_local(
                    request, {"1": method}, model, port, embedding_model=embedding_model
                )
                actual = [
                    (request[spans[0].start : spans[-1].end].strip(), key)
                    for key, spans in plan.groups
                ]
            except SemanticResponseError as exc:
                actual, usage = [], exc.usage
            expected = [
                (clause, "1" if t == "B" else None)
                for t, clause in zip(order, clauses, strict=True)
            ]
            rows.append(
                {
                    "order": order,
                    "summary": summarized,
                    "actual": actual,
                    "expected": expected,
                    "exact": actual == expected,
                    **usage,
                }
            )
    return {
        "model": model,
        "embedding_model": embedding_model,
        "rows": rows,
        "exact": sum(r["exact"] for r in rows),
        "tokens": sum(r["input"] + r["output"] for r in rows),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--model", default="gemma4:26b")
    parser.add_argument("--embedding-model", default="qwen3-embedding:0.6b")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = measure(args.port, args.model, args.embedding_model)
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print({k: v for k, v in result.items() if k != "rows"})
