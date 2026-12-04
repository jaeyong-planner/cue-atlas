# SPDX-License-Identifier: MIT
"""Command-line interface for local reference material."""

import argparse
import json
import sys
from pathlib import Path

from .atlas import Atlas, VersionGate
from .model import Cue, Route, Task
from .runs import Runs
from .sources import locate


def parser():
    p = argparse.ArgumentParser(prog="cueatlas")
    p.add_argument("--atlas", type=Path, default=Path("atlas"))
    p.add_argument(
        "--sources",
        type=Path,
        help="operator-selected Git directory containing source Markdown",
    )
    commands = p.add_subparsers(dest="command", required=True)
    for name in ("init", "lint", "index"):
        commands.add_parser(name)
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
        else Cue(**fields, body=data)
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
