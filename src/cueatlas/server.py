# SPDX-License-Identifier: MIT
"""Local stdio MCP adapter. The launcher selects the atlas directory."""

import argparse
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .atlas import Atlas, VersionGate
from .model import Cue, Route, Step


def create_server(atlas: Atlas, allow_writes: bool = False) -> FastMCP:
    server = FastMCP("Cue Atlas")

    @server.tool()
    def list_cues() -> list[dict[str, Any]]:
        """List keys, summaries and versions for available Cues."""
        return atlas.index(atlas.snapshot())

    @server.tool()
    def search_cues(query: str) -> list[dict[str, Any]]:
        """Find literal text in Cue keys or summaries."""
        return atlas.index(atlas.snapshot(), query=query)

    @server.tool()
    def resolve(references: list[str], budget: int) -> dict[str, Any]:
        """Return budgeted reference data in caller priority order."""
        return atlas.resolve(atlas.snapshot(), references, budget)

    @server.tool()
    def get_route(
        name: str = "", budget: int = 1000, query: str = ""
    ) -> dict[str, Any]:
        """Discover matching Routes, or render a named Route with a per-step budget."""
        if name:
            return atlas.route(name, budget)
        return {"routes": atlas.index(atlas.snapshot(), kind="route", query=query)}

    @server.tool()
    def propose_version(
        key: str,
        expected: int,
        evidence: str,
        summary: str,
        body: str | None = None,
        steps: list[Step] | None = None,
    ) -> dict[str, Any]:
        """Submit exactly one Cue body or Route step list to the Version Gate."""
        if not allow_writes:
            raise ValueError("writes disabled by launcher")
        if (body is None) == (steps is None):
            raise ValueError("provide exactly one of body or steps")
        fields = {"key": key, "summary": summary, "version": expected + 1}
        doc = (
            Cue(**fields, body=body)
            if body is not None
            else Route(**fields, steps=steps)
        )
        return VersionGate(atlas).record(doc, expected=expected, evidence=evidence)

    return server


def main():
    parser = argparse.ArgumentParser(prog="cueatlas-mcp")
    parser.add_argument("--atlas", type=Path, default=Path("atlas"))
    parser.add_argument("--allow-writes", action="store_true")
    args = parser.parse_args()
    create_server(Atlas(args.atlas), args.allow_writes).run(transport="stdio")
