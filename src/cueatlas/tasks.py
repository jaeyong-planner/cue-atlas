# SPDX-License-Identifier: MIT
"""Compose registered tasks and routes into a dependency-ordered plan."""

from .model import Route, Task, reference


class PlanError(ValueError):
    """A task graph cannot produce an executable checklist."""


def assemble(documents, key):
    rows = []
    versions = {}
    visited = set()
    active = set()

    def append_route(name, owner):
        route = documents.get(name)
        if not isinstance(route, Route):
            raise PlanError("unknown Route in task")
        versions[name] = route.version
        offset = len(rows)
        if offset + len(route.steps) > 4096:
            raise PlanError("assembled plan exceeds 4096 steps")
        for n, step in enumerate(route.steps, 1):
            for ref in step.cues:
                cue_key = reference(ref)
                versions[cue_key] = (
                    documents.version(cue_key)
                    if hasattr(documents, "version")
                    else documents[cue_key].version
                )
            rows.append(
                {
                    "step": offset + n,
                    "task": owner,
                    "route": name,
                    "route_step": n,
                    "title": step.title,
                    "criterion": step.criterion or step.title,
                    "cues": step.cues,
                    "on_fail": offset + (step.on_fail or n),
                    "max_retries": step.max_retries,
                    "choices": [
                        {
                            **c.model_dump(),
                            "next_step": offset + c.next_step
                            if c.next_step
                            else offset + n + 1,
                        }
                        for c in step.choices
                    ],
                }
            )

    def visit(name):
        if name in active:
            raise PlanError("cyclic task dependencies")
        if name in visited:
            return
        task = documents.get(name)
        if not isinstance(task, Task):
            raise PlanError("unknown prerequisite Task")
        if len(active) >= 100:
            raise PlanError("task dependency depth exceeds 100")
        active.add(name)
        for parent in task.needs:
            visit(parent)
        active.remove(name)
        visited.add(name)
        versions[name] = task.version
        for route in task.routes:
            append_route(route, name)

    doc = documents.get(key)
    if isinstance(doc, Task):
        visit(key)
    elif isinstance(doc, Route):
        append_route(key, None)
    else:
        raise PlanError("select an exact Route or Task key from the discovery results")
    return {"key": key, "versions": versions, "steps": rows}
