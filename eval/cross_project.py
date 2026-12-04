# SPDX-License-Identifier: MIT
"""Paired cross-project handoffs with local Ollama accounting and an independent oracle."""

import argparse
import http.client
import json
import statistics
import tempfile
from pathlib import Path

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning

FIRST = (
    "Inspect tickets",
    "Read each ticket's arrival order and priority.",
    "Each ticket has both fields.",
)
RULES = {
    "oldest_first": (
        "FIFO",
        "Pick the ticket with the smallest arrival number.",
        "No earlier ticket exists.",
    ),
    "newest_first": (
        "LIFO",
        "Pick the ticket with the largest arrival number.",
        "No later ticket exists.",
    ),
    "highest_priority": (
        "Urgency",
        "Pick the ticket with the largest priority number.",
        "No ticket has higher priority.",
    ),
}
REQUESTS = [
    ("oldest_first", "오래 기다린 건부터 처리해 줘."),
    ("newest_first", "Start with the last arrival."),
    ("highest_priority", "Urgent items go first."),
    ("newest_first", "막 접수된 요청을 먼저 골라."),
    ("highest_priority", "Treat the most important request first."),
    ("oldest_first", "Who has waited the longest?"),
    ("highest_priority", "가장 시급한 요청부터."),
    ("oldest_first", "First come, first served."),
    ("newest_first", "Work backwards from the latest arrival."),
    ("oldest_first", "가장 먼저 도착한 항목부터."),
    ("newest_first", "Newest submission takes precedence."),
    ("highest_priority", "우선순위 수치가 제일 큰 항목을 골라."),
]
HOLDOUT = [
    ("newest_first", "방금 들어온 신청이 대기열의 맨 앞으로 갑니다."),
    ("oldest_first", "Attend to the earliest submission."),
    ("highest_priority", "Escoge el caso de mayor prioridad."),
    ("highest_priority", "Arrivals do not matter here. Serve the highest priority."),
    ("newest_first", "Traite la demande la plus récente."),
    ("oldest_first", "접수 번호가 가장 작은 건이 먼저예요."),
    ("oldest_first", "Atiende primero la solicitud más antigua."),
    ("highest_priority", "접수 순서보다 긴급도가 높은 건부터 처리해요."),
    ("newest_first", "Last in, first out for this batch."),
    ("highest_priority", "La priorité la plus élevée passe en premier."),
    ("oldest_first", "Handle requests in order of arrival."),
    ("newest_first", "Le toca a la última solicitud recibida."),
]


def train(learn):
    library = {}
    for project in ("warehouse", "maintenance"):
        for outcome, (label, instruction, criterion) in RULES.items():
            work = project + "-" + outcome
            learn.observe(
                work, 1, FIRST[0], FIRST[2], "Checked ticket fields", FIRST[1]
            )
            last = learn.observe(
                work,
                2,
                label,
                criterion,
                "Checked selection",
                instruction,
                distinct=True,
                outcome=outcome,
                finish_routine=True,
            )
            if project == "warehouse":
                assert "pattern" not in last
            else:
                assert last["pattern"]["status"] == "created", last
                library[outcome] = {
                    "status": "ready",
                    "workflow": last["pattern"]["workflow_cue"],
                    "cue": last["cue"],
                    "title": label,
                    "criterion": criterion,
                    "instruction": instruction,
                    "outcome": outcome,
                }
    return library


def ask(port, model, prompt, key, allowed):
    fmt = {
        "type": "object",
        "properties": {key: {"type": "string", "enum": allowed}},
        "required": [key],
        "additionalProperties": False,
    }
    return generate(port, model, prompt, fmt)


def generate(port, model, prompt, fmt):
    body = json.dumps(
        {
            "model": model,
            "stream": False,
            "think": False,
            "format": fmt,
            "prompt": prompt,
            "options": {
                "temperature": 0,
                "seed": 17,
                "num_ctx": 4096,
                "num_predict": 100,
            },
        }
    ).encode()
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    try:
        connection.request(
            "POST", "/api/generate", body, {"Content-Type": "application/json"}
        )
        with connection.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"Local Ollama returned HTTP {response.status}")
            result = json.load(response)
    finally:
        connection.close()
    try:
        answer = json.loads(result["response"])
    except ValueError:
        answer = {}
    return answer, {
        "input": result["prompt_eval_count"],
        "output": result["eval_count"],
    }


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def run(port, model, holdout):
    with tempfile.TemporaryDirectory() as directory:
        atlas = Atlas(Path(directory))
        atlas.init()
        learn = Learning(atlas)
        library = train(learn)
        rows = []
        for n, (goal, text) in enumerate(HOLDOUT if holdout else REQUESTS):
            # Three held-out applications. No project supplies a workflow or step key.
            project = ("helpdesk", "returns", "appointments")[n % 3]
            work = f"{project}-{n}"
            learn.observe(
                work,
                1,
                ("접수 확인" if n % 2 else "Check arrivals"),
                FIRST[2],
                "Observed valid ticket fields",
                FIRST[1],
            )
            indexed = Learning(Atlas(Path(directory))).handoff(work, goal)
            assert indexed == library[goal]
            menu = learn.handoff(work)
            assert menu["status"] == "choose_outcome"
            tickets = [
                {
                    "id": chr(65 + (i + n) % 3),
                    "arrival": (i + n // 3) % 3 + 1,
                    "priority": (i + n // 3 + 1) % 3 + 1,
                }
                for i in range(3)
            ]
            if goal == "highest_priority":
                expected = max(tickets, key=lambda t: t["priority"])["id"]
            else:
                expected = (min if goal == "oldest_first" else max)(
                    tickets, key=lambda t: t["arrival"]
                )["id"]
            query = {"project": project, "request": text, "tickets": tickets}

            def execute(
                cards,
                structured,
                query=query,
                goal=goal,
                tickets=tickets,
                expected=expected,
            ):
                task = dict(query, required_outcome=goal) if structured else query
                prompt = (
                    "Select the ticket using the request and supplied methods. Return its id as ticket.\n"
                    + compact([task, cards])
                )
                answer, counts = ask(
                    port, model, prompt, "ticket", [t["id"] for t in tickets]
                )
                return dict(counts, correct=answer.get("ticket") == expected)

            def display(card):
                return {
                    key: card[key] for key in ("outcome", "instruction", "criterion")
                }

            flat = [display(c) for c in library.values()]
            arms = [("flat", flat), ("indexed", display(indexed))]
            row = {
                "project": project,
                "case": n + 1,
                "cue_exact": indexed["cue"] == library[goal]["cue"],
            }
            for arm, cards in arms if n % 2 else reversed(arms):
                row[arm] = execute(cards, True)
            row["free_flat"] = execute(flat, False)
            decision, cost = ask(
                port,
                model,
                "Map the request to one of the listed outcomes. "
                "Return unknown when it is missing or ambiguous.\n"
                + compact([text, menu["methods"]]),
                "outcome",
                menu["choices"] + ["unknown"],
            )
            inferred = decision.get("outcome")
            card = (
                learn.handoff(work, inferred)
                if inferred in menu["choices"]
                else {"status": "no_match"}
            )
            use = (
                execute(display(card), False)
                if card["status"] == "ready"
                else {"input": 0, "output": 0, "correct": False}
            )
            row["free_indexed"] = {
                "input": cost["input"] + use["input"],
                "output": cost["output"] + use["output"],
                "cue_exact": card.get("cue") == library[goal]["cue"],
                "correct": use["correct"] and card.get("cue") == library[goal]["cue"],
            }
            rows.append(row)
            print(project, n + 1, flush=True)
        assert learn.handoff(work, "alphabetical") == {"status": "no_match"}
        summary = {}
        for arm in ("flat", "indexed", "free_flat", "free_indexed"):
            counts = {
                k: sum(r[arm][k] for r in rows) for k in ("input", "output", "correct")
            }
            counts["total"] = counts["input"] + counts["output"]
            summary[arm] = counts
        return {
            "model": model,
            "holdout": holdout,
            "projects_trained": 2,
            "projects_held_out": 3,
            "patterns_created": len(library),
            "rows": rows,
            "summary": summary,
            "structured_exact": sum(r["cue_exact"] for r in rows),
            "free_exact": sum(r["free_indexed"]["cue_exact"] for r in rows),
            "median_indexed_tokens": statistics.median(
                r["indexed"]["input"] + r["indexed"]["output"] for r in rows
            ),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--model", default="llama3.2:latest")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    results = run(args.port, args.model, args.holdout)
    args.out.write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(results["summary"])
