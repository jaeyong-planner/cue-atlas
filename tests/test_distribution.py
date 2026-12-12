# SPDX-License-Identifier: MIT
"""Verify the developer credit delivered to installed CLI users."""

from importlib.metadata import distribution


def test_installed_distribution_keeps_developer_and_license():
    package = distribution("cue-atlas")
    assert package.metadata["Author"] == "Jaeyong Jeong"
    assert "Repository, https://github.com/jaeyong-planner/cue-atlas" in (
        package.metadata.get_all("Project-URL") or []
    )
    notice = package.read_text("licenses/LICENSE")
    assert notice and "Copyright (c) 2026 Jaeyong Jeong" in notice
    scripts = {ep.name for ep in package.entry_points if ep.group == "console_scripts"}
    assert {"cueatlas", "cueatlas-mcp"} <= scripts
