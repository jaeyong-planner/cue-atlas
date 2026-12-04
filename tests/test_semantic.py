# SPDX-License-Identifier: MIT
import json
from io import BytesIO
from unittest.mock import MagicMock

import pytest

from cueatlas.atlas import Atlas, AtlasError
from cueatlas.learning import Learning
from cueatlas.model import DecisionEffect
from cueatlas.semantic import SemanticResponseError, choose_local, grouped_workflows


def ledger(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    return atlas


def test_decision_effect_uses_existing_versioned_method_and_expires_on_change(tmp_path):
    learn = Learning(ledger(tmp_path))
    cue = learn.observe("one", 1, "Save", "Saved", "Test", "Store intact")["cue"]
    rule = {"description": "Store intact", "alternatives": ["change_then_save"]}
    with pytest.raises(AtlasError, match="receipt"):
        learn.reinforce(cue, 1, "Store intact", "Test", decision_effect=rule)
    proof = {"suite": "store-v1", "results": {"a": "same", "b": "same"}}
    assert (
        learn.reinforce(
            cue, 1, "Store intact", "Test", behavior=proof, decision_effect=rule
        )["version"]
        == 2
    )
    assert (
        learn.reinforce(
            cue, 2, "Store intact", "Test", behavior=proof, decision_effect=rule
        )["status"]
        == "unchanged"
    )
    assert (
        Atlas(tmp_path).documents()[cue].decision_effect.description == "Store intact"
    )
    learn.reinforce(cue, 2, "Store and verify", "Test", behavior=proof)
    assert Atlas(tmp_path).documents()[cue].decision_effect is None


def test_contrasting_label_abstains_until_a_matching_workflow_exists(monkeypatch):
    connection = MagicMock()
    monkeypatch.setattr(
        "cueatlas.semantic.http.client.HTTPConnection", lambda *args, **kw: connection
    )
    methods = {
        "1": {
            "outcome": "keep_valid",
            "instruction": "Import valid rows",
            "criterion": "No invalid rows",
            "effect": DecisionEffect(
                description="Drop invalid rows", alternatives=["repair_rows"]
            ),
        }
    }

    def call(answer, **overrides):
        response = connection.getresponse.return_value.__enter__.return_value
        response.status = 200
        payload = {
            "message": {"content": json.dumps(answer)},
            "prompt_eval_count": 17,
            "eval_count": 3,
            **overrides,
        }
        response.read = BytesIO(json.dumps(payload).encode()).read
        return choose_local("새 요청", methods, "test")

    assert call({"intent": "repair and import", "pick": 0}) == (
        None,
        {"input": 17, "output": 3},
    )
    assert call({"intent": "#UNDECIDED", "pick": 1})[0] is None
    assert call({"intent": " #undecided! ", "pick": 1})[0] is None
    assert call({"intent": "open", "pick": 1})[0] == "1"

    def prompt():
        body = json.loads(connection.request.call_args.args[2])
        assert body["messages"][1] == {"role": "user", "content": "새 요청"}
        return body["messages"][0]["content"]

    assert "repair rows" in prompt()
    methods["repair-method"] = {
        "outcome": "repair_rows",
        "instruction": "Correct invalid inputs",
        "criterion": "All repaired",
    }
    assert call({"intent": "correct bad rows", "pick": 2})[0] == "repair-method"
    assert "repair rows" not in prompt()
    for bad_pick in ("1", True, -1, 3):
        with pytest.raises(
            SemanticResponseError, match="invalid local semantic decision"
        ) as error:
            call({"intent": "read", "pick": bad_pick})
        assert error.value.usage == {"input": 17, "output": 3}
    for invalid in ({"message": {}}, {"eval_count": None}, {"prompt_eval_count": True}):
        with pytest.raises(ValueError):
            call({"intent": "read", "pick": 1}, **invalid)
    with pytest.raises(ValueError):
        call({"intent": "", "pick": 1})

    methods["1"]["effect"] = DecisionEffect(
        description="Correct invalid inputs / All repaired"
    )
    assert call({"intent": "correct bad rows", "pick": 1})[0] is None
    assert call({"intent": "correct bad rows", "pick": 2})[0] is None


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


def test_no_continuation_does_not_restart_or_invoke_model(tmp_path):
    learn = Learning(ledger(tmp_path))
    learn.observe("done", 1, "Check", "Valid", "Observed", "Inspect input")
    learn.publish("done", 1, "Inspect", "Checked")

    def unexpected(*args):
        pytest.fail("completed trace must not run cold discovery")

    assert learn.request_handoff("done", "Inspect another input", unexpected) == {
        "status": "no_match"
    }


def test_checked_effect_cannot_certify_a_different_criterion(tmp_path):
    learn = Learning(ledger(tmp_path))
    proof = {"suite": "keep-v1", "results": {"a": "kept", "b": "omitted"}}
    cue = learn.observe(
        "src",
        1,
        "Store",
        "Original criterion",
        "Witness",
        "Store passing rows",
        behavior=proof,
    )["cue"]
    learn.reinforce(
        cue,
        1,
        "Store passing rows",
        "Checked",
        behavior=proof,
        decision_effect={"description": "Checked short effect"},
    )
    revision = learn.atlas.documents().revision
    result = learn.observe(
        "recheck", 1, "Store", "Narrower criterion", "Witness", cue=cue, behavior=proof
    )
    assert result["status"] == "review_existing"
    assert learn.atlas.documents().revision == revision
