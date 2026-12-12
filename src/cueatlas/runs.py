# SPDX-License-Identifier: MIT
"""Durable checkpoints for evidence-based, bounded Route loops."""

import json
import re
import uuid

from filelock import FileLock

from .atlas import AtlasError, atomic
from .model import Cue, SummaryBudgetError, Task, safe, units
from .sources import inspect_many
from .tasks import assemble


def _same_task(old, new):
    excluded = {"labels", "origins", "version"}
    return old.model_dump(exclude=excluded) == new.model_dump(exclude=excluded)


class Runs:
    def __init__(self, atlas, sources=None):
        self.atlas = atlas
        self.sources = sources

    def file(self, run_id):
        if not re.fullmatch("[0-9a-f]{32}", run_id):
            raise AtlasError("invalid run ID")
        return self.atlas.path(f"runs/{run_id}.json")

    def save(self, state):
        atomic(
            self.file(state["id"]),
            json.dumps(state, ensure_ascii=True, indent=2).encode(),
        )

    def load(self, run_id):
        return json.loads(self.file(run_id).read_bytes())

    def history(self, run_id, offset=0, limit=20):
        if offset < 0 or not 1 <= limit <= 100:
            raise AtlasError("invalid history page")
        rows = self.load(run_id)["history"]
        return {
            "total": len(rows),
            "offset": offset,
            "events": rows[offset : offset + limit],
        }

    def _states(self):
        for path in sorted(self.atlas.path("runs").glob("*.json")):
            if not re.fullmatch("[0-9a-f]{32}", path.stem):
                continue
            yield self.load(path.stem)

    @staticmethod
    def _summary(state):
        return {k: state[k] for k in ("id", "route", "step", "status", "seq")}

    def listing(self):
        return [self._summary(state) for state in self._states()]

    def workflow_target(self, query, documents=None):
        name = query.strip().upper().removeprefix("[[").removesuffix("]]")
        if query.strip().startswith("[[") != query.strip().endswith("]]"):
            return query
        if not re.fullmatch(r"WF-[A-F0-9]{32}", name):
            return query
        current = self.atlas.documents() if documents is None else documents
        target = current.get("TASK-" + name[3:])
        if (
            isinstance(current.get(name), Cue)
            and isinstance(target, Task)
            and name in target.origins
        ):
            return target.key
        return query

    def guide(self, query, budget=4096):
        """One read-only entry point for a host that only knows a task reference."""
        if not query.strip() or budget < 0:
            raise AtlasError("provide a task search query and a nonnegative budget")
        hits = self.atlas.discover(
            self.workflow_target(query), "task", prefer_exact=True
        )
        if len(hits) != 1:
            return {
                "action": "select_task" if hits else "no_match",
                "total": len(hits),
                "candidates": hits[:10],
                **({} if hits else {"next_tool": "observe_step"}),
            }
        key = hits[0]["key"]
        active, completed = [], {}
        for state in self._states():
            if state["route"] != key or state["status"] == "closed":
                continue
            if state["status"] == "complete":
                completed[state["id"]] = state["versions"]
            else:
                active.append(self._summary(state))
        if len(active) > 1:
            return {"action": "select_run", "key": key, "runs": active}
        if active:
            try:
                run = self.show(active[0]["id"], budget)
            except SummaryBudgetError as exc:
                return {
                    "action": "increase_budget",
                    "minimum_budget": exc.minimum,
                    "key": key,
                    "run_id": active[0]["id"],
                }
            action = (
                "review_inputs"
                if run["review_required"]
                else (
                    "owner_retry" if run["status"] == "needs_owner" else "record_step"
                )
            )
            if any(item["status"] == "unverified" for item in run["sources"].values()):
                action = "configure_sources"
            return {"action": action, "key": key, "run": run}
        return self._guide_plan(key, completed)

    def _guide_plan(self, key, completed):
        """A historical completion only covers the inputs it actually checked."""
        current = self.atlas.documents()
        plan = self.atlas.plan(key, 0, 1, documents=current)
        versions = plan["versions"]
        # Check each current source once, including when no run exists yet.
        anchors = {}
        for name in versions:
            card = current.latest[name].get("card")
            if card is not None and "source" not in card:
                continue
            doc = current[name]
            if isinstance(doc, Cue) and doc.anchor:
                anchors[name] = doc.anchor
        sources = inspect_many(self.sources, anchors)
        changed = sorted(k for k, s in sources.items() if s["status"] != "current")
        result = {"key": key, "plan": plan, "completed_runs": []}
        if changed:
            result.update(
                action="configure_sources" if self.sources is None else "review_inputs",
                review_required=changed,
                sources=sources,
            )
        else:
            matches = self._matching_runs(current, versions, completed)
            result.update(
                action="completed" if matches else "start_run", completed_runs=matches
            )
        previous = completed.keys() - set(result["completed_runs"])
        if previous:
            result["previous_runs"] = sorted(previous)
        return result

    def _matching_runs(self, current, versions, completed):
        # Batch metadata-only Task comparisons across all runs in one ledger scan.
        candidates = {}
        pending = set()
        for run_id, pins in completed.items():
            if pins.keys() != versions.keys():
                continue
            changed = {(k, v) for k, v in pins.items() if versions[k] != v}
            if all(isinstance(current[k], Task) for k, _ in changed):
                candidates[run_id] = changed
                pending.update(changed)
        if pending:
            for event in self.atlas.events():
                key = event["key"]
                pin = (key, event["version"])
                if pin in pending and _same_task(self.atlas.read(event), current[key]):
                    pending.remove(pin)
        return [rid for rid, changed in candidates.items() if not changed & pending]

    def start(self, key):
        with FileLock(self.atlas.path(".write.lock"), timeout=10):
            current = self.atlas.documents()
            key = self.workflow_target(key, current)
            plan = assemble(current, key)
            versions = plan["versions"]
            state = {
                "id": uuid.uuid4().hex,
                "route": key,
                "versions": versions,
                "status": "active",
                "step": 1,
                "seq": 0,
                "failures": {},
                "history": [],
            }
            view = self.view(state)
            if any(item["status"] == "unverified" for item in view["sources"].values()):
                raise AtlasError("configure a Git source directory with --sources")
            if view["review_required"]:
                raise AtlasError(
                    "review and refresh the source anchors before starting"
                )
            self.atlas.path("runs").mkdir(exist_ok=True)
            self.save(state)
            return view

    def inputs(self, state):
        versions = state["versions"]
        events = self.atlas.events()
        latest = {e["key"]: e for e in events}
        pinned = {
            e["key"]: self.atlas.read(e)
            for e in events
            if versions.get(e["key"]) == e["version"]
        }
        if set(pinned) != set(versions):
            raise AtlasError("missing pinned version")
        steps = assemble(pinned, state["route"])["steps"]
        anchors = inspect_many(
            self.sources,
            {k: d.anchor for k, d in pinned.items() if isinstance(d, Cue) and d.anchor},
        )
        changed = set()
        for key, version in versions.items():
            event = latest[key]
            if event["version"] == version:
                continue
            old = pinned[key]
            if isinstance(old, Task) and _same_task(old, self.atlas.read(event)):
                continue
            changed.add(key)
        changed.update(k for k, item in anchors.items() if item["status"] != "current")
        return pinned, steps, anchors, sorted(changed)

    def view(self, state, budget=16384, *, inputs=None):
        pinned, steps, anchors, changed = (
            self.inputs(state) if inputs is None else inputs
        )
        step = steps[state["step"] - 1]
        recommendation = None
        rules = {c["recommend_when"]: c for c in step["choices"] if c["recommend_when"]}
        if state["status"] == "active" and not changed:
            previous = state["history"][-1] if state["history"] else {}
            returning = (
                previous.get("outcome") in {"fail", "retry"}
                and previous["next_step"] == state["step"]
            )
            selected = rules.get("after_failure") if returning else None
            selected = selected or rules.get("default")
            if selected:
                recommendation = {
                    "key": selected["key"],
                    "reason": selected["reason"],
                    "rule": selected["recommend_when"],
                }
        return {
            **state,
            "choices": step["choices"],
            "recommendation": recommendation,
            "history": state["history"][-5:],
            "history_count": len(state["history"]),
            "review_required": changed,
            "sources": anchors,
            "task": step["task"],
            "active_route": step["route"],
            "title": step["title"],
            "criterion": step["criterion"],
            "context": self.atlas.resolve(pinned, step["cues"], budget),
            "on_fail": step["on_fail"],
            "max_retries": step["max_retries"],
            "step_count": len(steps),
        }

    def show(self, run_id, budget=16384):
        return self.view(self.load(run_id), budget)

    def close(self, run_id, expected, evidence):
        """Retire a checkpoint locally, preserving its pins and all prior evidence."""
        safe(evidence)
        if units(evidence) > 1000:
            raise AtlasError("evidence exceeds 1000 bytes")
        with FileLock(self.atlas.path(".write.lock"), timeout=10):
            state = self.load(run_id)
            if state["seq"] != expected:
                raise AtlasError("checkpoint conflict; reload the run")
            if state["status"] not in {"active", "needs_owner"}:
                raise AtlasError("only an open run can be closed")
            state["seq"] += 1
            state["status"] = "closed"
            state["history"].append(
                {
                    "seq": state["seq"],
                    "step": state["step"],
                    "outcome": "close",
                    "choice": None,
                    "evidence": evidence,
                    "next_step": state["step"],
                }
            )
            self.save(state)
            return {k: state[k] for k in ("id", "seq", "status")}

    def record(self, run_id, expected, outcome, evidence, choice=None):
        if outcome not in {"pass", "fail", "retry"}:
            raise AtlasError("invalid outcome")
        safe(evidence)
        if units(evidence) > 1000:
            raise AtlasError("evidence exceeds 1000 bytes")
        with FileLock(self.atlas.path(".write.lock"), timeout=10):
            state = self.load(run_id)
            if state["seq"] != expected:
                raise AtlasError("checkpoint conflict; reload the run")
            inputs = self.inputs(state)
            view = self.view(state, inputs=inputs)
            if any(item["status"] == "unverified" for item in view["sources"].values()):
                raise AtlasError("configure a Git source directory with --sources")
            if view["review_required"]:
                raise AtlasError(
                    "pinned inputs need review; refresh the atlas and start a new run"
                )
            number = state["step"]
            key = str(number)
            options = {c["key"]: c for c in view["choices"]}
            if outcome == "pass" and options and choice not in options:
                raise AtlasError("select an available choice to advance")
            if choice is not None and (outcome != "pass" or choice not in options):
                raise AtlasError("choice is not available for this outcome")
            if outcome == "retry":
                if state["status"] != "needs_owner":
                    raise AtlasError("operator retry requires a paused run")
                state["status"] = "active"
                state["failures"][key] = 0
                state["step"] = view["on_fail"]
            else:
                if state["status"] != "active":
                    raise AtlasError("run is not active")
                if outcome == "fail":
                    failures = state["failures"].get(key, 0) + 1
                    state["failures"][key] = failures
                    if failures > view["max_retries"]:
                        state["status"] = "needs_owner"
                    else:
                        state["step"] = view["on_fail"]
                elif number == view["step_count"]:
                    state["status"] = "complete"
                else:
                    state["step"] = (
                        options[choice]["next_step"] if choice else number + 1
                    )
            state["seq"] += 1
            state["history"].append(
                {
                    "seq": state["seq"],
                    "step": number,
                    "outcome": outcome,
                    "choice": choice,
                    "evidence": evidence,
                    "next_step": state["step"],
                }
            )
            # Validate the next view before publishing the checkpoint.
            result = self.view(state, inputs=inputs)
            self.save(state)
            return result
