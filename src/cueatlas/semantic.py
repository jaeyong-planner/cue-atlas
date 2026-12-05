# SPDX-License-Identifier: MIT
"""Read-only choice among eligible methods using an operator-selected local model."""

import http.client
import json
from collections import Counter

from .model import safe, units
from .retrieval import JUDGE_WEIGHT, REMAINDER, TOP_K, decision_gate, retrieve
from .task_plan import (
    ADDITIVE,
    CHOICE_FRAME,
    CONNECTOR,
    changed_target_starts,
    group_parts,
    named_targets,
    parts,
)

SINGLE_INSTRUCTION = (
    "Name the requested operation. ? for a different, partial or undecided rule."
)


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


def _chat(model, port, prompt, content, schema, max_output):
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
            "num_predict": max_output,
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
    return result, usage


def _decision(usage, model, port, prompt, content, schema, max_output):
    result, spent = _chat(model, port, prompt, content, schema, max_output)
    usage["input"] += spent["input"]
    usage["output"] += spent["output"]
    if "llm_input" in usage:
        usage["llm_input"] += spent["input"]
    try:
        return json.loads(result["message"]["content"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticResponseError("invalid local semantic response", usage) from exc


def _verify(model, port, usage, rule, fields):
    content = json.dumps(fields, ensure_ascii=False, separators=(",", ":"))
    if units(content) + units(rule) > 7500:
        return False
    answer = _decision(usage, model, port, rule, content, {"type": "boolean"}, 8)
    if type(answer) is not bool:
        raise SemanticResponseError("invalid contract check", usage)
    return answer


def _exact_method(model, port, usage, method, phrase):
    return _verify(
        model,
        port,
        usage,
        "Does this phrase request exactly this operation, with its selection "
        "rule and no extra deliverable? Uncertain, partial or incompatible means false.",
        {
            "phrase": phrase,
            "operation": method["instruction"],
            "criterion": method["criterion"],
        },
    )


def _same_task(model, port, usage, method, previous, fragment):
    if previous.strip() == fragment.strip():
        return True
    return _verify(
        model,
        port,
        usage,
        "Would performing this operation alone on the original target also fulfill the "
        "last phrase? Conditions and exclusions can be covered. New outputs, recipients, "
        "actions or targets require separate work. Answer false when uncertain.",
        {
            "operation": method["instruction"],
            "criterion": method["criterion"],
            "previous": previous.strip(),
            "last_phrase": fragment.strip(),
        },
    )


def _partition_covers(groups, choices, count):
    cursor = 0
    if not isinstance(groups, list):
        return False
    for group in groups:
        if (
            not isinstance(group, dict)
            or set(group) != {"end", "op"}
            or type(group["end"]) is not int
            or not cursor < group["end"] <= count
            or group["op"] not in choices
        ):
            return False
        cursor = group["end"]
    return cursor == count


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
    if embedding_model and not full and (len(methods) > TOP_K or count > 1):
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
        if (
            count > 1
            and len(methods) <= 2 * TOP_K
            and sum(
                units(documents[label][0]) + units(documents[label][1])
                for label in identifiers
            )
            <= 1500
        ):
            allowed_labels.update(identifiers)
        if len(methods) > TOP_K:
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
    scope = named_targets(request, spans)
    independent_scopes = scope is not None
    additive_pair = False
    if not independent_scopes and count == 2 and rankings is not None:
        tail = request[spans[1].start : spans[1].end].strip()
        # A conjunction can introduce either a refinement or another duty.
        # Isolate it when evidence changes from executable to a counterexample.
        additive_pair = bool(
            ADDITIVE.match(tail)
            or (
                CONNECTOR.fullmatch(tail.split()[0].strip(",;:"))
                and rankings[0]
                and rankings[1]
                and rankings[0][0][0] in identifiers
                and rankings[1][0][0] not in identifiers
                and not REMAINDER.search(tail)
            )
        )
    if independent_scopes:
        # The source already fixes every task boundary. Judge the actual selection
        # criterion at each named target without borrowing another target's label.
        _, ids = scope
        ranked_labels = (
            [dict(ranking) for ranking in rankings] if rankings is not None else None
        )
        permitted = (
            set().union(*ranked_labels) if ranked_labels is not None else displayed
        )
        menu = {}
        exclusions = {}
        for label, key in displayed.items():
            if label not in permitted:
                continue
            row = methods[key]
            # The checked summary can omit a target limitation in the original contract.
            menu[label] = " / ".join(
                dict.fromkeys(
                    field for field in (row["instruction"], row["criterion"]) if field
                )
            )
            effect = row.get("effect")
            if effect:
                for name in effect.alternatives:
                    if name not in names:
                        description = effect.contrast_descriptions.get(
                            name, name.replace("_", " ")
                        )
                        exclusions[description] = None
        counts = Counter(menu.values())
        menu = {
            label: rule
            for label, rule in menu.items()
            if counts[rule] == 1
            and rule not in exclusions
            and rule != "Other or unclear"
        }
        menu["?"] = "Other or unclear"
        lines = [
            "Match each clause to its exact rule and target.",
            *(f"{name}: {definition}" for name, definition in menu.items()),
        ]
        if exclusions:
            lines.append("Also answer ? for: " + " ".join(exclusions))
        content = json.dumps(
            {
                target: request[span.start : span.end].strip()
                for target, span in zip(ids, spans, strict=True)
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        schema = {
            "type": "object",
            "required": ids,
            "additionalProperties": False,
            "properties": {
                target: {
                    "type": "string",
                    "enum": [
                        name
                        for name in menu
                        if name == "?"
                        or ranked_labels is None
                        or name in ranked_labels[pos]
                    ],
                }
                for pos, target in enumerate(ids)
            },
        }
    elif count == 1 or additive_pair:
        content = request[: spans[0].end].strip() if additive_pair else request
        lines.append(
            "Which operation has the requester actually chosen? ? if the choice is still open, "
            "partial or unsupported."
            if CHOICE_FRAME.search(content)
            else SINGLE_INSTRUCTION
        )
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
    usage = {"input": sum(vector_usage.values()), "output": 0}
    if vector_usage:
        usage.update(llm_input=0, **vector_usage)
    answer = _decision(
        usage,
        model,
        port,
        prompt,
        content,
        schema,
        max(48, min(2048, (80 if independent_scopes else 24) * count + 24)),
    )
    groups = [{"end": 1, "op": answer}] if count == 1 else answer
    if independent_scopes:
        if (
            not isinstance(answer, dict)
            or set(answer) != set(ids)
            or any(
                not isinstance(value, str) or value not in menu
                for value in answer.values()
            )
        ):
            raise SemanticResponseError("invalid named-target decisions", usage)
        groups = [{"end": i, "op": answer[target]} for i, target in enumerate(ids, 1)]
    elif additive_pair:
        # The second phrase is resolved independently in the per-span pass.
        groups = [{"end": 1, "op": answer}, {"end": 2, "op": "?"}]
    scope_starts = (
        changed_target_starts(request, spans) if not independent_scopes else set()
    )
    if not _partition_covers(groups, choices, count) or not scope_starts.issubset(
        {group["end"] for group in groups}
    ):
        if (rankings is None and not scope_starts) or count == 1 or additive_pair:
            raise SemanticResponseError("invalid local semantic decision", usage)
        # Recover once using one independent label per original phrase. Never
        # infer the missing tail from a partial or overlapping partition.
        repair_prompt = "\n".join(
            lines[:-1] + ["Label every line independently. ? for unsupported."]
        )
        operations = _decision(
            usage,
            model,
            port,
            repair_prompt,
            content,
            {
                "type": "array",
                "minItems": count,
                "maxItems": count,
                "items": {"type": "string", "enum": choices},
            },
            max(48, min(2048, 12 * count)),
        )
        if (
            not isinstance(operations, list)
            or len(operations) != count
            or any(op not in choices for op in operations)
        ):
            raise SemanticResponseError(
                "incomplete local semantic task partition", usage
            )
        groups = [{"end": i, "op": op} for i, op in enumerate(operations, 1)]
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
    group_index = 0
    start = 0
    label = groups[0]["op"]
    for pos, span in enumerate(spans):
        new_group = pos == 0 or pos == groups[group_index]["end"]
        if new_group and pos:
            group_index += 1
        if new_group or independent_scopes:
            label = groups[group_index]["op"]
        fragment = request[span.start : span.end].strip()
        additive = (
            pos > 0 and rankings is not None and ADDITIVE.match(fragment) is not None
        )
        if (pos == 1 and additive_pair) or (additive and not new_group):
            # Resolve an explicitly added duty without letting the preceding task
            # supply either its meaning or its Cue. Reuse this phrase's ranking.
            menu = {name for name, _ in rankings[pos]}
            executable = [name for name in displayed if name in menu]
            contrasts = sorted(menu - identifiers.keys())
            options = [*executable, *contrasts, "?"]
            prompt_lines = [f"{name}. {signatures[name][1]}" for name in executable]
            if contrasts:
                prompt_lines.append(", ".join(contrasts))
            prompt_lines.append(SINGLE_INSTRUCTION)
            local_prompt = "\n".join(prompt_lines)
            label = "?"
            if units(local_prompt) + units(fragment) <= 7500:
                label = _decision(
                    usage,
                    model,
                    port,
                    local_prompt,
                    fragment,
                    {"type": "string", "enum": options},
                    48,
                )
                if label not in options:
                    raise SemanticResponseError(
                        "invalid independent phrase decision", usage
                    )
            new_group = True
        key = (
            identifiers.get(label)
            if label in displayed and signatures[label] not in collisions
            else None
        )
        continuation = not new_group and not independent_scopes
        preceding_key = selections[-1][0] if pos else None
        same = None
        if (
            new_group
            and not independent_scopes
            and pos not in scope_starts
            and preceding_key is not None
            and rankings is not None
            and (
                key == preceding_key
                or (
                    not additive
                    and rankings[pos]
                    and identifiers.get(rankings[pos][0][0]) == preceding_key
                )
            )
        ):
            same = _same_task(
                model,
                port,
                usage,
                methods[preceding_key],
                request[spans[start].start : span.start],
                request[span.start : span.end],
            )
            continuation = same
            if continuation:
                label = evidence[-1]["decision"]
                key = preceding_key
        if not continuation:
            start = pos
        passed = key is not None
        if rankings is not None:
            ranked = rankings[pos]
            reason, margin = decision_gate(label, ranked, supported=passed)
            if passed and reason == "accepted" and ranked[0][0] not in identifiers:
                reason = "leading_counterexample"
            trace = {
                "span": [span.start, span.end],
                "candidates": [
                    {
                        "operation": name,
                        "executable": name in identifiers,
                        "score": round(score, 4),
                    }
                    for name, score in ranked
                ],
                "decision": label,
                "proposed": groups[group_index]["op"],
                "continuation": continuation,
                "phrase_reason": reason,
                "retrieval_margin": round(margin - JUDGE_WEIGHT, 4)
                if margin is not None
                else None,
                "judge_weight": JUDGE_WEIGHT,
                "margin": round(margin, 4) if margin is not None else None,
            }
            if independent_scopes:
                trace["matched_definition"] = menu[answer[ids[pos]]]
            if continuation and key is not None:
                if selections[-1][0] != key:
                    reason = "unverified_preceding_task"
                elif (
                    request[span.start : span.end].strip()
                    == request[spans[pos - 1].start : spans[pos - 1].end].strip()
                ):
                    reason = "accepted_in_context"
                elif (
                    reason != "accepted"
                    and ranked
                    and (
                        ranked[0][0] in identifiers
                        or REMAINDER.search(request[span.start : span.end])
                    )
                ):
                    # Score the entire proposed task only after the model explicitly
                    # linked this phrase. The joint vector alone cannot authorize it.
                    joined = request[spans[start].start : span.end].strip()
                    joint, extra, joint_digest = retrieve(
                        port, embedding_model, [joined], documents, identifiers.keys()
                    )
                    for field, tokens in extra.items():
                        usage[field] += tokens
                        usage["input"] += tokens
                    if joint_digest != digest:
                        raise SemanticResponseError(
                            "embedding model changed during decision", usage
                        )
                    joint_reason, joint_margin = decision_gate(
                        label, joint[0], supported=True
                    )
                    trace["joint_reason"] = joint_reason
                    trace["joint_margin"] = (
                        round(joint_margin, 4) if joint_margin is not None else None
                    )
                    if joint_reason == "accepted":
                        reason = "accepted_in_context"
                if reason in {"accepted", "accepted_in_context"}:
                    if same is None:
                        same = _same_task(
                            model,
                            port,
                            usage,
                            methods[key],
                            request[spans[start].start : span.start],
                            request[span.start : span.end],
                        )
                    trace["same_task"] = same
                    if not same:
                        reason = "separate_obligation"
                        continuation = False
                        start = pos
            if (
                key is not None
                and not continuation
                and reason not in {"accepted", "weak_evidence", "outside_top_k"}
                and (
                    reason != "separate_obligation"
                    or (trace["phrase_reason"] == "accepted")
                )
            ):
                verified = _exact_method(model, port, usage, methods[key], fragment)
                trace["contract_confirmed"] = verified
                if verified:
                    reason = "confirmed_by_contract"
            passed = reason in {
                "accepted",
                "accepted_in_context",
                "confirmed_by_contract",
            }
            evidence.append(
                {
                    **trace,
                    "accepted": passed,
                    "selected": label if passed else None,
                    "reason": reason,
                }
            )
        selections.append((key if passed else None, continuation))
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
