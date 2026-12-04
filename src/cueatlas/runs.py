# SPDX-License-Identifier: MIT
"""Durable checkpoints for evidence-based, bounded Route loops."""

import json
import re
import uuid

from filelock import FileLock

from .atlas import AtlasError, atomic
from .model import Cue, safe, units
from .sources import inspect
from .tasks import assemble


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

    def listing(self):
        result = []
        for path in sorted(self.atlas.path("runs").glob("*.json")):
            state = self.load(path.stem)
            result.append(
                {k: state[k] for k in ("id", "route", "step", "status", "seq")}
            )
        return result

    def guide(self, query, budget=4096):
        """One read-only entry point for a host that only knows a task reference."""
        if not query.strip() or budget < 0:
            raise AtlasError("provide a task search query and a nonnegative budget")
        hits = self.atlas.discover(query, "task")
        if len(hits) != 1:
            return {
                "action": "select_task" if hits else "no_match",
                "total": len(hits),
                "candidates": hits[:10],
            }
        key = hits[0]["key"]
        runs = [r for r in self.listing() if r["route"] == key]
        active = [r for r in runs if r["status"] != "complete"]
        if len(active) > 1:
            return {"action": "select_run", "key": key, "runs": active}
        if active:
            run = self.show(active[0]["id"], budget)
            action = (
                "review_inputs"
                if run["review_required"]
                else (
                    "owner_retry" if run["status"] == "needs_owner" else "record_step"
                )
            )
            return {"action": action, "key": key, "run": run}
        return {
            "action": "completed" if runs else "start_run",
            "key": key,
            "completed_runs": [r["id"] for r in runs],
            "plan": self.atlas.plan(key, 0, 1),
        }

    def start(self, key):
        with FileLock(self.atlas.path(".write.lock"), timeout=10):
            plan = assemble(self.atlas.documents(), key)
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
            if view["review_required"]:
                raise AtlasError(
                    "review and refresh the source anchors before starting"
                )
            self.atlas.path("runs").mkdir(exist_ok=True)
            self.save(state)
            return view

    def view(self, state, budget=16384):
        versions = state["versions"]
        events = self.atlas.events()
        latest = {e["key"]: e["version"] for e in events}
        pinned = {
            e["key"]: self.atlas.read(e)
            for e in events
            if versions.get(e["key"]) == e["version"]
        }
        if set(pinned) != set(versions):
            raise AtlasError("missing pinned version")
        steps = assemble(pinned, state["route"])["steps"]
        step = steps[state["step"] - 1]
        anchors = {
            k: inspect(self.sources, d.anchor)
            for k, d in pinned.items()
            if isinstance(d, Cue) and d.anchor
        }
        changed = [k for k, v in versions.items() if latest.get(k) != v]
        unverified = [k for k, item in anchors.items() if item["status"] != "current"]
        recommendation = None
        rules = {c["recommend_when"]: c for c in step["choices"] if c["recommend_when"]}
        if state["status"] == "active" and not (changed or unverified):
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
            "review_required": sorted(set(changed + unverified)),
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
            view = self.view(state)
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
            result = self.view(state)
            self.save(state)
            return result
