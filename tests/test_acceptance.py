# SPDX-License-Identifier: MIT
"""Machine-checkable product intent for the reference distribution."""

import ast
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAGLINE = (
    "A token-lean reference atlas and pattern-first workflow protocol for AI agents"
)


def test_brief_and_release_contract():
    brief = (ROOT / "BRIEF_ECHO.md").read_text("utf-8")
    for term in (
        TAGLINE,
        "Cue Atlas",
        "Cue [[KEY]]",
        "Resolve",
        "Route",
        "Version Gate",
    ):
        assert term in brief
    readme = (ROOT / "README.md").read_text("utf-8")
    assert readme.split("\n\n")[1] == TAGLINE
    assert "Retain the copyright and permission notices" in readme
    assert "Copyright (c) 2026 Jaeyong Jeong" in (ROOT / "LICENSE").read_text("utf-8")
    files = list((ROOT / "src").rglob("*.py")) + list((ROOT / "tests").rglob("*.py"))
    files.extend((ROOT / "eval").glob("*.py"))
    identifiers = set()
    for path in files:
        source = path.read_text("utf-8")
        assert source.splitlines()[0] == "# SPDX-License-Identifier: MIT"
        if ROOT / "src" in path.parents:
            identifiers.update(
                n.name
                for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.ClassDef)
            )
    assert {"Cue", "Resolve", "Route", "VersionGate"} <= identifiers
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    assert set(project["project"]["scripts"]) == {"cueatlas", "cueatlas-mcp"}
