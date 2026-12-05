# SPDX-License-Identifier: MIT
from cueatlas.atlas import Atlas
from cueatlas.learning import Learning


def test_recurring_subsequence_auto_saves_once_and_handoff_uses_current_pins(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for work in ("one", "two"):
        learn.observe(work, 1, work, "Set up " + work, "Observed", work, distinct=True)
        first = learn.observe(
            work, 2, "Check", "Valid", "Observed", "Inspect", distinct=True
        )
        result = learn.observe(
            work,
            3,
            "Archive",
            "Saved",
            "Observed",
            "Store it",
            distinct=True,
            finish_routine=True,
            compact_response=True,
        )
        assert "steps" not in result
        if work == "one":
            assert "pattern" not in result
    assert result["pattern"]["steps"] == 2
    assert result["pattern"]["status"] == "created"
    ledger = atlas.path("gate.log").read_bytes()
    retry = learn.observe(
        "two",
        3,
        "Archive",
        "Saved",
        "Observed",
        "Store it",
        finish_routine=True,
        compact_response=True,
    )
    assert retry["suggestion"]["workflow_cue"] == result["pattern"]["workflow_cue"]
    assert atlas.path("gate.log").read_bytes() == ledger
    live = learn.observe(
        "three", 1, "검사", "Valid", "Observed", "Inspect", compact_response=True
    )
    assert live["cue"] == first["cue"]
    ready = Learning(Atlas(tmp_path)).handoff("three")
    assert ready == live["handoff"]
    assert (ready["cue"], ready["instruction"], ready["criterion"]) == (
        result["cue"],
        "Store it",
        "Saved",
    )
    assert learn.handoff("three", "unseen") == {"status": "no_match"}
    learn.reinforce(result["cue"], 1, "Store and verify", "New evidence")
    assert learn.handoff("three") == {"status": "review_required"}


def test_conflicting_method_never_auto_publishes_on_name_match(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for work, method in (
        ("A", "Archive file"),
        ("B", "Archive file"),
        ("C", "Discard file"),
        ("D", "Discard file"),
    ):
        learn.observe(work, 1, "Read", "Valid", "Observed", "Read records")
        end = learn.observe(
            work,
            2,
            "Finish",
            method + " confirmed",
            "Observed",
            method,
            distinct=True,
            finish_routine=True,
        )
    assert end["pattern"]["status"] == "review_existing"
    assert len(atlas.documents().publication_pins) == 1


def test_verified_workflow_aliases_do_not_resolve_an_unseen_or_ambiguous_request(
    tmp_path,
):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for final, name, tag in [
        ("Save", "결과 보관", "save"),
        ("Return", "결과 보고", "report"),
    ]:
        for prefix in ["one", "two"]:
            work = prefix + tag
            learn.observe(work, 1, "Check", "Valid", "Verified", "Inspect")
            learn.observe(
                work,
                2,
                final,
                tag,
                "Verified",
                final,
                distinct=True,
                outcome=tag,
                finish_routine=True,
                routine_label=name,
            )
    learn.observe("fresh", 1, "Check", "Valid", "Verified", "Inspect")
    assert learn.handoff("fresh", workflow_query="결과 보관")["outcome"] == "save"
    assert (
        learn.handoff("fresh", workflow_query="ㄱㄱㅂㄱ")["status"] == "choose_workflow"
    )
    assert learn.handoff("fresh", "report", "결과 보관")["status"] == "no_match"
    assert (
        learn.handoff("fresh", workflow_query="not a verified name")["status"]
        == "no_match"
    )


def test_verified_alias_history_survives_display_limit_and_restart(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for work in ("first", "second"):
        learn.observe(work, 1, "Inspect", "Valid", "Checked", "Inspect input")
        end = learn.observe(
            work,
            2,
            "Save",
            "Stored",
            "Checked",
            "Save output",
            distinct=True,
            finish_routine=True,
        )
    workflow = end["pattern"]["workflow_cue"]
    for i in range(42):
        learn.observe(
            "second",
            2,
            "Save",
            "Stored",
            "Checked",
            "Save output",
            finish_routine=True,
            routine_label=f"Confirmed request {i}",
        )
    learn.observe("next", 1, "Inspect", "Valid", "Checked", "Inspect input")
    reopened = Learning(Atlas(tmp_path))
    for i in (0, 40, 41):
        assert (
            reopened.handoff("next", workflow_query=f"Confirmed request {i}")[
                "workflow"
            ]
            == workflow
        )
    assert len(reopened.atlas.documents().publication_pins) == 1


def test_every_previewed_outcome_has_a_method_when_routes_span_pages(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for n in range(9):
        goal = f"result_{n}"
        work = f"record-{n}"
        learn.observe(work, 1, "Inspect", "Valid", "Checked", "Inspect input")
        learn.observe(work, 2, goal, goal, "Checked", goal, distinct=True, outcome=goal)
        learn.publish(work, 2, goal, "Verified sequence", distinct=True)
    learn.observe("next", 1, "Inspect", "Valid", "Checked", "Inspect input")
    menu = learn.handoff("next")
    assert menu["total"] == 9
    assert len(menu["choices"]) == 5
    assert {row["outcome"] for row in menu["methods"]} == set(menu["choices"])
    assert learn.handoff("next", "result_8")["outcome"] == "result_8"
