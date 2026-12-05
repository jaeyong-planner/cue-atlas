# SPDX-License-Identifier: MIT
"""Command-line interface for local reference material."""

import argparse
import json
import sys
from pathlib import Path

from .atlas import Atlas, VersionGate
from .learning import Learning
from .model import Cue, Route, Task
from .runs import Runs
from .semantic import choose_local
from .sources import locate


def parser():
    p = argparse.ArgumentParser(prog="cueatlas")
    p.add_argument("--atlas", type=Path, default=Path("atlas"))
    p.add_argument(
        "--require-behavior",
        action="store_true",
        help="require checked behavior for observation and publication",
    )
    p.add_argument(
        "--sources",
        type=Path,
        help="operator-selected Git directory containing source Markdown",
    )
    commands = p.add_subparsers(dest="command", required=True)
    for name in ("init", "lint", "index"):
        commands.add_parser(name)
    work = commands.add_parser("work").add_subparsers(dest="action", required=True)
    observe = work.add_parser("observe")
    publish = work.add_parser("publish")
    reinforce = work.add_parser("reinforce")
    reinforce.add_argument("cue")
    reinforce.add_argument("--expected", type=int, required=True)
    reinforce.add_argument("--instruction", required=True)
    reinforce.add_argument("--criterion")
    reinforce.add_argument("--behavior", type=json.loads)
    reinforce.add_argument(
        "--decision-effect",
        type=json.loads,
        help="JSON with a checked effect description and contrasting outcome names",
    )
    reinforce.add_argument("--evidence", required=True)
    observe.add_argument("--distinct", action="store_true")
    publish.add_argument("--distinct", action="store_true")
    publish.add_argument("--target")
    publish.add_argument("--expected-route", type=int)
    show_work = work.add_parser("show")
    handoff = work.add_parser("handoff")
    handoff.add_argument("work")
    handoff.add_argument("--required-outcome")
    handoff.add_argument("--workflow-query")
    handoff.add_argument("--request", help="infer an eligible method from new wording")
    handoff.add_argument("--local-model")
    handoff.add_argument(
        "--embedding-model",
        help="Local Ollama embedding model for per-task top-k retrieval",
    )
    handoff.add_argument("--local-port", type=int, default=11434)
    observe.add_argument("--routine-label")
    observe.add_argument(
        "--behavior",
        type=json.loads,
        help="JSON receipt with a versioned suite and observed contrast-case results",
    )
    observe.add_argument("--finish-routine", action="store_true")
    observe.add_argument("--compact-response", action="store_true")
    for command in (show_work, observe):
        command.add_argument(
            "--required-outcome",
            help="Only offer next steps with this exact declared outcome ID",
        )
    observe.add_argument(
        "--outcome", help="Outcome ID established by this observed step"
    )
    observe.add_argument(
        "--review-unmatched",
        action="store_true",
        help="Include other learned step Cues for host review",
    )
    observe.add_argument("--candidate-offset", type=int, default=0)
    observe.add_argument("--review-revision", type=int)
    show_work.add_argument("--offset", type=int, default=0)
    show_work.add_argument("--expected-revision", type=int)
    show_work.add_argument("--limit", type=int, default=5)
    for command in (observe, publish, show_work):
        command.add_argument("work")
    for command in (observe, publish):
        command.add_argument("--title", required=True)
        command.add_argument("--evidence", required=True)
    observe.add_argument("--position", type=int, required=True)
    observe.add_argument("--criterion")
    entry = observe.add_mutually_exclusive_group(required=True)
    entry.add_argument("--instruction")
    entry.add_argument("--cue")
    publish.add_argument("--expected", type=int, required=True)
    publish.add_argument("--label", action="append", default=[])
    publish.add_argument("--first", type=int, default=1)
    publish.add_argument("--last", type=int)
    find = commands.add_parser("find")
    find.add_argument("query")
    find.add_argument("--kind", choices=["cue", "route", "task"])
    guide = commands.add_parser("guide")
    guide.add_argument("query")
    guide.add_argument("--budget", type=int, default=4096)
    tasks = commands.add_parser("task").add_subparsers(dest="action", required=True)
    register = tasks.add_parser("add")
    register.add_argument("key")
    register.add_argument("--route", dest="routes", action="append", required=True)
    for flag, dest in (("needs", "needs"), ("origin", "origins"), ("label", "labels")):
        group = register.add_mutually_exclusive_group()
        group.add_argument("--" + flag, action="append", dest=dest)
        group.add_argument("--clear-" + dest, action="store_const", const=[], dest=dest)

    register.add_argument("--summary", required=True)
    register.add_argument("--expected", type=int, default=0)
    register.add_argument("--evidence", required=True)
    plan = tasks.add_parser("assemble")
    plan.add_argument("key")
    plan.add_argument("--offset", type=int, default=0)
    plan.add_argument("--limit", type=int, default=20)
    source = commands.add_parser("source")
    source.add_argument("key")
    link = commands.add_parser("link")
    link.add_argument("key")
    link.add_argument("path")
    link.add_argument("marker")
    link.add_argument("--expected", type=int, default=0)
    link.add_argument("--summary", required=True)
    link.add_argument("--evidence", required=True)
    runs = commands.add_parser("run").add_subparsers(dest="action", required=True)
    runs.add_parser("list")
    log = runs.add_parser("history")
    log.add_argument("id")
    log.add_argument("--offset", type=int, default=0)
    log.add_argument("--limit", type=int, default=20)
    runs.add_parser("start").add_argument("key")
    show = runs.add_parser("show")
    show.add_argument("id")
    show.add_argument("--budget", type=int, default=16384)
    for action in ("pass", "fail", "retry", "close"):
        command = runs.add_parser(action)
        command.add_argument("id")
        if action == "pass":
            command.add_argument("--choice")
        command.add_argument("--expected", type=int, required=True)
        command.add_argument("--evidence", required=True)
    add = commands.add_parser("add")
    add.add_argument("key")
    add.add_argument("--summary", required=True)
    add.add_argument(
        "--from", dest="source", type=Path, help="UTF-8 body file (default: stdin)"
    )
    add.add_argument("--evidence", required=True)
    resolve = commands.add_parser("resolve")
    resolve.add_argument("references", nargs="+")
    resolve.add_argument("--budget", type=int, required=True)
    gate = commands.add_parser("gate")
    gate.add_argument("key")
    gate.add_argument("--expected", type=int, required=True)
    gate.add_argument("--evidence", required=True)
    gate.add_argument("--summary")
    gate.add_argument("--from", dest="source", type=Path, required=True)
    routes = commands.add_parser("route").add_subparsers(dest="action", required=True)
    match = routes.add_parser("match")
    match.add_argument("query", nargs="?", default="")
    run = routes.add_parser("run")
    run.add_argument("key")
    run.add_argument("--budget", type=int, required=True)
    new = routes.add_parser("add")
    new.add_argument("key")
    new.add_argument("--summary", required=True)
    new.add_argument("--from", dest="source", type=Path, required=True)
    new.add_argument("--evidence", required=True)
    for command in (add, gate, new, link):
        command.add_argument(
            "--label",
            dest="labels",
            action="append",
            help="repeat for translated titles and aliases",
        )
    return p


def execute(args):
    atlas = Atlas(args.atlas)
    if args.command == "init":
        atlas.init()
        return {"initialized": True}
    if args.command == "work":
        learning = Learning(atlas, require_behavior=args.require_behavior)
        if args.action == "handoff":
            if args.embedding_model and args.request is None:
                raise ValueError(
                    "--embedding-model requires --request and --local-model"
                )
            if args.request is not None:
                if (
                    args.required_outcome is not None
                    or args.workflow_query is not None
                    or not args.local_model
                ):
                    raise ValueError(
                        "use --request with --local-model and without an outcome or alias"
                    )
                return learning.request_handoff(
                    args.work,
                    args.request,
                    lambda q, m: choose_local(
                        q,
                        m,
                        args.local_model,
                        args.local_port,
                        embedding_model=args.embedding_model,
                    ),
                    ranked=bool(args.embedding_model),
                )
            return learning.handoff(
                args.work, args.required_outcome, args.workflow_query
            )
        if args.action == "reinforce":
            return learning.reinforce(
                args.cue,
                args.expected,
                args.instruction,
                args.evidence,
                args.criterion,
                args.behavior,
                args.decision_effect,
            )
        if args.action == "show":
            return learning.show(
                args.work,
                args.offset,
                args.limit,
                args.required_outcome,
                args.expected_revision,
            )
        if args.action == "publish":
            return learning.publish(
                args.work,
                args.expected,
                args.title,
                args.evidence,
                args.label,
                args.first,
                args.last,
                args.target,
                args.expected_route,
                args.distinct,
            )
        return learning.observe(
            args.work,
            args.position,
            args.title,
            args.criterion,
            args.evidence,
            args.instruction,
            args.cue,
            args.distinct,
            outcome=args.outcome,
            required_outcome=args.required_outcome,
            review_unmatched=args.review_unmatched,
            candidate_offset=args.candidate_offset,
            review_revision=args.review_revision,
            finish_routine=args.finish_routine,
            compact_response=args.compact_response,
            routine_label=args.routine_label,
            behavior=args.behavior,
        )
    if args.command == "lint":
        return {"documents": len(atlas.snapshot(history=True)), "valid": True}
    if args.command == "resolve":
        return atlas.resolve(atlas.documents(), args.references, args.budget)
    if args.command == "index":
        return atlas.discover(kind="cue")
    if args.command == "guide":
        return Runs(atlas, args.sources).guide(args.query, args.budget)
    if args.command == "task":
        if args.action == "assemble":
            return atlas.plan(args.key, args.offset, args.limit)
        old = atlas.documents().get(args.key)
        preserved = (
            old.model_dump(include={"labels", "origins", "needs"})
            if isinstance(old, Task)
            else {}
        )
        for field in ("labels", "origins", "needs"):
            supplied = getattr(args, field)
            if supplied is not None:
                preserved[field] = supplied
        doc = Task(
            key=args.key,
            summary=args.summary,
            **preserved,
            routes=args.routes,
            version=args.expected + 1,
        )
        return VersionGate(atlas).record(
            doc, expected=args.expected, evidence=args.evidence
        )
    if args.command == "find":
        return atlas.discover(args.query, args.kind)
    if args.command == "source":
        return atlas.source(args.key, args.sources)
    if args.command == "link":
        anchor, body, _ = locate(args.sources, args.path, args.marker)
        old = atlas.documents().get(args.key)
        labels = args.labels if args.labels is not None else (old.labels if old else [])
        doc = Cue(
            key=args.key,
            summary=args.summary,
            body=body,
            anchor=anchor,
            labels=labels,
            version=args.expected + 1,
        )
        return VersionGate(atlas).record(
            doc, expected=args.expected, evidence=args.evidence
        )
    if args.command == "run":
        runs = Runs(atlas, args.sources)
        if args.action == "start":
            return runs.start(args.key)
        if args.action == "history":
            return runs.history(args.id, args.offset, args.limit)
        if args.action == "list":
            return runs.listing()
        if args.action == "close":
            return runs.close(args.id, args.expected, args.evidence)
        if args.action == "show":
            return runs.show(args.id, args.budget)
        return runs.record(
            args.id,
            args.expected,
            args.action,
            args.evidence,
            getattr(args, "choice", None),
        )
    if args.command == "route" and args.action == "run":
        return atlas.route(args.key, args.budget)
    if args.command == "route" and args.action == "match":
        return atlas.discover(args.query, "route")

    labels = args.labels or []
    expected = 0
    old = None
    summary = args.summary
    is_route = args.command == "route"
    if args.command == "gate":
        old = atlas.documents().get(args.key)
        if old is None:
            raise ValueError("unknown key")
        if isinstance(old, Task):
            raise ValueError("revise Tasks with task add --expected")
        if isinstance(old, Cue) and old.anchor:
            raise ValueError("refresh linked Cues with link --expected")
        labels = old.labels if args.labels is None else args.labels
        expected = args.expected
        summary = old.summary if summary is None else summary
        is_route = isinstance(old, Route)
    data = args.source.read_text("utf-8") if args.source else sys.stdin.read()
    fields = {
        "labels": labels,
        "key": args.key,
        "summary": summary,
        "version": expected + 1,
    }
    doc = (
        Route(**fields, steps=json.loads(data))
        if is_route
        else Cue(
            **fields,
            body=data,
            learned_criterion=old.learned_criterion if isinstance(old, Cue) else None,
        )
    )
    return VersionGate(atlas).record(doc, expected=expected, evidence=args.evidence)


def main():
    args = parser().parse_args()
    try:
        result = execute(args)
    except (ValueError, OSError) as error:
        print(f"cueatlas: {error}", file=sys.stderr)
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
