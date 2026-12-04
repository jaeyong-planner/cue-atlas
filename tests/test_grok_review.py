# SPDX-License-Identifier: MIT
import asyncio

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_adapters import cli, executable

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning


def test_previous_method_versions_request_review_and_retries_keep_pin(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    args = ("original", 1, "Counts", "Counts match", "Verified", "Compare counts")
    original = learn.observe(*args)
    cue = original["cue"]
    learn.reinforce(cue, 1, "Compare counts and units", "Reviewed")
    learn.reinforce(
        cue, 2, "Compare units and labels", "Reviewed", criterion="Labels match"
    )
    log = atlas.path("gate.log")
    before = log.read_bytes()
    current = Learning(Atlas(tmp_path))
    for instruction in ("Compare counts", "Compare counts and units"):
        for distinct in (True, False):
            reviewed = current.observe(
                "fresh",
                1,
                "Unrelated title",
                "Counts match",
                "Verified",
                instruction,
                distinct=distinct,
            )
            assert (
                reviewed["status"] == "review_existing"
                and reviewed["reason"] == "previous_method_revision"
            )
            assert reviewed["candidates"][0] == {
                "cue": cue,
                "title": "Counts",
                "version": 3,
                "criterion": "Labels match",
            }
    assert current.observe(*args)["status"] == "already_recorded"
    assert log.read_bytes() == before
    result = current.observe(
        "fresh",
        1,
        "Counts",
        None,
        "Reviewed current definition",
        cue=cue,
        review_revision=reviewed["review_revision"],
    )
    assert (
        result["status"] == "reused"
        and current.show("fresh")["steps"][0]["criterion"] == "Labels match"
    )
    assert atlas.documents()[result["trace"]].trace.versions == [3]
    assert atlas.documents()[original["trace"]].trace.versions == [1]
    assert len([k for k in atlas.documents() if k.startswith("ACT-")]) == 1
    atlas.snapshot(history=True)


def test_current_exact_match_has_priority_over_a_historical_owner(tmp_path):
    a = Atlas(tmp_path)
    a.init()
    l = Learning(a)
    old = l.observe("a", 1, "First", "Done", "Verified", "Compare")["cue"]
    other = l.observe(
        "b", 1, "Second", "Completed", "Verified", "Inspect", distinct=True
    )["cue"]
    l.reinforce(old, 1, "Revised", "Verified")
    l.reinforce(other, 1, "Compare", "Verified", criterion="Done")
    assert l.observe("c", 1, "Counts", "Done", "Verified", "Compare")["cue"] == other


def test_long_tail_alias_is_searchable_without_increasing_response_size(tmp_path):
    a = Atlas(tmp_path)
    a.init()
    l = Learning(a)
    key = l.observe("base", 1, "Original", "Done", "Verified", "Compare totals")["cue"]
    for i in range(39):
        l.observe(f"job-{i}", 1, f"Variant {i}", None, "Verified", cue=key)
    old = a.documents()
    for work, title in (
        ("ko", "정답 대조"),
        ("fr", "Sommes rapprochées"),
        ("again", "정답 대조"),
    ):
        l.observe(work, 1, title, None, "Verified", cue=key)
    assert "정답 대조" not in old.observed_labels[key]
    before = a.path("gate.log").read_bytes()
    for source in (a, Atlas(tmp_path)):
        for query, label in (
            ("정답 대조", "정답 대조"),
            ("ㅈㄷㄷㅈ", "정답 대조"),
            ("SR", "Sommes rapprochées"),
        ):
            (row,) = source.discover(query, "cue")
            assert row["key"] == key and row["matched_label"] == label
            assert len(row["labels"]) == 40 and row["label_total"] == 42
        assert source.discover("Original", "cue")[0]["key"] == key
        assert source.discover("", "cue")[0]["labels"] == row["labels"]
    expected = cli(tmp_path, "find", "SR", "--kind", "cue")

    async def exercise():
        params = StdioServerParameters(
            command=executable("cueatlas-mcp"), args=["--atlas", str(tmp_path)]
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            await client.initialize()
            result = await client.call_tool("search_cues", {"query": "SR"})
            assert not result.isError
            assert result.structuredContent["result"] == expected

    asyncio.run(exercise())
    assert a.path("gate.log").read_bytes() == before


def test_matching_current_revisions_cannot_silently_choose_original_id(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    first = learn.observe("one", 1, "One", "Done", "Verified", "Check count")["cue"]
    second = learn.observe(
        "two", 1, "Two", "Done", "Verified", "Inspect units", distinct=True
    )["cue"]
    learn.reinforce(second, 1, "Check count", "Rechecked")
    before = atlas.path("gate.log").read_bytes()
    review = Learning(Atlas(tmp_path)).observe(
        "new", 1, "Count", "Done", "Verified", "Check count"
    )
    assert review["status"] == "review_existing"
    assert [row["cue"] for row in review["candidates"]] == sorted([first, second])
    assert atlas.path("gate.log").read_bytes() == before
