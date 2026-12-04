# SPDX-License-Identifier: MIT
import asyncio
from concurrent.futures import ThreadPoolExecutor
from subprocess import CalledProcessError

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_adapters import cli, executable

from cueatlas.atlas import Atlas, AtlasError
from cueatlas.learning import Learning


def test_required_outcome_before_paging_and_after_legacy_upgrade(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for work, tag in (
        ("old", None),
        ("strict", "reject_file"),
        ("partial", "keep_rows"),
    ):
        first = learn.observe(work, 1, "Check", "Checked", "Observed", "Inspect input")
        learn.observe(work, 2, "Finish", "Done", "Observed", "Finish work", outcome=tag)
        pub = learn.publish(work, 2, work, "Checked", distinct=True)
        if tag is None:
            legacy = pub
    live = learn.observe(
        "live",
        1,
        "Check",
        None,
        "Observed",
        cue=first["cue"],
        required_outcome="missing",
    )
    assert (
        live["continuations"]["status"] == "no_match"
        and not live["continuations"]["options"]
    )
    page = learn.show("live")["continuations"]
    assert page["total"] == 3
    for tag in ("keep_rows", "reject_file"):
        page = learn.show("live", limit=1, required_outcome=tag)["continuations"]
        assert page["total"] == 1 and page["options"][0]["next_step"]["outcome"] == tag
        assert learn.show("live", 1, 1, tag)["continuations"]["status"] == "matched"
    updated = learn.publish(
        "partial", 2, "old", "Retested", target=legacy["workflow_cue"], expected_route=1
    )
    assert (
        updated["workflow_cue"] == legacy["workflow_cue"]
        and updated["status"] == "reinforced"
    )
    with pytest.raises(AtlasError, match="stale context revision"):
        learn.show("live", 1, 1, "keep_rows", expected_revision=page["revision"])
    atlas.snapshot(history=True)

    async def exercise():
        params = StdioServerParameters(
            command=executable("cueatlas-mcp"),
            args=["--atlas", str(tmp_path), "--allow-writes"],
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            await client.initialize()
            ans = await client.call_tool(
                "work_context",
                {"work": "live", "limit": 1, "required_outcome": "keep_rows"},
            )
            assert not ans.isError
            assert ans.structuredContent == cli(
                tmp_path,
                "work",
                "show",
                "live",
                "--limit",
                "1",
                "--required-outcome",
                "keep_rows",
            )
            obs = await client.call_tool(
                "observe_step",
                {
                    "work": "mcp",
                    "position": 1,
                    "title": "Check",
                    "cue": first["cue"],
                    "evidence": "Observed",
                    "required_outcome": "missing",
                },
            )
            assert obs.structuredContent["continuations"]["status"] == "no_match"

    asyncio.run(exercise())


def test_translation_review_paging_and_concurrent_confirmations(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for i in range(12):
        learn.observe(
            f"old-{i}",
            1,
            f"Example {i}",
            f"Code {i}",
            "Checked",
            f"Calculate {i}",
            distinct=True,
        )
    proposal = ("translation", 1, "정답 비교", "결과가 맞다", "확인", "결과 대조")
    before = atlas.path("gate.log").read_bytes()
    first = learn.observe(*proposal)
    rev = first["review_revision"]
    last = learn.observe(*proposal, candidate_offset=10, review_revision=rev)
    candidates = first["candidates"] + last["candidates"]
    assert (
        len(candidates) == first["total"] == len({x["cue"] for x in candidates}) == 12
    )
    assert before == atlas.path("gate.log").read_bytes()
    cue = last["candidates"][0]["cue"]

    def confirm(work):
        try:
            return cli(
                tmp_path,
                "work",
                "observe",
                work,
                "--position",
                "1",
                "--title",
                "정답 비교",
                "--cue",
                cue,
                "--evidence",
                "Checked",
                "--review-revision",
                str(rev),
            )
        except CalledProcessError as error:
            assert "stale review revision" in error.stderr
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(confirm, ("translation", "second")))
    (winner,) = [result for result in results if result]
    assert winner["status"] == "reused"
    assert confirm(winner["work"])["status"] == "already_recorded"
    assert atlas.discover("ㅈㄷㅂㄱ", "cue")[0]["key"] == cue
    with pytest.raises(AtlasError, match="stale review"):
        learn.observe("later", *proposal[1:], candidate_offset=10, review_revision=rev)
    foreign = ("french", 1, "Comparer", "Égalité", "Vérifié", "Rapprocher")
    review = learn.observe(*foreign, review_unmatched=True)
    assert review["total"] == 12
    assert (
        learn.observe(
            *foreign, distinct=True, review_revision=review["review_revision"]
        )["status"]
        == "created"
    )


def test_invalid_constraint_cannot_commit(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    with pytest.raises(ValueError):
        Learning(atlas).observe(
            "work",
            1,
            "Check",
            "Done",
            "Observed",
            "Compare",
            required_outcome="Bad Outcome",
        )
    assert not atlas.events()


def test_cached_ledger_keeps_pinned_views_and_reads_external_changes(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    key = learn.observe("w", 1, "Check", "Done", "Observed", "Check sample")["cue"]
    old = atlas.documents()
    assert old.version(key) == 1
    Learning(Atlas(tmp_path)).reinforce(key, 1, "A better check", "Reviewed")
    newer = atlas.documents()
    assert old[key].version == 1 and newer[key].version == 2
    learn.reinforce(key, 2, "Check again", "Reviewed")
    assert newer.version(key) == 2 and atlas.documents().version(key) == 3
    atlas.revision(key, 3).write_bytes(b"damaged test fixture")
    with pytest.raises(AtlasError, match="digest mismatch"):
        atlas.documents()[key]


def test_external_writer_invalidates_warm_paged_context(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    start = learn.observe("seed", 1, "Check", "Done", "Observed", "Check input")["cue"]
    end = learn.observe(
        "seed",
        2,
        "Finish",
        "Recorded",
        "Observed",
        "Report counts",
        outcome="keep_rows",
    )["cue"]
    learn.publish("seed", 2, "Preserve", "Reviewed")
    learn.observe("live", 1, "Check", None, "Observed", cue=start)
    page = learn.show("live", limit=1, required_outcome="keep_rows")["continuations"]
    assert page["total"] == 1
    cli(
        tmp_path,
        "work",
        "reinforce",
        end,
        "--expected",
        "1",
        "--instruction",
        "Report counts and rejected lines",
        "--evidence",
        "Reviewed",
    )
    with pytest.raises(AtlasError, match="stale context revision"):
        learn.show("live", 1, 1, "keep_rows", page["revision"])
    new = learn.show("live", required_outcome="keep_rows")["continuations"]
    assert new["revision"] > page["revision"] and new["options"] == []
    assert new["status"] == "no_match" and new["review_total"] == 1
