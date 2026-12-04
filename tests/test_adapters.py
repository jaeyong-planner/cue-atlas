# SPDX-License-Identifier: MIT
import asyncio
import json
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BIN = Path(sys.executable).parent


def executable(name):
    return str(BIN / (name + ".exe" if sys.platform == "win32" else name))


def cli(root, *args):
    cmd = [executable("cueatlas"), "--atlas", str(root), *args]
    run = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return json.loads(run.stdout)


def test_stdio_and_cli_share_a_portable_atlas(tmp_path):
    root = tmp_path / "atlas"
    cli(root, "init")
    base = Path(__file__).resolve().parents[1] / "examples"
    cli(
        root,
        "add",
        "CHECK",
        "--summary",
        "Check table headings",
        "--from",
        str(base / "check.txt"),
        "--evidence",
        "Checked sample",
    )
    cli(
        root,
        "route",
        "add",
        "REVIEW",
        "--summary",
        "Review a table",
        "--from",
        str(base / "review.json"),
        "--evidence",
        "Checked order",
    )
    expected = cli(root, "resolve", "[[CHECK]]", "--budget", "30")

    async def exercise(writable):
        args = ["--atlas", str(root)]
        if writable:
            args.append("--allow-writes")
        server = StdioServerParameters(command=executable("cueatlas-mcp"), args=args)
        async with (
            stdio_client(server) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            assert {t.name for t in (await session.list_tools()).tools} == {
                "find_tasks",
                "work_context",
                "work_handoff",
                "observe_step",
                "reinforce_cue",
                "publish_workflow",
                "task_context",
                "assemble_task",
                "get_source",
                "list_runs",
                "run_history",
                "resume_run",
                "start_run",
                "record_step",
                "list_cues",
                "resolve",
                "search_cues",
                "get_route",
                "propose_version",
            }
            result = await session.call_tool(
                "resolve", {"references": ["[[CHECK]]"], "budget": 30}
            )
            assert not result.isError and result.structuredContent == expected
            route = await session.call_tool(
                "get_route", {"name": "REVIEW", "budget": 160}
            )
            assert route.structuredContent == cli(
                root, "route", "run", "REVIEW", "--budget", "160"
            )
            assert (
                await session.call_tool("get_route", {"query": "table"})
            ).structuredContent["routes"]
            for name, params in [
                ("list_cues", {}),
                ("search_cues", {"query": "HEADINGS"}),
            ]:
                response = await session.call_tool(name, params)
                assert not response.isError and "CHECK" in response.content[0].text
            update = {
                "key": "CHECK",
                "expected": 1,
                "evidence": "Checked example",
                "summary": "Revise",
                "body": "Updated heading",
            }
            response = await session.call_tool("propose_version", update)
            assert response.isError is (not writable)
            if writable:
                assert (await session.call_tool("propose_version", update)).isError
            assert (await session.call_tool("execute", {})).isError

    asyncio.run(exercise(False))
    asyncio.run(exercise(True))
    assert cli(root, "lint") == {"valid": True, "documents": 2}
    assert cli(root, "index")[0]["version"] == 2
