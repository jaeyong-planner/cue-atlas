# SPDX-License-Identifier: MIT
"""Read-only choice among eligible methods using an operator-selected local model."""

import http.client
import json
from collections import Counter

from .model import safe, units
from .retrieval import TOP_K, decision_gate, retrieve
from .task_plan import group_parts, parts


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


def choose_local(
    request, methods, model, port=11434, *, full=False, embedding_model=None
):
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
    # Unique positive and contrast operations share a vocabulary. Opaque fallback
    # labels distinguish untagged methods and collisions.
    frequencies = Counter(row.get("outcome") for row in methods.values())
    identifiers = {}
    for i, (key, row) in enumerate(methods.items(), 1):
        name = row.get("outcome")
        label = name if name and frequencies[name] == 1 else f"#{i}"
        identifiers[label] = key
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
    spans = parts(request)
    count = len(spans)
    rankings = None
    vector_usage = {}
    digest = None
    if embedding_model and not full and len(methods) > TOP_K:
        documents = {
            label: (
                effects.get(key) or methods[key]["instruction"],
                methods[key]["criterion"],
            )
            for label, key in identifiers.items()
        }
        for label in alternatives:
            definitions = {
                row["effect"].contrast_descriptions[label]
                for row in methods.values()
                if row.get("effect") and label in row["effect"].contrast_descriptions
            }
            plain = label.replace("_", " ")
            explanation = next(iter(definitions)) if len(definitions) == 1 else plain
            documents[label] = (explanation, plain)
        rankings, vector_usage, digest = retrieve(
            port,
            embedding_model,
            [request[p.start : p.end].strip() for p in spans],
            documents,
            identifiers.keys(),
        )
        allowed_labels = {label for ranking in rankings for label, _ in ranking}
        alternatives = [label for label in alternatives if label in allowed_labels]
    displayed = {
        k: v for k, v in identifiers.items() if rankings is None or k in allowed_labels
    }
    signatures = {}
    if not full and all("steps" in row for row in methods.values()):
        groups = grouped_workflows(displayed, methods, effects)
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
        for label, key in displayed.items():
            row = methods[key]
            detail = None if full else effects.get(key)
            if not detail:
                fields = (
                    None if full else row.get("title"),
                    row["instruction"],
                    row["criterion"],
                )
                detail = " / ".join(part for part in fields if part)
            signatures[label] = ((), " ".join(detail.splitlines()))
            lines.append(f"{label}. {detail}")
    if alternatives:
        lines.append(", ".join(alternatives))
    choices = [
        *(key for key in identifiers if rankings is None or key in allowed_labels),
        *alternatives,
        "?",
    ]
    if count == 1:
        lines.append(
            "Name the requested operation. ? for a different, partial or undecided rule."
        )
        content = request
        schema = {"type": "string", "enum": choices}
    else:
        lines.append(
            "Group consecutive phrases about one task and target. Conditions and restatements belong together. New deliverables or targets start new tasks. For each task give its last phrase number and exact operation; ? for unsupported or unsettled work."
        )
        content = "\n".join(
            f"{i}. {request[p.start : p.end].strip()}" for i, p in enumerate(spans, 1)
        )
        schema = {
            "type": "array",
            "minItems": 1,
            "maxItems": count,
            "items": {
                "type": "object",
                "properties": {
                    "end": {"type": "integer", "minimum": 1, "maximum": count},
                    "op": {"type": "string", "enum": choices},
                },
                "required": ["end", "op"],
                "additionalProperties": False,
            },
        }
    prompt = "\n".join(" ".join(line.splitlines()) for line in lines)
    if units(prompt) + units(content) > 7500:
        raise ValueError("semantic candidate menu exceeds the local context budget")
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": content},
        ],
        "format": schema,
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0,
            "seed": 17,
            "num_ctx": 8192,
            "num_predict": max(48, min(2048, 24 * count + 24)),
        },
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
    if vector_usage:
        usage["llm_input"] = usage["input"]
        usage.update(vector_usage)
        usage["input"] += sum(vector_usage.values())
    try:
        answer = json.loads(result["message"]["content"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticResponseError("invalid local semantic response", usage) from exc
    groups = [{"end": 1, "op": answer}] if count == 1 else answer
    cursor = 0
    if not isinstance(groups, list) or not groups:
        raise SemanticResponseError("invalid local semantic decision", usage)
    for group in groups:
        if (
            not isinstance(group, dict)
            or set(group) != {"end", "op"}
            or type(group["end"]) is not int
            or not cursor < group["end"] <= count
            or not isinstance(group["op"], str)
            or group["op"] not in choices
        ):
            raise SemanticResponseError("invalid local semantic decision", usage)
        cursor = group["end"]
    if cursor != count:
        raise SemanticResponseError("incomplete local semantic task partition", usage)
    collisions = {
        sig
        for sig in signatures.values()
        if len(
            {
                (
                    methods[identifiers[k]]["instruction"],
                    methods[identifiers[k]]["criterion"],
                )
                for k, other in signatures.items()
                if other == sig
            }
        )
        > 1
    }
    selections = []
    evidence = []
    start = 0
    for group in groups:
        label = group["op"]
        end = group["end"]
        key = (
            identifiers[label]
            if label in displayed and signatures[label] not in collisions
            else None
        )
        for pos in range(start, end):
            passed = key is not None
            if rankings is not None:
                ranked = rankings[pos]
                reason, margin = decision_gate(label, ranked, supported=key is not None)
                passed = reason == "accepted"
                evidence.append(
                    {
                        "span": [spans[pos].start, spans[pos].end],
                        "candidates": [
                            {
                                "operation": name,
                                "executable": name in identifiers,
                                "score": round(score, 4),
                            }
                            for name, score in ranked
                        ],
                        "decision": label,
                        "accepted": passed,
                        "reason": reason,
                        "margin": round(margin, 4) if margin is not None else None,
                    }
                )
            selections.append((key if passed else None, pos > start))
        start = end
    if rankings is not None:
        return group_parts(
            request,
            spans,
            selections,
            {
                "mode": "vector",
                "eligible": len(methods),
                "model": embedding_model,
                "digest": digest,
                "spans": evidence,
            },
        ), usage
    if embedding_model and not full:
        return group_parts(
            request, spans, selections, {"mode": "exhaustive", "eligible": len(methods)}
        ), usage
    return (
        selections[0][0] if count == 1 else group_parts(request, spans, selections)
    ), usage
