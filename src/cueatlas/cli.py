# SPDX-License-Identifier: MIT
"""Command-line interface for local reference material."""

import argparse
import json
import sys
from pathlib import Path

from .atlas import Atlas, VersionGate
from .model import Cue, Route


def parser():
    p = argparse.ArgumentParser(prog="cueatlas")
    p.add_argument("--atlas", type=Path, default=Path("atlas"))
    commands = p.add_subparsers(dest="command", required=True)
    for name in ("init", "lint", "index"):
        commands.add_parser(name)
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
    return p


def execute(args):
    atlas = Atlas(args.atlas)
    if args.command == "init":
        atlas.init()
        return {"initialized": True}
    if args.command == "lint":
        return {"documents": len(atlas.snapshot(history=True)), "valid": True}
    if args.command == "resolve":
        return atlas.resolve(atlas.snapshot(), args.references, args.budget)
    if args.command == "index":
        return atlas.index(atlas.snapshot())
    if args.command == "route" and args.action == "run":
        return atlas.route(args.key, args.budget)
    if args.command == "route" and args.action == "match":
        return atlas.index(atlas.snapshot(), kind="route", query=args.query)

    expected = 0
    summary = args.summary
    is_route = args.command == "route"
    if args.command == "gate":
        old = atlas.snapshot().get(args.key)
        if old is None:
            raise ValueError("unknown key")
        expected = args.expected
        summary = old.summary if summary is None else summary
        is_route = isinstance(old, Route)
    data = args.source.read_text("utf-8") if args.source else sys.stdin.read()
    fields = {"key": args.key, "summary": summary, "version": expected + 1}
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
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
