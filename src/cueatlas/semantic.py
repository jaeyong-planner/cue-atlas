# SPDX-License-Identifier: MIT
"""Read-only choice among eligible methods using an operator-selected local model."""

import http.client
import json
from collections import Counter

from .model import safe, units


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
    names = Counter(row.get("outcome") for row in methods.values())
    effect_counts = Counter(
        row["effect"].description for row in methods.values() if row.get("effect")
    )
    effects = {
        key: row["effect"].description
        for key, row in methods.items()
        if row.get("effect") and effect_counts[row["effect"].description] == 1
    }
    menu = {}
    identifiers = {}
    for key, row in methods.items():
        name = row.get("outcome")
        named = bool(name and names[name] == 1 and name != "none")
        label = name if named else "#" + key
        identifiers[label] = key
        fields = [row["instruction"], row["criterion"]]
        menu[label] = (
            fields
            if full
            else effects.get(key) or " ".join(filter(None, (row.get("title"), *fields)))
        )
    catalog = (
        grouped_workflows(identifiers, methods, effects)
        if not full and all("steps" in m for m in methods.values())
        else menu
    )
    # A previously contrasted operation may become a supported method later.
    alternatives = sorted(
        {
            name
            for row in methods.values()
            if row.get("effect")
            for name in row["effect"].alternatives
        }
        - set(names)
        - {"none"}
    )
    prompt = (
        "Classify the user's requested result. All labels are equally valid. "
        "Match the exact operation, comparison field and direction. Choose none for ambiguous or compound policies.\n"
        + json.dumps(catalog, ensure_ascii=False, separators=(",", ":"))
    )
    if alternatives:
        prompt += "\nOther labels: " + ", ".join(alternatives)
    # Reserve room for the local template and constrained response in the 8k
    # context. UTF-8 bytes conservatively bound input tokens for these models.
    if units(prompt) + units(request) > 7500:
        raise ValueError("semantic candidate menu exceeds the local context budget")
    labels = [*identifiers, *alternatives, "none"]
    schema = {"type": "string", "enum": labels}
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": request},
        ],
        "format": schema,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "seed": 17, "num_ctx": 8192, "num_predict": 64},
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
    usage = {"input": result["prompt_eval_count"], "output": result["eval_count"]}
    try:
        answer = json.loads(result["message"]["content"])
    except ValueError as exc:
        raise ValueError("invalid local semantic decision") from exc
    choice = answer
    if not isinstance(choice, str) or choice not in labels:
        raise ValueError("invalid local semantic decision")
    return identifiers.get(choice), usage
