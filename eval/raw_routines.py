# SPDX-License-Identifier: MIT
"""Account for cold-start extraction and transfer from observed bilingual receipts."""

import argparse
import json
import tempfile
from pathlib import Path

from cross_project import compact, generate

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning

# Two verified actions per receipt. Oracle identities never enter model input.
RECEIPTS = [
    ("prepare", "I verified that all three tickets record their arrival and priority."),
    (
        "fifo",
        "I routed the earliest arrival to the worker and checked that nobody arrived earlier.",
    ),
    (
        "prepare",
        "Before routing I checked every ticket for its arrival order and priority.",
    ),
    ("lifo", "I routed the most recent arrival and verified no later ticket remained."),
    (
        "prepare",
        "Each queued item had a time of arrival and priority; I verified both fields.",
    ),
    (
        "urgency",
        "The highest priority ticket was dispatched; none of the waiting priorities exceeded it.",
    ),
    ("prepare", "모든 접수 건에 도착 순서와 우선순위가 있는지 확인했다."),
    (
        "urgency",
        "우선순위 수치가 가장 큰 건을 배정하고 나머지에 더 높은 값이 없음을 확인했다.",
    ),
    ("prepare", "접수 순번과 우선순위 필드를 전체 요청에서 대조했다."),
    ("fifo", "먼저 도착한 신청을 배정했고 더 일찍 도착한 신청이 없음을 확인했다."),
    ("prepare", "대기열의 모든 항목에 도착 순번과 우선순위 값이 존재했다."),
    ("lifo", "가장 늦게 접수된 신청부터 배정했으며 더 최근에 도착한 신청은 없었다."),
]


def run(port, model):
    endpoint = f"http://127.0.0.1:{port}"
    costs = {"input": 0, "output": 0}
    owners, library, rows, published = {}, {}, [], {}
    with tempfile.TemporaryDirectory() as directory:
        atlas = Atlas(Path(directory))
        atlas.init()
        learn = Learning(atlas)
        for i, (oracle, receipt) in enumerate(RECEIPTS):
            pos, work = (i % 2) + 1, f"job-{i // 2}"
            ids = list(library)
            choices = [str(k + 1) for k in range(len(ids))] + ["new", "uncertain"]
            fields = {
                key: {"type": "string"} for key in ("title", "instruction", "criterion")
            }
            fields["match"] = {"type": "string", "enum": choices}
            schema = {
                "type": "object",
                "properties": fields,
                "required": list(fields),
                "additionalProperties": False,
            }
            candidates = {str(k + 1): library[cue] for k, cue in enumerate(ids)}
            prompt = (
                "Match this completed action to an existing method only if its purpose and success condition agree. "
                "Ignore language differences. Use new for a different method, uncertain if ambiguous. "
                "Return a short English title, reusable instruction and criterion (under ten words each).\n"
                + compact({"receipt": receipt, "methods": candidates})
            )
            answer, used = generate(endpoint, model, prompt, schema)
            for key in costs:
                costs[key] += used[key]
            result = {}
            match = answer.get("match")
            if (
                match in choices
                and match != "uncertain"
                and (pos == 1 or learn.show(work)["next_position"] == 2)
            ):
                if match == "new" and all(
                    answer.get(k) for k in ("title", "instruction", "criterion")
                ):
                    result = learn.observe(
                        work,
                        pos,
                        answer["title"],
                        answer["criterion"],
                        receipt,
                        answer["instruction"],
                        distinct=True,
                        finish_routine=pos == 2,
                    )
                elif match != "new":
                    cue = ids[int(match) - 1]
                    result = learn.observe(
                        work,
                        pos,
                        library[cue]["title"],
                        None,
                        receipt,
                        cue=cue,
                        finish_routine=pos == 2,
                    )
            cue = result.get("cue")
            correct = bool(cue) and (
                owners.get(oracle) == cue
                if oracle in owners
                else cue not in owners.values()
            )
            if correct:
                owners.setdefault(oracle, cue)
            if cue and cue not in library:
                library[cue] = {
                    k: answer[k] for k in ("title", "instruction", "criterion")
                }
            saved = result.get("pattern", {}).get("workflow_cue")
            if saved and correct and rows[-1]["correct"]:
                published[oracle] = saved
            rows.append(
                {
                    "case": i + 1,
                    "truth": oracle,
                    "correct": correct,
                    "match": match,
                    "saved": saved,
                }
            )
        return {
            "model": model,
            "observations": rows,
            "correct": sum(x["correct"] for x in rows),
            "unique_methods": len(library),
            "expected_methods": 4,
            "correct_routines": len(published),
            "expected_routines": 3,
            "tokens": costs,
            "total": sum(costs.values()),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--model", default="gemma4:latest")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.port, args.model)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print({k: v for k, v in result.items() if k != "observations"})
