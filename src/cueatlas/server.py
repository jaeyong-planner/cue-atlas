# SPDX-License-Identifier: MIT
"""Local stdio MCP adapter. The launcher selects the atlas directory."""

import argparse
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .atlas import Atlas, VersionGate
from .learning import Learning
from .model import BehaviorReceipt, Cue, DecisionEffect, Route, Step
from .runs import Runs
from .semantic import choose_local


def create_server(
    atlas: Atlas,
    allow_writes: bool = False,
    sources: Path | None = None,
    local_model: str | None = None,
    local_port: int = 11434,
    embedding_model: str | None = None,
) -> FastMCP:
    if embedding_model and not local_model:
        raise ValueError("an embedding model requires a local judgment model")
    server = FastMCP("Cue Atlas")

    runs = Runs(atlas, sources)

    learning = Learning(atlas, require_behavior=local_model is not None)

    @server.tool()
    def work_context(
        work: str,
        offset: int = 0,
        limit: int = 5,
        required_outcome: str | None = None,
        expected_revision: int | None = None,
    ) -> dict[str, Any]:
        """Read observations and revision notices. Resumes the pending outcome from the trace. Pass required_outcome for a read-only override."""
        return learning.show(work, offset, limit, required_outcome, expected_revision)

    @server.tool()
    def work_handoff(
        work: str,
        required_outcome: str | None = None,
        workflow_query: str | None = None,
        request: str | None = None,
    ) -> dict[str, Any]:
        """Read just the next method, its Cue and criterion, or an explicit decision state."""
        if request is not None:
            if (
                not local_model
                or required_outcome is not None
                or workflow_query is not None
            ):
                raise ValueError(
                    "use request alone with a launcher-configured local model"
                )
            return learning.request_handoff(
                work,
                request,
                lambda q, m: choose_local(
                    q, m, local_model, local_port, embedding_model=embedding_model
                ),
                ranked=bool(embedding_model),
            )
        return learning.handoff(work, required_outcome, workflow_query)

    @server.tool()
    def observe_step(
        work: str,
        position: int,
        title: str,
        evidence: str,
        criterion: str | None = None,
        instruction: str | None = None,
        cue: str | None = None,
        distinct: bool = False,
        outcome: str | None = None,
        required_outcome: str | None = None,
        review_unmatched: bool = False,
        candidate_offset: int = 0,
        review_revision: int | None = None,
        finish_routine: bool = False,
        compact_response: bool = False,
        routine_label: str | None = None,
        behavior: BehaviorReceipt | None = None,
    ) -> dict[str, Any]:
        """After doing a novel step, extract a reusable instruction and success criterion.
        Set finish_routine at a verified boundary to store an exact recurring segment
        automatically. compact_response returns the handoff without the trace.
        Supply an existing Cue key instead of an instruction when appropriate. Record only
        a short observation. Declare outcome on the observed step and required_outcome for the next step.
        Unmatched methods return candidates in every language. Use review_unmatched to include additional candidates even with lexical matches; pass the review_revision to page or confirm. For review_existing, reuse a candidate or refine it with reinforce_cue. Set distinct only for a different method.
        """
        if not allow_writes:
            raise ValueError("writes disabled by launcher")
        return learning.observe(
            work,
            position,
            title,
            criterion,
            evidence,
            instruction,
            cue,
            distinct,
            outcome=outcome,
            required_outcome=required_outcome,
            review_unmatched=review_unmatched,
            candidate_offset=candidate_offset,
            review_revision=review_revision,
            finish_routine=finish_routine,
            compact_response=compact_response,
            routine_label=routine_label,
            behavior=behavior,
        )

    @server.tool()
    def reinforce_cue(
        cue: str,
        expected: int,
        instruction: str,
        evidence: str,
        criterion: str | None = None,
        behavior: BehaviorReceipt | None = None,
        decision_effect: DecisionEffect | None = None,
    ) -> dict[str, Any]:
        """Refine a learned step in place with concise reusable text and evidence."""
        if not allow_writes:
            raise ValueError("writes disabled by launcher")
        return learning.reinforce(
            cue, expected, instruction, evidence, criterion, behavior, decision_effect
        )

    @server.tool()
    def publish_workflow(
        work: str,
        expected: int,
        title: str,
        evidence: str,
        labels: list[str] | None = None,
        first: int = 1,
        last: int | None = None,
        target: str | None = None,
        expected_route: int | None = None,
        distinct: bool = False,
    ) -> dict[str, Any]:
        """Name a reusable observed sequence after a useful first case or a recurrence.
        For a related method, pass its target workflow Cue and expected_route to reinforce it in place. Pass the returned workflow Cue to task_context.
        """
        if not allow_writes:
            raise ValueError("writes disabled by launcher")
        return learning.publish(
            work,
            expected,
            title,
            evidence,
            labels or [],
            first,
            last,
            target,
            expected_route,
            distinct,
        )

    @server.tool()
    def list_cues() -> list[dict[str, Any]]:
        """List keys, summaries and versions for available Cues."""
        return atlas.discover(kind="cue")

    @server.tool()
    def search_cues(query: str) -> list[dict[str, Any]]:
        """Rank Cues by key, translated label, initials or partial text."""
        return atlas.discover(query, "cue")

    @server.tool()
    def resolve(references: list[str], budget: int) -> dict[str, Any]:
        """Return budgeted reference data in caller priority order."""
        return atlas.resolve(atlas.documents(), references, budget)

    @server.tool()
    def get_route(
        name: str = "", budget: int = 1000, query: str = ""
    ) -> dict[str, Any]:
        """Discover matching Routes, or render a named Route with a per-step budget."""
        if name:
            return atlas.route(name, budget)
        return {"routes": atlas.discover(query, "route")}

    @server.tool()
    def propose_version(
        key: str,
        expected: int,
        evidence: str,
        summary: str,
        labels: list[str] | None = None,
        body: str | None = None,
        steps: list[Step] | None = None,
    ) -> dict[str, Any]:
        """Submit exactly one Cue body or Route step list to the Version Gate."""
        if not allow_writes:
            raise ValueError("writes disabled by launcher")
        if (body is None) == (steps is None):
            raise ValueError("provide exactly one of body or steps")
        old = atlas.documents().get(key)
        if isinstance(old, Cue) and old.anchor:
            raise ValueError("refresh linked Cues using the local link command")
        fields = {
            "labels": labels if labels is not None else (old.labels if old else []),
            "key": key,
            "summary": summary,
            "version": expected + 1,
        }
        doc = (
            Cue(
                **fields,
                body=body,
                learned_criterion=old.learned_criterion
                if isinstance(old, Cue)
                else None,
            )
            if body is not None
            else Route(**fields, steps=steps)
        )
        return VersionGate(atlas).record(doc, expected=expected, evidence=evidence)

    @server.tool()
    def task_context(query: str, budget: int = 4096) -> dict[str, Any]:
        """Start here with a task ID, message reference or label. Read the next action and choices."""
        return runs.guide(query, budget)

    @server.tool()
    def find_tasks(query: str, offset: int = 0, limit: int = 10) -> dict[str, Any]:
        """Find task candidates by key, message reference, localized label or initials."""
        if offset < 0 or not 1 <= limit <= 100:
            raise ValueError("invalid page")
        rows = atlas.discover(query, "task")
        return {
            "total": len(rows),
            "offset": offset,
            "tasks": rows[offset : offset + limit],
        }

    @server.tool()
    def assemble_task(key: str, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        """Assemble prerequisites once and list ordered Route steps without Cue bodies."""
        return atlas.plan(key, offset, limit)

    @server.tool()
    def get_source(key: str) -> dict[str, Any]:
        """Read the pinned source excerpt and check its committed location."""
        return atlas.source(key, sources)

    @server.tool()
    def list_runs() -> list[dict[str, Any]]:
        """List saved checkpoints, including IDs for session handoff."""
        return runs.listing()

    @server.tool()
    def resume_run(run_id: str, budget: int = 16384) -> dict[str, Any]:
        """Read the current step, pinned inputs, drift and previous evidence."""
        return runs.show(run_id, budget)

    @server.tool()
    def run_history(run_id: str, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        """Page older checkpoint evidence."""
        return runs.history(run_id, offset, limit)

    @server.tool()
    def start_run(key: str) -> dict[str, Any]:
        """Start a checkpointed run for an exact Task, Route or published workflow Cue."""
        if not allow_writes:
            raise ValueError("writes disabled by launcher")
        return runs.start(key)

    @server.tool()
    def record_step(
        run_id: str,
        expected: int,
        passed: bool,
        evidence: str,
        choice: str | None = None,
    ) -> dict[str, Any]:
        """Record a reported check result; never executes a command."""
        if not allow_writes:
            raise ValueError("writes disabled by launcher")
        return runs.record(
            run_id, expected, "pass" if passed else "fail", evidence, choice
        )

    return server


def main():
    parser = argparse.ArgumentParser(prog="cueatlas-mcp")
    parser.add_argument("--atlas", type=Path, default=Path("atlas"))
    parser.add_argument("--allow-writes", action="store_true")
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--local-model")
    parser.add_argument("--embedding-model")
    parser.add_argument("--local-port", type=int, default=11434)
    args = parser.parse_args()
    create_server(
        Atlas(args.atlas),
        args.allow_writes,
        args.sources,
        args.local_model,
        args.local_port,
        args.embedding_model,
    ).run(transport="stdio")
