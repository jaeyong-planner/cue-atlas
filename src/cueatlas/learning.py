# SPDX-License-Identifier: MIT
"""Learn reusable steps and ordered workflows from reported work in an empty atlas."""

import re
from difflib import SequenceMatcher

from pydantic import TypeAdapter

from .atlas import AtlasError, VersionGate
from .discovery import (
    digest,
    fold,
    indexed_method_fingerprint,
    initials,
    method_fingerprint,
    method_terms,
    recipe_digest,
    trace_tokens,
    workflow_index,
)
from .model import (
    BehaviorReceipt,
    Cue,
    DecisionEffect,
    Key,
    ObservationTrace,
    Outcome,
    Route,
    Step,
    Task,
    safe,
    units,
)
from .task_plan import TaskPlan, group_parts, parts


def compact(title):
    safe(title)
    if title.splitlines() != [title] or units(title) > 160:
        raise AtlasError("use a single-line title within 160 UTF-8 bytes")
    return title.encode()[:40].decode("utf-8", errors="ignore").rstrip()


def trace_key(work):
    safe(work)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}", work):
        raise AtlasError("use an opaque work ID of at most 96 characters")
    return "WORK-" + digest(work)


def get_trace(current, work):
    trace = current.get(trace_key(work))
    if trace is not None and not (
        isinstance(trace, Route) and trace.trace and trace.trace.work == work
    ):
        raise AtlasError("work key already in use")
    return trace


def matching_prefix(trace, observed, starts, index, changed):
    """Return the longest unfinished prefix. Revised Cues match by key for diagnostics."""
    keys, tokens = index["keys"], index["tokens"]
    for start in starts:
        matched = len(observed) - start
        if matched > len(tokens):
            continue
        for i in range(matched):
            j = start + i
            if observed[j] == tokens[i]:
                continue
            if keys[i] in changed and trace.steps[j].cues[0] == "[[" + keys[i] + "]]":
                continue
            break
        else:
            return start if matched < len(tokens) else None
    return None


def comparable_names(names, labels):
    """Match aliases or substantial word overlap; the host resolves equivalence."""
    proposed = [fold(name) for name in names]
    for raw in labels:
        label = fold(raw)
        for name in proposed:
            if label == name:
                return True
            a, b = set(label.split()), set(name.split())
            if len(a & b) >= 2 and len(a & b) / len(a | b) >= 0.6:
                return True
    return False


def related_sequence(keys, other):
    return (
        min(len(keys), len(other)) >= 3
        and SequenceMatcher(None, keys, other, autojunk=False).ratio() >= 0.8
    )


def select_method(
    current,
    title,
    instruction,
    criterion,
    *,
    distinct,
    review_unmatched,
    offset,
) -> str | dict:
    """Return a step key to use or a read-only review of candidates."""
    fingerprint = method_fingerprint(instruction, criterion)
    proposed = "ACT-" + fingerprint
    owners = current.revision_owners.get(fingerprint, ())
    if proposed in current.latest and not owners:
        return proposed

    terms = set(method_terms(instruction))
    exact, related, others = [], [], []
    for key, event in current.latest.items():
        row = event.get("card", {})
        if not key.startswith("ACT-") or not row.get("criterion"):
            continue
        known = row.get("method_terms")
        if known is None:
            known = current.atlas.legacy_method_terms(
                key, event["version"], event["sha256"]
            )
        shared = len(terms.intersection(known))
        similar_method = shared >= 3 and shared / len(terms.union(known)) >= 0.55
        info = {
            "cue": key,
            "title": row["summary"],
            "version": event["version"],
            "criterion": row["criterion"],
        }
        if indexed_method_fingerprint(key, row) == fingerprint:
            exact.append(info)
        elif (
            key in owners
            or similar_method
            or comparable_names(
                [title],
                [row["summary"], *row["labels"], *current.observed_labels.get(key, {})],
            )
            or (
                len(criterion.split()) >= 3
                and fold(row["criterion"]) == fold(criterion)
            )
        ):
            related.append(info)
        else:
            others.append(info)

    if len(exact) == 1:
        return exact[0]["cue"]
    if exact:
        candidates = sorted(exact, key=lambda item: item["cue"])
    else:
        if distinct and not owners:
            return proposed
        candidates = sorted(
            related, key=lambda item: (item["cue"] not in owners, item["cue"])
        )
        if review_unmatched or not candidates:
            candidates.extend(sorted(others, key=lambda item: item["cue"]))
        if not candidates:
            return proposed
    return {
        "status": "review_existing",
        "level": "step",
        **({"reason": "previous_method_revision"} if owners and not exact else {}),
        "candidates": candidates[offset : offset + 10],
        "offset": offset,
        "review_revision": current.revision,
        "total": len(candidates),
        "action": "reuse_or_reinforce",
    }


def published_workflows(current, starts=None):
    keys = (
        current.publication_pins
        if starts is None
        else sorted(
            {
                key
                for cue in starts
                for key in current.routes_by_first_cue.get(cue, ())
                if key in current.publication_pins
            }
        )
    )
    for key in keys:
        pins = current.publication_pins[key]
        row = current.latest[key]["card"]
        refs = row.get("references", [])
        if not refs or (starts is not None and refs[0] not in starts):
            continue
        token = key[3:]
        workflow = "WF-" + token
        task = current.latest.get("TASK-" + token, {}).get("card", {})
        cue = current.latest.get(workflow, {}).get("card", {})
        if (
            cue.get("kind") != "cue"
            or task.get("routes") != [key]
            or workflow not in task.get("origins", [])
            or task.get("needs")
        ):
            continue
        index = row.get("workflow")
        if index is None:
            event = current.latest[key]
            index = current.atlas.legacy_workflow_index(
                key, event["version"], event["sha256"], tuple(pins.items())
            )
        if not index:
            continue
        yield key, workflow, refs, pins, index


class Learning:
    def __init__(self, atlas, *, require_behavior=False):
        self.atlas = atlas
        self.gate = VersionGate(atlas)
        self.require_behavior = require_behavior

    @staticmethod
    def suggestion(current, trace, position):
        """Find the longest repeated suffix ending here in another work trace."""
        if position < 2:
            return None
        tokens = trace_tokens(trace)[:position]
        longest, support = 1, 0
        for key in current.works_by_token.get(tokens[-1], ()):
            if key == trace.key:
                continue
            other = current.latest[key]["card"]["observations"]
            best = 0
            for end, token in enumerate(other):
                if token != tokens[-1]:
                    continue
                size = 1
                while (
                    size < min(len(tokens), end + 1)
                    and other[end - size] == tokens[-1 - size]
                ):
                    size += 1
                best = max(best, size)
            if best >= 2 and best >= longest:
                support = support + 1 if best == longest else 1
                longest = best
        if not support:
            return None
        segment = tokens[-longest:]
        steps = trace.steps[position - longest : position]
        recipe = recipe_digest(steps)
        result = {
            "first": position - longest + 1,
            "last": position,
            "matching_other_works": support,
        }
        keys = [s.cues[0][2:-2] for s in steps]
        related = []
        for route, canonical, _, _, index in published_workflows(current):
            if index["tokens"] == segment:
                return {**result, "workflow_cue": canonical, "action": "reuse_workflow"}
            if index["recipe"] == recipe or related_sequence(keys, index["keys"]):
                related.append(
                    {"workflow_cue": canonical, "route_version": current.version(route)}
                )
        if related:
            return {
                **result,
                "action": "review_existing",
                "level": "workflow",
                "candidates": related[:10],
                "total": len(related),
            }
        return {
            **result,
            "workflow_cue": "WF-" + digest(segment),
            "action": "review_pattern",
        }

    @staticmethod
    def continuations(
        current, trace, offset=0, limit=5, required_outcome=None, workflow_query=None
    ):
        """Page eligible next steps and matching workflows that need rechecking."""
        if offset < 0 or not 1 <= limit <= 50:
            raise AtlasError("use offset >= 0 and limit between 1 and 50")
        if required_outcome is None and trace is not None:
            required_outcome = trace.trace.required_outcome
        length = len(trace.steps) if trace else 0
        page = {
            "as_of_position": length,
            "total": 0,
            "offset": offset,
            "options": [],
            "review_total": 0,
            "review_required": [],
        }
        if required_outcome is not None:
            TypeAdapter(Outcome).validate_python(required_outcome)
            page.update(
                required_outcome=required_outcome,
                status="no_match",
                revision=current.revision,
            )
        if not trace:
            return page
        observed = trace_tokens(trace)
        starts = {}
        for i, step in enumerate(trace.steps):
            starts.setdefault(step.cues[0][2:-2], []).append(i)
        eligible, outdated = [], []
        live_recipes = set()
        for key, workflow, refs, pins, index in published_workflows(current, starts):
            if (
                workflow_query is not None
                and workflow not in current.workflows_by_alias.get(workflow_query, ())
            ):
                card = current.latest[workflow]["card"]
                names = [workflow, *card["labels"]]
                if not any(
                    workflow_query == fold(name)
                    or (len(workflow_query) >= 2 and workflow_query in initials(name))
                    for name in names
                ):
                    continue
            changed = {
                ref for ref in refs if ref in pins and current.version(ref) != pins[ref]
            }
            start = matching_prefix(trace, observed, starts[refs[0]], index, changed)
            if start is None:
                continue
            matched = length - start
            if required_outcome is not None and (
                not index.get("outcomes")
                or index["outcomes"][matched] != required_outcome
            ):
                continue
            record = (-matched, workflow, key, index)
            if changed:
                outdated.append(record)
            else:
                eligible.append(record)
                live_recipes.add(index["recipe"])
        outdated = [
            record for record in outdated if record[3]["recipe"] not in live_recipes
        ]
        for records, names, count, stale in (
            (eligible, "options", "total", False),
            (outdated, "review_required", "review_total", True),
        ):
            records.sort(key=lambda record: record[:2])
            page[count] = len(records)
            for negative, workflow, key, index in records[offset : offset + limit]:
                # Verify the selected revision against the ledger before rendering it.
                route = current[key]
                pins = current.publication_pins[key]
                if workflow_index(route, pins) != index:
                    raise AtlasError("published workflow metadata mismatch")
                matched = -negative
                item = {
                    "workflow_cue": workflow,
                    "title": current.latest[workflow]["card"]["summary"],
                    "first": length - matched + 1,
                    "matched_steps": matched,
                    "remaining_steps": len(route.steps) - matched,
                }
                if stale:
                    item.update(
                        reason="cue_revision_changed",
                        action="recheck_and_reinforce",
                        route=key,
                        route_version=route.version,
                        task="TASK-" + key[3:],
                        guidance="Inspect the revised Cues, record the verified sequence in a fresh work trace, then publish it against this workflow Cue and Route version.",
                        changed_steps=[
                            {
                                "position": i,
                                "title": step.title,
                                "cue": ref,
                                "published_version": pins[ref],
                                "current_version": current.version(ref),
                            }
                            for i, (step, ref) in enumerate(
                                zip(route.steps, index["keys"], strict=True), 1
                            )
                            if pins[ref] != current.version(ref)
                        ],
                    )
                else:
                    step = route.steps[matched]
                    item["next_step"] = {
                        **({"outcome": step.outcome} if step.outcome else {}),
                        "cue": step.cues[0][2:-2],
                        "title": step.title,
                        "criterion": step.criterion,
                    }
                page[names].append(item)
        if required_outcome is not None and eligible:
            page["status"] = "matched"
        elif required_outcome is None and workflow_query is None:
            # Even one known result may contradict a new task's intent.
            outcomes = sorted(
                {
                    index["outcomes"][-negative]
                    for negative, _, _, index in eligible
                    if index.get("outcomes")
                    and index["outcomes"][-negative] is not None
                }
            )
            if outcomes:
                page.update(
                    status="choose_outcome",
                    revision=current.revision,
                    outcome_choices=outcomes[offset : offset + limit],
                    outcome_total=len(outcomes),
                    exploratory_options=page["options"],
                    exploratory_total=page["total"],
                    options=[],
                    total=0,
                )
        return page

    def handoff(self, work, required_outcome=None, workflow_query=None):
        """Return the minimum executable reference from one verified snapshot."""
        current = self.atlas.documents()
        trace = get_trace(current, work)
        page = self.continuations(
            current,
            trace,
            limit=5,
            required_outcome=required_outcome,
            workflow_query=fold(safe(workflow_query))
            if workflow_query is not None
            else None,
        )
        if page["review_total"]:
            return {"status": "review_required"}
        if page.get("status") == "choose_outcome":
            methods = []
            options = list(page["exploratory_options"])
            shown = {item["next_step"].get("outcome") for item in options}
            # The sorted outcome menu and the ranked workflow page can differ.
            for outcome in page["outcome_choices"]:
                if outcome not in shown:
                    match = self.continuations(
                        current, trace, limit=1, required_outcome=outcome
                    )
                    options.extend(match["options"])
            for option in options:
                step = option["next_step"]
                if step.get("outcome") in page["outcome_choices"]:
                    methods.append(
                        {
                            "outcome": step["outcome"],
                            "instruction": current[step["cue"]].body,
                            "criterion": step["criterion"],
                        }
                    )
            return {
                "status": "choose_outcome",
                "choices": page["outcome_choices"],
                "methods": methods,
                "total": page["outcome_total"],
            }
        if not page["total"]:
            return {"status": "no_match"}
        if page["total"] > 1:
            return {
                "status": "choose_workflow",
                "total": page["total"],
                "choices": [item["workflow_cue"] for item in page["options"]],
            }
        item = page["options"][0]
        step = item["next_step"]
        return {
            "status": "ready",
            "workflow": item["workflow_cue"],
            **step,
            "instruction": current[step["cue"]].body,
        }

    def request_handoff(self, work, request, decide, *, ranked=False):
        """Select from verified continuations; inference cannot write or add aliases."""
        safe(request)
        current = self.atlas.documents()
        trace = get_trace(current, work)
        if trace is None:
            return self._request_start(current, request, decide, ranked)
        page = self.continuations(current, trace, limit=50)
        if page["review_total"]:
            return {"status": "review_required"}
        if "exploratory_options" in page:
            options, total = page["exploratory_options"], page["exploratory_total"]
        else:
            options, total = page["options"], page["total"]
        if not total:
            return self._unmatched_request(request)
        if total > len(options) and not ranked:
            return {
                "status": "choose_workflow",
                "reason": "candidate_limit",
                "total": total,
            }
        if total > len(options):
            field = (
                "exploratory_options" if "exploratory_options" in page else "options"
            )
            for offset in range(len(options), total, 50):
                options.extend(
                    self.continuations(current, trace, offset=offset, limit=50)[field]
                )
        methods = {}
        cards = {}
        for i, option in enumerate(options, 1):
            step = option["next_step"]
            doc = current[step["cue"]]
            cards[str(i)] = {
                **step,
                "workflow": option["workflow_cue"],
                "instruction": doc.body,
            }
            methods[str(i)] = {
                **cards[str(i)],
                "effect": doc.decision_effect
                if step["criterion"] == doc.learned_criterion
                else None,
            }
        return self._decide_handoff(current, request, methods, cards, decide)

    def _request_start(self, current, request, decide, ranked):
        """A new project has no observed step; compare complete published routines."""
        catalog = list(published_workflows(current))
        if not catalog:
            return self._unmatched_request(request)
        if len(catalog) > 50 and not ranked:
            return {
                "status": "choose_workflow",
                "reason": "candidate_limit",
                "total": len(catalog),
            }
        methods, starts = {}, {}
        for i, (route_key, workflow, refs, pins, index) in enumerate(catalog, 1):
            if any(current.version(ref) != pins[ref] for ref in refs):
                return {"status": "review_required"}
            route = current[route_key]
            if workflow_index(route, pins) != index:
                raise AtlasError("published workflow metadata mismatch")
            first = route.steps[0]
            key = str(i)
            evidence = [
                (current[ref].body, step.criterion)
                for step, ref in zip(route.steps, index["keys"], strict=True)
            ]
            methods[key] = {
                "instruction": " → ".join(action for action, _ in evidence),
                "criterion": " → ".join(test for _, test in evidence),
                "outcome": route.steps[-1].outcome,
                "steps": evidence,
            }
            terminal = current[index["keys"][-1]]
            if terminal.learned_criterion == route.steps[-1].criterion:
                methods[key]["effect"] = terminal.decision_effect
            starts[key] = {
                "workflow": workflow,
                "cue": refs[0],
                "title": first.title,
                "instruction": current[refs[0]].body,
                "criterion": first.criterion,
            }
            if first.outcome:
                starts[key]["outcome"] = first.outcome
        return self._decide_handoff(current, request, methods, starts, decide)

    def _decide_handoff(self, current, request, methods, cards, decide):
        key, usage = decide(request, methods)
        if self.atlas.documents().revision != current.revision:
            return {
                "status": "review_required",
                "reason": "revision_changed",
                "usage": usage,
            }
        if isinstance(key, TaskPlan):
            tasks = []
            for candidate, spans in key.groups:
                card = self._candidate_card(candidate, methods, cards)
                tasks.append(
                    {**card, "source_spans": [[p.start, p.end] for p in spans]}
                )
            if len(tasks) == 1:
                card = {k: v for k, v in tasks[0].items() if k != "source_spans"}
            elif all(task["status"] == "ready" for task in tasks):
                card = {"status": "split_required", "reason": "multiple_tasks"}
            else:
                card = {"status": "no_match", "reason": "incomplete_task_plan"}
            if key.retrieval is not None:
                card["retrieval"] = key.retrieval
            return {**card, "tasks": tasks, "usage": usage}
        return {**self._candidate_card(key, methods, cards), "usage": usage}

    @staticmethod
    def _candidate_card(key, methods, cards):
        if key not in methods:
            return {"status": "no_match"}
        chosen = methods[key]
        duplicate = sum(
            (m["instruction"], m["criterion"])
            == (chosen["instruction"], chosen["criterion"])
            for m in methods.values()
        )
        if duplicate > 1:
            return {"status": "choose_workflow", "reason": "indistinguishable_methods"}
        return {"status": "ready", **cards[key]}

    @staticmethod
    def _unmatched_request(request):
        spans = parts(request)
        result = {"status": "no_match"}
        if len(spans) > 1:
            plan = group_parts(request, spans, [(None, False)] * len(spans))
            result["tasks"] = [
                {
                    "status": "no_match",
                    "source_spans": [[s.start, s.end] for s in group],
                }
                for _, group in plan.groups
            ]
        return result

    def show(
        self, work, offset=0, limit=5, required_outcome=None, expected_revision=None
    ):
        current = self.atlas.documents()
        if expected_revision is not None and expected_revision != current.revision:
            raise AtlasError("stale context revision; read the first page again")
        trace = get_trace(current, work)
        return {
            "work": work,
            "continuations": self.continuations(
                current, trace, offset, limit, required_outcome
            ),
            "suggestion": self.suggestion(current, trace, len(trace.steps))
            if trace
            else None,
            "version": trace.version if trace else 0,
            "next_position": len(trace.steps) + 1 if trace else 1,
            "steps": [
                step.model_dump(exclude={"outcome"} if step.outcome is None else set())
                for step in trace.steps
            ]
            if trace
            else [],
        }

    def observe(
        self,
        work,
        position,
        title,
        criterion,
        evidence,
        instruction=None,
        cue=None,
        distinct=False,
        *,
        outcome=None,
        required_outcome=None,
        review_unmatched=False,
        candidate_offset=0,
        review_revision=None,
        finish_routine=False,
        compact_response=False,
        routine_label=None,
        behavior=None,
    ):
        """Append an observed action; an identical position may be retried."""
        summary = compact(title)
        if self.require_behavior and behavior is None:
            return {
                "status": "review_existing",
                "reason": "behavior_required",
                "work": work,
                "position": position,
            }
        behavior_digest = None
        if behavior is not None:
            receipt = BehaviorReceipt.model_validate(behavior)
            behavior_digest = receipt.fingerprint()
        if routine_label is not None:
            compact(routine_label)
            if not finish_routine:
                raise AtlasError("a routine label requires a verified routine boundary")
        for tag in (outcome, required_outcome):
            if tag is not None:
                TypeAdapter(Outcome).validate_python(tag)
        if candidate_offset < 0 or (candidate_offset and review_revision is None):
            raise AtlasError(
                "a later candidate page requires the review revision and a nonnegative offset"
            )
        if not 1 <= position <= 128 or (instruction is None) == (cue is None):
            raise AtlasError(
                "provide position 1..128 and exactly one instruction or Cue key"
            )
        if instruction is not None:
            if criterion is None:
                raise AtlasError("a new instruction requires a completion criterion")
            safe(instruction)
            safe(criterion)
            if units(criterion) > 500:
                raise AtlasError("completion criterion exceeds 500 UTF-8 bytes")
            fingerprint = method_fingerprint(instruction, criterion)
        else:
            cue = TypeAdapter(Key).validate_python(cue)

        def prepare(current):
            if (
                cue
                and re.fullmatch(r"WF-[A-F0-9]{32}", cue)
                and cue in current.latest
                and "TASK-" + cue[3:] in current.latest
            ):
                raise AtlasError(
                    "select a step Cue here; revise workflows through publication"
                )
            trace = get_trace(current, work)
            steps = list(trace.steps) if trace else []
            pins = list(trace.trace.versions) if trace else []
            if position > len(steps) + 1:
                raise AtlasError("use the next consecutive position")
            if (
                review_revision is not None
                and position > len(steps)
                and current.revision != review_revision
            ):
                raise AtlasError("stale review revision; read the candidates again")
            key = cue
            if instruction is not None and position <= len(steps):
                key = steps[position - 1].cues[0][2:-2]
                pinned = current.at_version(key, pins[position - 1])
                if (
                    method_fingerprint(pinned.body, pinned.learned_criterion)
                    != fingerprint
                ):
                    raise AtlasError("position already contains another observation")
            elif instruction is not None:
                decision = select_method(
                    current,
                    title,
                    instruction,
                    criterion,
                    distinct=distinct,
                    review_unmatched=review_unmatched,
                    offset=candidate_offset,
                )
                if isinstance(decision, dict):
                    return [], {**decision, "position": position, "work": work}
                key = decision
            doc = current.get(key)
            pinned_doc = (
                current.at_version(key, pins[position - 1])
                if position <= len(steps) and key == steps[position - 1].cues[0][2:-2]
                else doc
            )
            candidates = current.methods_by_behavior.get(behavior_digest, ())
            if doc is None and candidates:
                return [], {
                    "status": "review_existing",
                    "reason": "behavior_already_registered",
                    "work": work,
                    "position": position,
                    "candidates": sorted(candidates),
                }
            pinned_outcome = (
                pinned_doc.verified_outcome if isinstance(pinned_doc, Cue) else None
            )
            observed_outcome = outcome if outcome is not None else pinned_outcome
            if isinstance(pinned_doc, Cue) and (
                pinned_doc.behavior_digest != behavior_digest
                or (pinned_outcome is not None and observed_outcome != pinned_outcome)
                or (position > len(steps) and len(candidates) > 1)
                or (
                    pinned_doc.behavior_digest
                    and criterion is not None
                    and criterion != pinned_doc.learned_criterion
                )
            ):
                return [], {
                    "status": "review_existing",
                    "reason": "behavior_unverified",
                    "work": work,
                    "position": position,
                    "cue": key,
                    "candidates": sorted(candidates),
                }
            saved = steps[position - 1].criterion if position <= len(steps) else None
            default = saved or (doc.learned_criterion if isinstance(doc, Cue) else None)
            resolved = criterion if criterion is not None else default
            if resolved is None or units(resolved) > 500:
                raise AtlasError(
                    "provide a completion criterion within 500 UTF-8 bytes"
                )
            step = Step(
                title=title,
                criterion=resolved,
                outcome=observed_outcome,
                cues=["[[" + key + "]]"],
            )

            answer = {
                "work": work,
                "position": position,
                "cue": key,
                "trace": trace_key(work),
            }
            if position <= len(steps):
                if steps[position - 1] != step:
                    raise AtlasError("position already contains another observation")
                if required_outcome is not None:
                    recorded = current.at_version(trace.key, position)
                    if recorded.trace.required_outcome != required_outcome:
                        raise AtlasError(
                            "position already contains another outcome requirement"
                        )
                return [], {**answer, "status": "already_recorded"}
            changes = []
            if doc is None and instruction is not None:
                doc = Cue(
                    key=key,
                    version=1,
                    labels=[title],
                    summary=summary,
                    body=instruction,
                    learned_criterion=criterion,
                    behavior_digest=behavior_digest,
                    verified_outcome=observed_outcome if behavior_digest else None,
                )
                changes.append((doc, 0))
            elif not isinstance(doc, Cue) or (
                instruction is not None
                and method_fingerprint(doc.body, doc.learned_criterion) != fingerprint
            ):
                raise AtlasError("unknown, changed or conflicting step Cue")
            status = "created" if changes else "reused"
            version = trace.version if trace else 0
            pending = trace.trace.required_outcome if trace is not None else None
            if observed_outcome == pending:
                pending = None
            updated = Route(
                key=answer["trace"],
                summary="Observed work",
                version=version + 1,
                steps=[*steps, step],
                trace=ObservationTrace(
                    work=work,
                    versions=[*pins, doc.version],
                    required_outcome=required_outcome or pending,
                ),
            )
            changes.append((updated, version))
            return changes, {**answer, "status": status}

        result = self.gate.transaction(prepare, evidence)
        if result["status"] == "review_existing":
            return result
        current = self.atlas.documents()
        trace = get_trace(current, work)
        result["suggestion"] = self.suggestion(current, trace, position)
        suggestion = result["suggestion"]
        if (
            finish_routine
            and suggestion
            and (
                suggestion["action"] == "review_pattern"
                or (routine_label and suggestion["action"] == "reuse_workflow")
            )
        ):
            # publish() rechecks the work version, Cue pins, and same-level
            # candidates inside the write lock. Replaying an observation is safe.
            first = suggestion["first"]
            name = trace.steps[position - 1].title
            result["pattern"] = self.publish(
                work,
                trace.version,
                name,
                evidence,
                verified_label=routine_label,
                first=first,
                last=position,
            )
        if compact_response:
            compact_result = {
                key: result[key]
                for key in ("status", "cue", "pattern")
                if key in result
            }
            if suggestion and suggestion["action"] != "review_pattern":
                compact_result["suggestion"] = suggestion
            compact_result["handoff"] = self.handoff(work)
            return compact_result
        if "pattern" in result:
            current = self.atlas.documents()
        result["continuations"] = self.continuations(current, trace)
        return result

    def reinforce(
        self,
        cue,
        expected,
        instruction,
        evidence,
        criterion=None,
        behavior=None,
        decision_effect=None,
    ):
        """Replace the canonical method in place without creating a work trace."""
        if self.require_behavior and behavior is None:
            raise AtlasError(
                "a verified behavior receipt is required to reinforce a method"
            )

        def prepare(current):
            old = current.get(cue)
            if (
                not isinstance(old, Cue)
                or not old.learned_criterion
                or not cue.startswith("ACT-")
                or old.anchor
            ):
                raise AtlasError(
                    "select a learned step Cue; revise workflows through publication"
                )
            resolved = old.learned_criterion if criterion is None else criterion
            if units(resolved) > 500:
                raise AtlasError("completion criterion exceeds 500 UTF-8 bytes")
            if old.version != expected:
                raise AtlasError("Cue version conflict; read the current method")
            signature = (
                BehaviorReceipt.model_validate(behavior).fingerprint()
                if behavior is not None
                else None
            )
            if old.behavior_digest and old.behavior_digest != signature:
                raise AtlasError(
                    "reinforcing this method requires its verified behavior"
                )
            if decision_effect is not None and signature is None:
                raise AtlasError(
                    "a decision effect requires a verified behavior receipt"
                )
            effect = (
                DecisionEffect.model_validate(decision_effect)
                if decision_effect is not None
                else None
            )
            if effect is None and (old.body, old.learned_criterion) == (
                instruction,
                resolved,
            ):
                effect = old.decision_effect
            if (
                old.body,
                old.learned_criterion,
                old.behavior_digest,
                old.decision_effect,
            ) == (
                instruction,
                resolved,
                signature,
                effect,
            ):
                return [], {"status": "unchanged", "cue": cue, "version": old.version}
            updated = Cue(
                **{
                    **old.model_dump(),
                    "body": instruction,
                    "learned_criterion": resolved,
                    "behavior_digest": signature,
                    "decision_effect": effect,
                    "version": expected + 1,
                }
            )
            return [(updated, expected)], {
                "status": "reinforced",
                "cue": cue,
                "version": updated.version,
            }

        return self.gate.transaction(prepare, evidence)

    def publish(
        self,
        work,
        expected,
        title,
        evidence,
        labels=(),
        first=1,
        last=None,
        target=None,
        expected_route=None,
        distinct=False,
        verified_label=None,
    ):
        """Name a reusable workflow from the exact observed sequence at a milestone."""
        summary = compact(title)
        aliases = list(dict.fromkeys([title, *labels]))

        def prepare(current):
            trace = get_trace(current, work)
            if not trace or trace.version != expected:
                raise AtlasError("work version conflict; read the current observations")
            end = expected if last is None else last
            if not 1 <= first <= end <= len(trace.steps):
                raise AtlasError("select an observed step range within this work")
            steps = trace.steps[first - 1 : end]
            versions = trace.trace.versions[first - 1 : end]
            for step, version in zip(steps, versions, strict=True):
                key = step.cues[0][2:-2]
                if (
                    self.require_behavior
                    and not current.at_version(key, version).behavior_digest
                ):
                    return [], {
                        "status": "review_existing",
                        "reason": "unverified_method",
                        "cue": key,
                    }
                if current[key].version != version:
                    raise AtlasError(
                        "observed Cue changed; recheck it in a new work trace"
                    )
            token = digest(trace_tokens(trace)[first - 1 : end])
            recipe = recipe_digest(steps)
            matches, related = [], []
            selected = None
            keys = [s.cues[0][2:-2] for s in steps]
            for route_key, canonical, _, _, index in published_workflows(current):
                cue_row = current.latest[canonical]["card"]
                entry = {
                    "workflow_cue": canonical,
                    "title": cue_row["summary"],
                    "route_version": current.version(route_key),
                }
                if canonical == target:
                    selected = entry
                if index["recipe"] == recipe:
                    matches.append(entry)
                elif comparable_names(
                    aliases, [cue_row["summary"], *cue_row["labels"]]
                ) or related_sequence(keys, index["keys"]):
                    related.append(entry)
            if target is not None:
                if selected is None or expected_route != selected["route_version"]:
                    raise AtlasError(
                        "select a published linear workflow and its current Route version"
                    )
            elif expected_route is not None:
                raise AtlasError(
                    "provide the target workflow Cue with its Route version"
                )
            elif len(matches) == 1:
                selected = matches[0]
            elif matches or (related and not distinct):
                return [], {
                    "status": "review_existing",
                    "level": "workflow",
                    "action": "reuse_or_reinforce",
                    "candidates": (matches or related)[:10],
                    "total": len(matches or related),
                }
            if selected:
                token = selected["workflow_cue"][3:]
            cue, route, task = (prefix + token for prefix in ("WF-", "PT-", "TASK-"))
            ordered = "\n".join(
                f"{i}. {step.cues[0]}" for i, step in enumerate(steps, 1)
            )
            existing = current.get(cue)
            if existing is None:
                changes = [
                    (
                        Cue(
                            key=cue,
                            summary=summary,
                            labels=aliases,
                            verified_workflow_label=verified_label,
                            body=ordered,
                            version=1,
                        ),
                        0,
                    ),
                    (
                        Route(
                            key=route,
                            summary=summary,
                            steps=steps,
                            labels=aliases,
                            version=1,
                        ),
                        0,
                    ),
                    (
                        Task(
                            key=task,
                            summary=summary,
                            origins=[cue],
                            routes=[route],
                            labels=aliases,
                            version=1,
                        ),
                        0,
                    ),
                ]
                status = "created"
            else:
                previous = current.get(task)
                pattern = current.get(route)
                if (
                    not isinstance(existing, Cue)
                    or not isinstance(previous, Task)
                    or previous.routes != [route]
                    or cue not in previous.origins
                    or not isinstance(pattern, Route)
                    or not selected
                ):
                    raise AtlasError(
                        "workflow key conflict; review the existing pattern"
                    )
                changes = []
                prior_pins = current.publication_pins[route]
                prior_index = workflow_index(pattern, prior_pins)
                if prior_index is None:
                    raise AtlasError("select a verified workflow")
                status = "reused"
                if prior_index["tokens"] != trace_tokens(trace)[first - 1 : end]:
                    updated_route = Route(
                        **{
                            **pattern.model_dump(),
                            "steps": steps,
                            "method_pins": versions,
                            "version": pattern.version + 1,
                        }
                    )
                    changes.append((updated_route, pattern.version))
                    status = "reinforced"
                for doc in (existing, previous):
                    # A recurring request adds one witnessed alias to the ledger.
                    # Keep the fixed display labels and stable route compact.
                    merged = (
                        doc.labels
                        if verified_label
                        else list(dict.fromkeys([*doc.labels, *aliases]))
                    )
                    new_alias = (
                        isinstance(doc, Cue)
                        and verified_label
                        and verified_label not in doc.labels
                        and verified_label not in current.observed_labels.get(cue, ())
                    )
                    body_change = isinstance(doc, Cue) and doc.body != ordered
                    if merged != doc.labels or body_change or new_alias:
                        updated = type(doc)(
                            **{
                                **doc.model_dump(),
                                "labels": merged,
                                **(
                                    {"verified_workflow_label": verified_label}
                                    if new_alias
                                    else {}
                                ),
                                **({"body": ordered} if body_change else {}),
                                "version": doc.version + 1,
                            }
                        )
                        changes.append((updated, doc.version))
            return changes, {
                "workflow_cue": cue,
                "route": route,
                "task": task,
                "status": status,
                "steps": len(steps),
            }

        return self.gate.transaction(prepare, evidence)
