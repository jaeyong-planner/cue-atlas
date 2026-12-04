# SPDX-License-Identifier: MIT
"""Learn reusable steps and ordered workflows from reported work in an empty atlas."""

import re

from pydantic import TypeAdapter

from .atlas import AtlasError, VersionGate
from .discovery import digest, step_tokens, trace_tokens
from .model import Cue, Key, ObservationTrace, Route, Step, Task, safe, units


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


class Learning:
    def __init__(self, atlas):
        self.atlas = atlas
        self.gate = VersionGate(atlas)

    @staticmethod
    def suggestion(current, trace, position):
        """Find the longest repeated suffix ending here in another work trace."""
        if position < 2:
            return None
        tokens = trace_tokens(trace)[:position]
        longest, support = 1, 0
        for key, event in current.latest.items():
            if key == trace.key:
                continue
            other = event.get("card", {}).get("observations", [])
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
        return {
            "first": position - longest + 1,
            "last": position,
            "matching_other_works": support,
            "workflow_cue": "WF-" + digest(tokens[-longest:]),
        }

    @staticmethod
    def continuations(current, trace, offset=0, limit=5):
        """Match the latest observations against prefixes of published workflows."""
        if offset < 0 or not 1 <= limit <= 50:
            raise AtlasError("use offset >= 0 and limit between 1 and 50")
        length = len(trace.steps) if trace else 0
        page = {"as_of_position": length, "total": 0, "offset": offset, "options": []}
        if not trace:
            return page
        observed = trace_tokens(trace)
        starts = {}
        for index, step in enumerate(trace.steps):
            starts.setdefault(step.cues[0][2:-2], []).append(index)
        options = []
        for key, event in current.latest.items():
            if not re.fullmatch(r"PT-[A-F0-9]{32}", key):
                continue
            route_card = event.get("card", {})
            references = route_card.get("references", [])
            if not references or references[0] not in starts:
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
            route = current[key]
            if (
                not isinstance(route, Route)
                or route.trace
                or any(
                    len(s.cues) != 1
                    or s.choices
                    or s.on_fail is not None
                    or s.max_retries != 2
                    for s in route.steps
                )
            ):
                continue
            versions = [current.version(s.cues[0][2:-2]) for s in route.steps]
            pattern = step_tokens(route.steps, versions)
            if digest(pattern) != token:
                continue
            for start in starts[references[0]]:
                matched = length - start
                if matched > len(pattern) or observed[start:] != pattern[:matched]:
                    continue
                # A fully matched workflow has no next step, even when its first Cue repeats.
                if matched < len(pattern):
                    step = route.steps[matched]
                    options.append(
                        {
                            "workflow_cue": workflow,
                            "title": cue["summary"],
                            "first": start + 1,
                            "matched_steps": matched,
                            "remaining_steps": len(pattern) - matched,
                            "next_step": {
                                "cue": step.cues[0][2:-2],
                                "title": step.title,
                                "criterion": step.criterion,
                            },
                        }
                    )
                break
        options.sort(
            key=lambda option: (-option["matched_steps"], option["workflow_cue"])
        )
        page.update(total=len(options), options=options[offset : offset + limit])
        return page

    def show(self, work, offset=0, limit=5):
        current = self.atlas.documents()
        trace = get_trace(current, work)
        return {
            "work": work,
            "continuations": self.continuations(current, trace, offset, limit),
            "suggestion": self.suggestion(current, trace, len(trace.steps))
            if trace
            else None,
            "version": trace.version if trace else 0,
            "next_position": len(trace.steps) + 1 if trace else 1,
            "steps": [step.model_dump() for step in trace.steps] if trace else [],
        }

    def observe(
        self, work, position, title, criterion, evidence, instruction=None, cue=None
    ):
        """Append an observed action; an identical position may be retried."""
        summary = compact(title)
        if not 1 <= position <= 128 or (instruction is None) == (cue is None):
            raise AtlasError(
                "provide position 1..128 and exactly one instruction or Cue key"
            )
        if instruction is not None:
            if criterion is None:
                raise AtlasError("a new instruction requires a completion criterion")
            safe(instruction)
            key = "ACT-" + digest([instruction, criterion])
        else:
            key = TypeAdapter(Key).validate_python(cue)

        def prepare(current):
            trace = get_trace(current, work)
            steps = list(trace.steps) if trace else []
            pins = list(trace.trace.versions) if trace else []
            doc = current.get(key)
            saved = steps[position - 1].criterion if position <= len(steps) else None
            default = saved or (doc.learned_criterion if isinstance(doc, Cue) else None)
            resolved = criterion if criterion is not None else default
            if resolved is None or units(resolved) > 500:
                raise AtlasError(
                    "provide a completion criterion within 500 UTF-8 bytes"
                )
            step = Step(title=title, criterion=resolved, cues=["[[" + key + "]]"])

            answer = {
                "work": work,
                "position": position,
                "cue": key,
                "trace": trace_key(work),
            }
            if position <= len(steps):
                if steps[position - 1] != step:
                    raise AtlasError("position already contains another observation")
                return [], {**answer, "status": "already_recorded"}
            if position != len(steps) + 1:
                raise AtlasError("use the next consecutive position")
            changes = []
            if doc is None and instruction is not None:
                doc = Cue(
                    key=key,
                    version=1,
                    labels=[title],
                    summary=summary,
                    body=instruction,
                    learned_criterion=criterion,
                )
                changes.append((doc, 0))
            elif not isinstance(doc, Cue) or (
                instruction is not None
                and digest([doc.body, doc.learned_criterion])
                != digest([instruction, criterion])
            ):
                raise AtlasError("unknown, changed or conflicting step Cue")
            status = "created" if changes else "reused"
            version = trace.version if trace else 0
            updated = Route(
                key=answer["trace"],
                summary="Observed work",
                version=version + 1,
                steps=[*steps, step],
                trace=ObservationTrace(work=work, versions=[*pins, doc.version]),
            )
            changes.append((updated, version))
            return changes, {**answer, "status": status}

        result = self.gate.transaction(prepare, evidence)
        current = self.atlas.documents()
        trace = get_trace(current, work)
        result["suggestion"] = self.suggestion(current, trace, position)
        result["continuations"] = self.continuations(current, trace)
        return result

    def publish(self, work, expected, title, evidence, labels=(), first=1, last=None):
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
                if current[key].version != version:
                    raise AtlasError(
                        "observed Cue changed; recheck it in a new work trace"
                    )
            token = digest(trace_tokens(trace)[first - 1 : end])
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
                    or existing.body != ordered
                    or not isinstance(previous, Task)
                    or previous.routes != [route]
                    or cue not in previous.origins
                    or not isinstance(pattern, Route)
                    or [s.model_dump(exclude={"title"}) for s in pattern.steps]
                    != [s.model_dump(exclude={"title"}) for s in steps]
                ):
                    raise AtlasError(
                        "workflow key conflict; review the existing pattern"
                    )
                changes = []
                for doc in (existing, previous):
                    merged = list(dict.fromkeys([*doc.labels, *aliases]))
                    if merged != doc.labels:
                        updated = type(doc)(
                            **{
                                **doc.model_dump(),
                                "labels": merged,
                                "version": doc.version + 1,
                            }
                        )
                        changes.append((updated, doc.version))
                status = "reused"
            return changes, {
                "workflow_cue": cue,
                "route": route,
                "task": task,
                "status": status,
                "steps": len(steps),
            }

        return self.gate.transaction(prepare, evidence)
