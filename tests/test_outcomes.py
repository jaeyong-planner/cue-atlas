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
        learn.observe(
            work,
            2,
            "Finish",
            "Done",
            "Observed",
            "Finish work",
            distinct=True,
            outcome=tag,
        )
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
    assert learn.show("live")["continuations"] == live["continuations"]
    learn.observe("explore", 1, "Check", None, "Observed", cue=first["cue"])
    undecided = learn.show("explore")["continuations"]
    assert undecided["status"] == "choose_outcome" and undecided["total"] == 0
    assert undecided["exploratory_total"] == 3 and undecided["outcome_choices"] == [
        "keep_rows",
        "reject_file",
    ]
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
            resumed = await client.call_tool("work_context", {"work": "mcp"})
            assert resumed.structuredContent == cli(tmp_path, "work", "show", "mcp")
            assert (
                resumed.structuredContent["continuations"]["required_outcome"]
                == "missing"
            )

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
    review = learn.observe(*foreign)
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
    assert newer.at_version(key, 1) == old[key]
    with pytest.raises(AtlasError, match="unknown document revision"):
        old.at_version(key, 2)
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
        distinct=True,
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


def test_pending_requirement_lifecycle_and_historical_retry(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    args = ("case", 1, "Inspect", "Done", "Verified", "Inspect data")
    first = learn.observe(*args, required_outcome="keep_rows")
    key = first["cue"]
    assert (
        Learning(Atlas(tmp_path)).show("case")["continuations"]["required_outcome"]
        == "keep_rows"
    )
    learn.observe("case", 2, "Log progress", None, "Logged", cue=key, outcome="logged")
    assert (
        learn.show("case", required_outcome="try_other")["continuations"][
            "required_outcome"
        ]
        == "try_other"
    )
    assert learn.show("case")["continuations"]["required_outcome"] == "keep_rows"
    next_stage = learn.observe(
        "case",
        3,
        "Confirmed",
        None,
        "Verified",
        cue=key,
        outcome="keep_rows",
        required_outcome="publish",
    )
    assert next_stage["continuations"]["required_outcome"] == "publish"
    prior = atlas.path("gate.log").read_bytes()
    retry = learn.observe(*args, required_outcome="keep_rows")
    assert (
        retry["status"] == "already_recorded"
        and retry["continuations"]["required_outcome"] == "publish"
    )
    with pytest.raises(AtlasError, match="another outcome requirement"):
        learn.observe(*args, required_outcome="reject_file")
    assert atlas.path("gate.log").read_bytes() == prior
    learn.observe("case", 4, "Published", None, "Verified", cue=key, outcome="publish")
    assert (
        "required_outcome"
        not in Learning(Atlas(tmp_path)).show("case")["continuations"]
    )


def test_one_known_option_does_not_decide_new_tasks_intent(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    first = learn.observe("atomic", 1, "Check", "Checked", "Observed", "Inspect values")
    learn.observe(
        "atomic",
        2,
        "Reject",
        "No partial output",
        "Observed",
        "Reject invalid input",
        distinct=True,
        outcome="reject_file",
    )
    learn.publish("atomic", 2, "Full validation", "Verified")
    result = learn.observe("unknown", 1, "Check", None, "Observed", cue=first["cue"])
    page = result["continuations"]
    assert page["status"] == "choose_outcome" and page["options"] == []
    assert page["outcome_choices"] == ["reject_file"] and page["exploratory_total"] == 1
    assert (
        learn.show("unknown", required_outcome="keep_rows")["continuations"]["status"]
        == "no_match"
    )


def test_latin_translation_review_default_and_alias_confirmation(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    original = learn.observe(
        "en",
        1,
        "Verify totals",
        "The two totals match",
        "Verified",
        "Compare both totals",
    )
    before = atlas.path("gate.log").read_bytes()
    proposal = learn.observe(
        "fr",
        1,
        "Comparer les sommes",
        "Les sommes concordent",
        "Vérifié",
        "Rapprocher les montants",
    )
    assert (
        proposal["status"] == "review_existing"
        and proposal["candidates"][0]["cue"] == original["cue"]
    )
    assert atlas.path("gate.log").read_bytes() == before
    confirmed = learn.observe(
        "fr",
        1,
        "Comparer les sommes",
        None,
        "Vérifié",
        cue=original["cue"],
        review_revision=proposal["review_revision"],
    )
    assert (
        confirmed["status"] == "reused"
        and atlas.discover("CLS", "cue")[0]["key"] == original["cue"]
    )
