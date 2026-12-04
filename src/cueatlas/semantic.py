# SPDX-License-Identifier: MIT
"""Read-only choice among eligible methods using an operator-selected local model."""

import http.client
import json
from collections import Counter

from .model import safe, units


class SemanticResponseError(ValueError):
    """A model call completed but its decision could not be used."""

    def __init__(self, message, usage):
        self.usage = usage
        super().__init__(
            f"{message} (input={usage['input']}, output={usage['output']})"
        )


def grouped_workflows(identifiers, methods, effects=None):
    """Share verified prefix steps and describe each eligible final method."""
    groups = {}
    for label, key in identifiers.items():
        steps = methods[key]["steps"]
        prefix = tuple(steps[:-1])
        groups.setdefault(prefix, {})[label] = (
            effects.get(key, steps[-1]) if effects else steps[-1]
        )
    return [
        {"shared_steps": prefix, "final_steps": finals}
        for prefix, finals in groups.items()
    ]


def choose_local(request, methods, model, port=11434, *, full=False):
    if not model or not 0 < port < 65536:
        raise ValueError("configure a local model and a valid loopback port")
    safe(request)
    if units(request) > 4096:
        raise ValueError("request exceeds 4096 UTF-8 bytes")
    names = {row.get("outcome") for row in methods.values()}
    effect_counts = Counter(
        row["effect"].description for row in methods.values() if row.get("effect")
    )
    effects = {
        key: row["effect"].description
        for key, row in methods.items()
        if row.get("effect") and effect_counts[row["effect"].description] == 1
    }
    # Neutral identifiers keep outcome names from competing with abstentions.
    identifiers = {str(i): key for i, key in enumerate(methods, 1)}
    signatures = {}
    if not full and all("steps" in row for row in methods.values()):
        groups = grouped_workflows(identifiers, methods, effects)
        lines = []
        for group in groups:
            if group["shared_steps"]:
                lines.append(
                    "Shared prerequisites: "
                    + json.dumps(
                        group["shared_steps"], ensure_ascii=False, separators=(",", ":")
                    )
                )
            for label, action in group["final_steps"].items():
                detail = action if isinstance(action, str) else " / ".join(action)
                signatures[label] = (
                    group["shared_steps"],
                    " ".join(detail.splitlines()),
                )
                lines.append(f"{label}. {detail}")
    else:
        lines = []
        for label, key in identifiers.items():
            row = methods[key]
            detail = None if full else effects.get(key)
            if not detail:
                parts = (
                    None if full else row.get("title"),
                    row["instruction"],
                    row["criterion"],
                )
                detail = " / ".join(part for part in parts if part)
            signatures[label] = ((), " ".join(detail.splitlines()))
            lines.append(f"{label}. {detail}")
    alternatives = sorted(
        {
            name
            for row in methods.values()
            if row.get("effect")
            for name in row["effect"].alternatives
        }
        - names
        - {"none"}
    )
    if alternatives:
        lines.append("0: " + ", ".join(name.replace("_", " ") for name in alternatives))
    lines.append(
        "State the whole intent briefly in English, or #UNDECIDED if no policy was chosen. Pick the exact policy; 0 for indecision, extras or mismatch."
    )
    prompt = "\n".join(" ".join(line.splitlines()) for line in lines)
    if units(prompt) + units(request) > 7500:
        raise ValueError("semantic candidate menu exceeds the local context budget")
    choices = [0, *range(1, len(identifiers) + 1)]
    schema = {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "maxLength": 100},
            "pick": {"type": "integer", "enum": choices},
        },
        "required": ["intent", "pick"],
        "additionalProperties": False,
    }
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": request},
        ],
        "format": schema,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "seed": 17, "num_ctx": 8192, "num_predict": 96},
    }
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    try:
        conn.request(
            "POST",
            "/api/chat",
            json.dumps(body).encode(),
            {"Content-Type": "application/json"},
        )
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError(
                    f"local semantic matcher returned HTTP {response.status}"
                )
            result = json.load(response)
    finally:
        conn.close()
    try:
        usage = {"input": result["prompt_eval_count"], "output": result["eval_count"]}
    except (KeyError, TypeError) as exc:
        raise ValueError("missing local semantic token usage") from exc
    if any(type(count) is not int or count < 0 for count in usage.values()):
        raise ValueError("invalid local semantic token usage")
    try:
        answer = json.loads(result["message"]["content"])
        intent, choice = answer["intent"], answer["pick"]
        if (
            set(answer) != {"intent", "pick"}
            or not isinstance(intent, str)
            or not intent.strip()
            or len(intent) > 100
        ):
            raise ValueError("invalid intent summary")
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticResponseError("invalid local semantic response", usage) from exc
    if type(choice) is not int or choice not in choices:
        raise SemanticResponseError("invalid local semantic decision", usage)
    if (
        not choice
        or intent.strip().rstrip(".!?…。！？").strip().casefold() == "#undecided"
    ):
        return None, usage
    label = str(choice)
    same_display = [
        methods[identifiers[k]]
        for k, sig in signatures.items()
        if sig == signatures[label]
    ]
    if len({(m["instruction"], m["criterion"]) for m in same_display}) > 1:
        return None, usage
    return identifiers[label], usage
