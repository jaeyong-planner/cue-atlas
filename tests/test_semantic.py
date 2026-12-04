# SPDX-License-Identifier: MIT
import pytest

from cueatlas.atlas import Atlas, AtlasError
from cueatlas.learning import Learning
from cueatlas.semantic import grouped_workflows


def ledger(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    return atlas


def test_grouped_catalog_retains_order_and_every_action_and_criterion():
    methods = {
        "1": {"steps": [("read", "valid"), ("pick", "earliest")]},
        "2": {"steps": [("read", "valid"), ("pick", "latest")]},
        "3": {"steps": [("read", "audited"), ("pick", "earliest")]},
        "4": {"steps": [("inspect", "confirmed")]},
    }
    names = {"old": "1", "new": "2", "other": "3", "inspect": "4"}
    groups = grouped_workflows(names, methods)
    restored = {
        label: [*group["shared_steps"], last]
        for group in groups
        for label, last in group["final_steps"].items()
    }
    assert restored == {label: methods[key]["steps"] for label, key in names.items()}
    assert len(groups) == 3


def test_guard_checks_behavior_before_trace_alias_or_publication(tmp_path):
    atlas = ledger(tmp_path)
    learn = Learning(atlas, require_behavior=True)
    proof = {"suite": "queue-2", "results": {"left": "a", "right": "b"}}
    reverse = {"suite": "queue-2", "results": {"left": "b", "right": "a"}}

    def observe(work, receipt=None, **kw):
        return learn.observe(
            work,
            1,
            "Observed",
            kw.pop("criterion", None),
            "Witness",
            behavior=receipt,
            **kw,
        )

    first = observe(
        "source",
        proof,
        instruction="Select earlier",
        criterion="Earliest",
        outcome="oldest",
    )["cue"]
    later = observe(
        "other", reverse, instruction="Select later", criterion="Latest", distinct=True
    )["cue"]
    revision = atlas.documents().revision
    assert (
        observe("new", proof, cue=first, outcome="newest")["reason"]
        == "behavior_unverified"
    )
    for bad in (None, reverse, {"suite": "different", "results": proof["results"]}):
        denied = observe(
            "new", bad, cue=first, finish_routine=True, routine_label="new alias"
        )
        assert denied["status"] == "review_existing"
    assert (
        observe("new", proof, cue=first, criterion="Latest")["status"]
        == "review_existing"
    )
    assert observe("new", proof, cue=later)["candidates"] == [first]
    assert atlas.documents().revision == revision
    reordered = {"suite": "queue-2", "results": {"right": "b", "left": "a"}}
    assert observe("new", reordered, cue=first)["cue"] == first
    assert observe("new", proof, cue=first)["status"] == "already_recorded"
    with pytest.raises(AtlasError):
        learn.reinforce(first, 1, "Changed", "Witness", behavior=reverse)
    collision = observe(
        "ambiguous",
        proof,
        instruction="Another method",
        criterion="Different contract",
        distinct=True,
    )
    assert collision["reason"] == "behavior_already_registered"
    assert collision["candidates"] == [first]


def test_legacy_requires_explicit_calibration_and_current_pins(tmp_path):
    atlas = ledger(tmp_path)
    old = Learning(atlas)
    guarded = Learning(atlas, require_behavior=True)
    step = old.observe("old", 1, "Check", "Valid", "Seen", "Inspect")["cue"]
    proof = {"suite": "inspection-v1", "results": {"good": "pass", "bad": "fail"}}
    assert (
        guarded.observe("new", 1, "Check", None, "Test", cue=step, behavior=proof)[
            "status"
        ]
        == "review_existing"
    )
    assert guarded.publish("old", 1, "Check", "Test")["reason"] == "unverified_method"
    assert guarded.reinforce(step, 1, "Inspect", "Test", behavior=proof)["version"] == 2
    assert (
        guarded.observe("new", 1, "확인", None, "Test", cue=step, behavior=proof)["cue"]
        == step
    )
    assert guarded.publish("old", 1, "Check", "Test")["reason"] == "unverified_method"


def test_request_from_empty_project_returns_first_step_and_never_records_guesses(
    tmp_path,
):
    atlas = ledger(tmp_path)
    learn = Learning(atlas)
    for goal in ("accept", "decline"):
        first = learn.observe(goal, 1, "Inspect", "Valid", "Seen", "Inspect rows")
        last = learn.observe(
            goal, 2, goal, goal, "Seen", goal, distinct=True, outcome=goal
        )
        workflow = learn.publish(goal, 2, goal, "Checked", distinct=True)

    def choose(text, menu):
        assert text == "새로운 문장"
        return next(k for k, v in menu.items() if v.get("outcome") == "decline"), {
            "input": 20,
            "output": 2,
        }

    rev = atlas.documents().revision
    start = learn.request_handoff("new", "새로운 문장", choose)
    assert (start["workflow"], start["cue"]) == (workflow["workflow_cue"], first["cue"])
    assert atlas.documents().revision == rev
    learn.observe("new", 1, "Inspect", "Valid", "Seen", "Inspect rows")
    assert learn.request_handoff("new", "새로운 문장", choose)["cue"] == last["cue"]

    def racing(text, menu):
        key, usage = choose(text, menu)
        learn.reinforce(last["cue"], 1, "Changed", "Seen")
        return key, usage

    assert (
        learn.request_handoff("new", "새로운 문장", racing)["reason"]
        == "revision_changed"
    )
