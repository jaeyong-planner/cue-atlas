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
            "--distinct",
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

            active = await call("work_context", work="job-2", limit=1)
            assert active["next_position"] == 3
            assert (
                active["continuations"]
                == cli(root, "work", "show", "job-2", "--limit", "1")["continuations"]
            )
            (option,) = active["continuations"]["options"]
            assert option["workflow_cue"] == single["workflow_cue"]
            assert option["next_step"]["criterion"] == "Record complete"
            assert option["first"] == 2 and option["remaining_steps"] == 1
            last = await call(
                "observe_step",
                work="job-2",
                position=3,
                title="기록",
                cue=option["next_step"]["cue"],
                evidence="Observed result",
            )
            assert last["continuations"]["total"] == 0
            assert last["status"] == "reused" and last["suggestion"] == {
                "first": 2,
                "last": 3,
                "matching_other_works": 1,
                "action": "reuse_workflow",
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

            refined = await call(
                "reinforce_cue",
                cue=option["next_step"]["cue"],
                expected=1,
                instruction="Record the verified result and unit",
                evidence="Verified",
            )
            assert refined["status"] == "reinforced"
            assert (
                cli(
                    root,
                    "work",
                    "reinforce",
                    refined["cue"],
                    "--expected",
                    "2",
                    "--instruction",
                    "Record the verified result and unit",
                    "--evidence",
                    "Repeat",
                )["status"]
                == "unchanged"
            )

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
                work,
                position,
                action,
                action + " done",
                "Checked",
                action,
                distinct=True,
            )
        return result["suggestion"]

    assert submit("one", ["A", "B", "A", "B"]) is None
    assert submit("two", ["C", "B", "A"])["matching_other_works"] == 1
    assert submit("three", ["C", "A", "B"])["matching_other_works"] == 1
    assert submit("four", ["D", "A", "B"])["matching_other_works"] == 2
    first = learning.publish("one", 4, "Forward", "Repeated", first=1, last=2)
    reverse = learning.publish("two", 3, "Reverse", "Observed", first=2, last=3)
    assert first["workflow_cue"] != reverse["workflow_cue"]


def test_continuation_choices_rank_page_and_reject_drift(tmp_path, monkeypatch):
    atlas = Atlas(tmp_path)
    atlas.init()
    learner = Learning(atlas)

    def observe(work, position, name):
        return learner.observe(
            work,
            position,
            name,
            name + " done",
            "Observed",
            "Perform " + name,
            distinct=True,
        )

    def publish(work, steps):
        for pos, name in enumerate(steps, 1):
            observe(work, pos, name)
        return learner.publish(work, len(steps), work, "Checked")

    pattern_c = publish("Review-C", ["A", "B", "C"])
    pattern_e = publish("Review-E", ["A", "B", "E"])
    pattern_d = publish("Review-D", ["B", "D"])
    unrelated = publish("Unrelated", ["Z", "Q"])
    observe("Live", 1, "X")
    observe("Live", 2, "A")
    latest = observe("Live", 3, "B")["continuations"]
    assert latest["total"] == 3 and latest["as_of_position"] == 3
    options = latest["options"]
    assert [o["workflow_cue"] for o in options] == [
        *sorted([pattern_c["workflow_cue"], pattern_e["workflow_cue"]]),
        pattern_d["workflow_cue"],
    ]
    assert [(o["first"], o["matched_steps"]) for o in options] == [
        (2, 2),
        (2, 2),
        (3, 1),
    ]
    assert {o["next_step"]["title"] for o in options[:2]} == {"C", "E"}
    assert {o["remaining_steps"] for o in options} == {1}
    assert (
        learner.observe(
            "different-check",
            1,
            "B",
            "A stricter check",
            "Observed",
            cue=learner.show("Live")["steps"][-1]["cues"][0][2:-2],
        )["continuations"]["total"]
        == 0
    )
    assert observe("Live", 1, "X")["continuations"] == latest
    with pytest.raises(AtlasError):
        learner.show("Live", limit=0)

    read = atlas.read
    reads = []

    def counted(event):
        reads.append(event["key"])
        return read(event)

    with monkeypatch.context() as patch:
        patch.setattr(atlas, "read", counted)
        assert (
            learner.show("Live", offset=1, limit=1)["continuations"]["options"]
            == options[1:2]
        )
    assert sum(key.startswith("PT-") for key in reads) == 1
    assert unrelated["route"] not in reads
    assert not any(key.startswith("ACT-") for key in reads)
    assert learner.show("Live", offset=8)["continuations"]["options"] == []
    next_c = next(
        o["next_step"]["cue"] for o in options if o["next_step"]["title"] == "C"
    )
    VersionGate(atlas).record(
        Cue(key=next_c, version=2, summary="Revised", body="Changed"),
        expected=1,
        evidence="Changed check",
    )
    assert {
        o["workflow_cue"] for o in learner.show("Live")["continuations"]["options"]
    } == {pattern_e["workflow_cue"], pattern_d["workflow_cue"]}
    observe("Live", 4, "E")
    assert learner.show("Live")["continuations"]["total"] == 0
    assert learner.show("Fresh")["continuations"]["total"] == 0


def test_complete_repeated_prefix_is_not_restarted(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learner = Learning(atlas)
    for i in (1, 2):
        learner.observe("base", i, "Check", "Checked", "Recorded", "Check sample")
    learner.publish("base", 2, "Check twice", "Repeated")
    first = learner.observe("live", 1, "Check", "Checked", "Recorded", "Check sample")
    assert first["continuations"]["options"][0]["remaining_steps"] == 1
    last = learner.observe("live", 2, "Check", "Checked", "Recorded", "Check sample")
    assert last["continuations"]["options"] == []


def test_method_reuse_review_and_reinforcement_keep_one_identity(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    check = "Units match the source"
    first = learn.observe(
        "table-1",
        1,
        "Check units",
        check,
        "Compared",
        "Compare the table and source units",
    )
    key = first["cue"]
    before = atlas.path("gate.log").read_bytes()
    similar = learn.observe(
        "table-2",
        1,
        "Check units",
        check,
        "Compared",
        "Look up and verify the column unit",
    )
    assert (
        similar["status"] == "review_existing"
        and similar["candidates"][0]["cue"] == key
    )
    differently_named = learn.observe(
        "table-2",
        1,
        "Validation pass",
        "Comparison recorded",
        "Compared",
        "Compare the source and table units first",
    )
    assert differently_named["candidates"][0]["cue"] == key
    assert atlas.path("gate.log").read_bytes() == before
    assert learn.show("table-2")["version"] == 0
    learn.observe("table-2", 1, "단위 대조", None, "대조 완료", cue=key)
    assert atlas.discover("ㄷㅇㄷㅈ", "cue")[0]["key"] == key
    assert atlas.documents()[key].version == 1
    before = len(atlas.events())
    improved = learn.reinforce(
        key,
        1,
        "Compare the column unit with the labeled source unit",
        "Verified on a second table",
    )
    assert improved == {"status": "reinforced", "version": 2, "cue": key}
    assert len(atlas.events()) == before + 1
    assert (
        learn.reinforce(key, 2, atlas.documents()[key].body, "Checked again")["status"]
        == "unchanged"
    )
    assert len(atlas.events()) == before + 1
    reused = learn.observe(
        "table-3", 1, "Verify units", check, "Compared", atlas.documents()[key].body
    )
    assert reused["cue"] == key and reused["status"] == "reused"
    assert [k for k in atlas.documents() if k.startswith("ACT-")] == [key]
    other = learn.observe(
        "other",
        1,
        "Check units",
        "Needs two approvals",
        "Verified",
        "Compare approvals",
        distinct=True,
    )
    assert other["cue"] != key
    with pytest.raises(AtlasError, match="version conflict"):
        learn.reinforce(key, 1, "Overwrite", "Reviewed")
    learn.reinforce(key, 2, "Final canonical instruction", "Verified")
    assert (
        learn.observe(
            "table-3",
            1,
            "Verify units",
            check,
            "Retry",
            "Compare the column unit with the labeled source unit",
        )["status"]
        == "already_recorded"
    )
    assert atlas.snapshot(history=True)


def test_stale_workflow_explains_and_reinforces_same_symbol(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)

    def step(w, pos, title):
        return learn.observe(
            w, pos, title, title + " done", "Checked", "Perform " + title, distinct=True
        )

    a = step("one", 1, "A")["cue"]
    b = step("one", 2, "B")["cue"]
    published = learn.publish("one", 2, "Document review", "Reviewed")
    wf = published["workflow_cue"]
    step("live", 1, "A")
    learn.reinforce(b, 1, "Improved B", "Checked")
    before = atlas.path("gate.log").read_bytes()
    page = learn.show("live")["continuations"]
    assert not page["options"] and page["review_total"] == 1
    (notice,) = page["review_required"]
    assert notice["workflow_cue"] == wf and notice["route_version"] == 1
    assert notice["changed_steps"] == [
        {
            "position": 2,
            "title": "B",
            "cue": b,
            "published_version": 1,
            "current_version": 2,
        }
    ]
    assert atlas.path("gate.log").read_bytes() == before
    learn.observe("two", 1, "First", None, "Checked", cue=a)
    learn.observe("two", 2, "Second", None, "Checked", cue=b)
    repaired = learn.publish("two", 2, "Document review", "Rechecked")
    assert repaired["workflow_cue"] == wf and repaired["status"] == "reinforced"
    assert atlas.documents()[published["route"]].version == 2
    result = learn.show("live")["continuations"]
    assert result["review_total"] == 0 and result["options"][0]["workflow_cue"] == wf
    learn.observe("three", 1, "A", None, "Checked", cue=a)
    repeat = learn.observe("three", 2, "B", None, "Checked", cue=b)
    assert repeat["suggestion"]["workflow_cue"] == wf
    step("two", 3, "C")
    count = len(atlas.events())
    related = learn.publish("two", 3, "Document review", "New validation")
    assert (
        related["status"] == "review_existing"
        and related["candidates"][0]["workflow_cue"] == wf
    )
    assert len(atlas.events()) == count
    changed = learn.publish(
        "two", 3, "Document review", "New validation", target=wf, expected_route=2
    )
    assert changed["workflow_cue"] == wf and changed["steps"] == 3
    assert len([k for k in atlas.documents() if k.startswith("WF-")]) == 1
    with pytest.raises(AtlasError, match="Route version"):
        learn.publish(
            "two", 3, "Document review", "Retry stale", target=wf, expected_route=2
        )
    assert atlas.snapshot(history=True)
