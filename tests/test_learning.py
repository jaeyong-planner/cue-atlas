# SPDX-License-Identifier: MIT
import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_adapters import cli, executable

from cueatlas.atlas import Atlas, AtlasError, VersionGate
from cueatlas.learning import Learning
from cueatlas.model import Cue


def test_empty_atlas_learns_across_hosts_and_reuses_common_segment(tmp_path):
    root = tmp_path / "atlas"
    cli(root, "init")
    assert cli(root, "guide", "검토")["next_tool"] == "observe_step"

    def observe(work, position, title):
        return cli(
            root,
            "work",
            "observe",
            work,
            "--position",
            str(position),
            "--title",
            title,
            "--criterion",
            title + " complete",
            "--instruction",
            "Perform " + title,
            "--evidence",
            "Observed check",
        )

    for i, title in enumerate(["Prepare", "Check", "Record"], 1):
        assert observe("job-1", i, title)["suggestion"] is None
    single = cli(
        root,
        "work",
        "publish",
        "job-1",
        "--first",
        "2",
        "--last",
        "3",
        "--expected",
        "3",
        "--title",
        "Review evidence",
        "--label",
        "근거 검토",
        "--evidence",
        "Reusable sequence",
    )
    assert single["status"] == "created"
    observe("job-2", 1, "Receive")
    observe("job-2", 2, "Check")

    async def resume():
        params = StdioServerParameters(
            command=executable("cueatlas-mcp"),
            args=["--atlas", str(root), "--allow-writes"],
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            await client.initialize()

            async def call(tool, **kwargs):
                result = await client.call_tool(tool, kwargs)
                assert not result.isError, result.content
                return result.structuredContent

            assert (await call("work_context", work="job-2"))["next_position"] == 3
            last = await call(
                "observe_step",
                work="job-2",
                position=3,
                title="기록",
                cue=cli(root, "find", "Record", "--kind", "cue")[0]["key"],
                evidence="Observed result",
            )
            assert last["status"] == "reused" and last["suggestion"] == {
                "first": 2,
                "last": 3,
                "matching_other_works": 1,
                "workflow_cue": single["workflow_cue"],
            }
            promoted = await call(
                "publish_workflow",
                work="job-2",
                expected=3,
                title="Verificar pruebas",
                evidence="Repeated checks",
                first=2,
                last=3,
            )
            assert (
                promoted["status"] == "reused"
                and promoted["workflow_cue"] == single["workflow_cue"]
            )
            for query in (
                single["workflow_cue"],
                "[[" + single["workflow_cue"] + "]]",
                "ㄱㄱㄱㅌ",
                "VP",
            ):
                assert (await call("task_context", query=query))["key"] == single[
                    "task"
                ]
            run = await call("start_run", key="[[" + single["workflow_cue"] + "]]")
            assert run["step_count"] == 2 and run["title"] == "Check"
            assert "Perform Check" in run["context"]["text"]
            assert (
                await call(
                    "record_step",
                    run_id=run["id"],
                    expected=0,
                    passed=True,
                    evidence="Checked",
                )
            )["title"] == "Record"

    asyncio.run(resume())
    assert cli(root, "lint")["valid"]


def test_learning_retries_conflicts_pins_and_atomicity(tmp_path, monkeypatch):
    from cueatlas import atlas as module

    atlas = Atlas(tmp_path)
    atlas.init()
    learning = Learning(atlas)
    args = ("work", 1, "Check", "Checked", "Observed", "Compare headings")
    real = module.atomic

    def interrupt(path, data):
        if path.name == "gate.log":
            raise OSError("interrupted")
        real(path, data)

    with monkeypatch.context() as m:
        m.setattr(module, "atomic", interrupt)
        with pytest.raises(OSError):
            learning.observe(*args)
    assert not atlas.events()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: learning.observe(*args), range(2)))
    assert {r["status"] for r in results} == {"already_recorded", "created"}
    key = results[0]["cue"]
    assert len(atlas.events()) == 2
    with pytest.raises(AtlasError, match="position"):
        learning.observe("work", 1, "Other", "Other result", "Observed", "Other action")
    with pytest.raises(AtlasError, match="version conflict"):
        learning.publish("work", 2, "Review", "Checked")
    with monkeypatch.context() as m:
        m.setattr(module, "atomic", interrupt)
        with pytest.raises(OSError):
            learning.publish("work", 1, "Review", "Checked")
    assert len(atlas.events()) == 2
    published = learning.publish("work", 1, "Review", "Checked")
    assert (
        learning.publish("work", 1, "Review", "Checked")["workflow_cue"]
        == published["workflow_cue"]
    )
    assert len(atlas.events()) == 5
    VersionGate(atlas).record(
        Cue(key=key, version=2, summary="Change", body="Updated"),
        expected=1,
        evidence="Revised",
    )
    with pytest.raises(AtlasError, match="changed"):
        learning.publish("work", 1, "Review", "Checked")
    assert learning.show("work")["next_position"] == 2


def test_recurring_sequences_preserve_order_and_distinct_work_support(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learning = Learning(atlas)

    def submit(work, sequence):
        result = None
        for position, action in enumerate(sequence, 1):
            result = learning.observe(
                work, position, action, action + " done", "Checked", action
            )
        return result["suggestion"]

    assert submit("one", ["A", "B", "A", "B"]) is None
    assert submit("two", ["C", "B", "A"])["matching_other_works"] == 1
    assert submit("three", ["C", "A", "B"])["matching_other_works"] == 1
    assert submit("four", ["D", "A", "B"])["matching_other_works"] == 2
    first = learning.publish("one", 4, "Forward", "Repeated", first=1, last=2)
    reverse = learning.publish("two", 3, "Reverse", "Observed", first=2, last=3)
    assert first["workflow_cue"] != reverse["workflow_cue"]
