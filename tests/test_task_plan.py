# SPDX-License-Identifier: MIT
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning
from cueatlas.model import DecisionEffect
from cueatlas.retrieval import decision_gate
from cueatlas.semantic import SemanticResponseError, choose_local
from cueatlas.task_plan import changed_target_starts, parallel_scopes, parts


@pytest.mark.parametrize(
    "text,count",
    [
        ("정상 행을 가져오고 메일을 보내줘.", 2),
        ("If one row is bad, reject the entire file.", 1),
        ('Show "check and approve". Then wait.', 2),
        ("Find item 3.14. Then copy it.", 2),
        ("Compare between A and B.", 1),
        ("Read A and then write B.", 2),
        ("Read A. Then also write B.", 2),
        ("Lis A. Puis ensuite écris B.", 2),
        ("A를 읽어. 그다음 이어서 B를 써.", 2),
        ("If a row is bad then reject the file.", 1),
        ("검수해。通知して。", 2),
        ("In ledger X reject it. In ledger Y reject it.", 2),
    ],
)
def test_lossless_boundaries(text, count):
    spans = parts(text)
    assert len(spans) == count
    assert "".join(text[s.start : s.end] for s in spans) == text


def test_per_task_gate():
    ranks = [("archive", 0.61), ("import", 0.50), ("discard", 0.25)]
    assert decision_gate("import", ranks, supported=True)[0] == "insufficient_margin"
    assert (
        decision_gate("archive", ranks, supported=False)[0]
        == "unsupported_or_unresolved"
    )
    assert decision_gate("notify", ranks, supported=True)[0] == "outside_top_k"
    assert decision_gate("discard", ranks, supported=True)[0] == "weak_evidence"


@pytest.mark.parametrize(
    "request_text, expected",
    [
        ("From list A select the oldest. From list B select the oldest.", True),
        ("목록 A에서 가장 오래된 걸 골라. 목록 B에서 가장 오래된 걸 골라.", True),
        ('In region "East" check stock. In region "West" check stock.', True),
        ("Dans le bac A trie les colis. Dans le bac B trie les colis.", True),
        ("From list A select the oldest. From list A select the oldest.", False),
        ("From list A select the oldest. From list B select the newest.", False),
        ("Wait for 10 minutes. Wait for 20 minutes.", False),
    ],
)
def test_explicit_scopes_require_the_same_action_and_distinct_identifiers(
    request_text, expected
):
    assert parallel_scopes(request_text, parts(request_text)) is expected


def test_parallel_tasks_keep_independent_decisions(monkeypatch):
    calls = []

    def classify(model, port, prompt, content, schema, max_output):
        calls.append(schema)
        answer = {"C": "lookup", "B": "?", "A": "lookup"}
        return {"message": {"content": json.dumps(answer)}}, {
            "input": 12,
            "output": 6,
        }

    monkeypatch.setattr("cueatlas.semantic._chat", classify)
    methods = {
        "1": {
            "instruction": "Lookup where authorized",
            "criterion": "Entry found",
            "outcome": "lookup",
        }
    }
    text = "In drawer A find the entry. In drawer B find the entry. In drawer C find the entry."
    plan, usage = choose_local(text, methods, "local")
    assert [key for key, _ in plan.groups] == ["1", None, "1"]
    assert [group[0] for _, group in plan.groups] == parts(text)
    assert len(calls) == 1 and calls[0]["required"] == ["A", "B", "C"]
    assert usage == {"input": 12, "output": 6}


@pytest.mark.parametrize(
    "proposal,ranking,rejection",
    [
        ("?", [("lookup", 0.8)], "unsupported_or_unresolved"),
        ("lookup", [("lookup", 0.06)], "weak_evidence"),
        ("lookup", [("contrast", 0.8)], "outside_top_k"),
    ],
)
def test_target_refusals_cannot_be_promoted(monkeypatch, proposal, ranking, rejection):
    def retrieve(*args):
        return (
            [ranking, [("lookup", 0.8)]],
            {"embedding_query_input": 4, "embedding_index_input": 2},
            "digest",
        )

    calls = []

    def classify(model, port, prompt, content, schema, limit):
        calls.append(content)
        if schema["type"] == "boolean":
            decision = True
        else:
            assert json.loads(content)["A"] == "In drawer A find it."
            assert ("lookup" in schema["properties"]["A"]["enum"]) == (
                ranking[0][0] == "lookup"
            )
            decision = {"B": "lookup", "A": proposal}
        return {"message": {"content": json.dumps(decision)}}, {
            "input": 10,
            "output": 2,
        }

    monkeypatch.setattr("cueatlas.semantic.retrieve", retrieve)
    monkeypatch.setattr("cueatlas.semantic._chat", classify)
    methods = {
        "1": {
            "outcome": "lookup",
            "instruction": "Look up eligible drawers",
            "criterion": "The target is eligible and the entry is found",
        }
    }
    plan, usage = choose_local(
        "In drawer A find it. In drawer B find it.",
        methods,
        "local",
        embedding_model="embed",
    )
    assert [key for key, _ in plan.groups] == [None, "1"]
    first, second = plan.retrieval["spans"]
    assert (first["proposed"], first["reason"], first["selected"]) == (
        proposal,
        rejection,
        None,
    )
    assert second["selected"] == "lookup"
    assert len(calls) == 1
    assert json.loads(calls[0]) == {
        "A": "In drawer A find it.",
        "B": "In drawer B find it.",
    }
    assert usage["input"] == 16 and usage["output"] == 2


@pytest.mark.parametrize("embedding_model", [None, "embed"])
def test_merged_proposal_cannot_speak_for_two_targets(monkeypatch, embedding_model):
    def retrieve(*args):
        return (
            [[("lookup", 0.9)]] * 2,
            {"embedding_query_input": 3, "embedding_index_input": 1},
            "v1",
        )

    def classify(model, port, prompt, content, schema, limit):
        decision = [{"end": 2, "op": "lookup"}]
        return {"message": {"content": json.dumps(decision)}}, {"input": 4, "output": 2}

    monkeypatch.setattr("cueatlas.semantic.retrieve", retrieve)
    monkeypatch.setattr("cueatlas.semantic._chat", classify)
    methods = {
        "1": {
            "outcome": "lookup",
            "instruction": "Look up entries in drawer B",
            "criterion": "Drawer B returned a result",
        }
    }
    with pytest.raises(
        SemanticResponseError, match="invalid named-target decisions"
    ) as exc:
        choose_local(
            "In drawer A find it. In drawer B find it.",
            methods,
            "local",
            embedding_model=embedding_model,
        )
    assert exc.value.usage["output"] == 2


def test_declared_counterexample_can_win_without_a_vector_slot(monkeypatch):
    effect = DecisionEffect(
        description="Select the largest priority score.",
        alternatives=["other_field"],
        contrast_descriptions={"other_field": "Select by another numeric field."},
    )
    methods = {
        "1": {
            "outcome": "urgent",
            "instruction": "Select the most urgent parcel.",
            "criterion": "Priority is maximal.",
            "effect": effect,
        }
    }

    def classify(model, port, prompt, content, schema, limit):
        negative = effect.contrast_descriptions["other_field"]
        assert negative in prompt and "?" in schema["properties"]["A"]["enum"]
        return {"message": {"content": json.dumps({"A": "?", "B": "?"})}}, {
            "input": 8,
            "output": 6,
        }

    monkeypatch.setattr("cueatlas.semantic._chat", classify)
    monkeypatch.setattr(
        "cueatlas.semantic.retrieve",
        lambda *args: (
            [[("urgent", 0.95)], [("urgent", 0.95)]],
            {"embedding_query_input": 4, "embedding_index_input": 1},
            "test",
        ),
    )
    plan, _ = choose_local(
        "In bin A take the biggest discount. In bin B take the biggest discount.",
        methods,
        "local",
        embedding_model="embed",
    )
    assert [key for key, _ in plan.groups] == [None, None]
    assert all(
        span["matched_definition"] == "Other or unclear"
        for span in plan.retrieval["spans"]
    )


def test_identical_contracts_with_different_labels_cannot_authorize_targets(
    monkeypatch,
):
    methods = {
        label: {
            "outcome": label,
            "instruction": "Find the entry.",
            "criterion": "Entry found.",
        }
        for label in ("first", "second")
    }

    def classify(model, port, prompt, content, schema, limit):
        assert all(field["enum"] == ["?"] for field in schema["properties"].values())
        return {"message": {"content": '{"A":"?","B":"?"}'}}, {"input": 8, "output": 4}

    monkeypatch.setattr("cueatlas.semantic._chat", classify)
    plan, _ = choose_local("In bin A find it. In bin B find it.", methods, "local")
    assert [key for key, _ in plan.groups] == [None, None]


@pytest.mark.parametrize("crosses", [True, False])
def test_compound_target_boundary_survives_grouping_and_refinement(
    monkeypatch, crosses
):
    request = "In tray A import rows and discard the rest. In tray B import rows and discard the rest."
    spans = parts(request)
    assert changed_target_starts(request, spans) == {2}
    repairs = []

    def classify(model, port, prompt, content, schema, limit):
        if schema["type"] == "boolean":
            assert "In tray B" not in json.loads(content)["last_phrase"]
            answer = True
        elif schema["items"]["type"] == "string":
            repairs.append(content)
            answer = ["import_rows"] * 4
        else:
            ends = [4] if crosses else [2, 4]
            answer = [{"end": end, "op": "import_rows"} for end in ends]
        return {"message": {"content": json.dumps(answer)}}, {"input": 8, "output": 4}

    def retrieve(port, model, clauses, documents, eligible):
        return (
            [[("import_rows", 0.9)] for _ in clauses],
            {"embedding_query_input": 4, "embedding_index_input": 1},
            "v1",
        )

    monkeypatch.setattr("cueatlas.semantic._chat", classify)
    monkeypatch.setattr("cueatlas.semantic.retrieve", retrieve)
    methods = {
        "1": {
            "outcome": "import_rows",
            "instruction": "Import passing rows.",
            "criterion": "Only valid rows entered.",
        }
    }
    plan, _ = choose_local(request, methods, "local", embedding_model="embed")
    assert plan.groups == (("1", tuple(spans[:2])), ("1", tuple(spans[2:])))
    assert len(repairs) == int(crosses)


def test_release_gate_checks_the_child_cue_and_its_source(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "eval"))
    from handoff_gate import scores
    from task_evidence import handoff_gold

    request = "Import. Notify."
    dataset = {
        "cases": [["p", "batch", request, None]],
        "task_labels": {"1": ["import", None]},
        "task_boundaries": {"1": ["Notify"]},
    }
    gold = handoff_gold(dataset, 1, request, None)
    row = {
        "case": 1,
        "project": "p",
        "expected": None,
        "exact": True,
        "selected": None,
        "status": "no_match",
        "input": 8,
        "output": 2,
    }
    result = tmp_path / "result.json"
    for proposed in (
        gold,
        [gold[0], {**gold[1], "selected": "import", "status": "ready"}],
        [{**gold[0], "span": [0, len(request)]}],
        [],
    ):
        row["tasks"] = proposed
        result.write_text(
            json.dumps({"fixture": "cases", "model": "test", "rows": [row]})
        )
        assert scores(result, dataset)[3] == int(proposed == gold)


@pytest.mark.parametrize("catalog_size", [2, 4])
def test_one_call_preserves_every_source_and_gates_each_part(
    monkeypatch, tmp_path, catalog_size
):
    http = MagicMock()
    monkeypatch.setattr(
        "cueatlas.semantic.http.client.HTTPConnection", lambda *args, **kw: http
    )

    def retrieve(port, model, clauses, documents, supported):
        if len(clauses) == 1:
            return (
                [[("import_rows", 0.8)]],
                {"embedding_index_input": 0, "embedding_query_input": 6},
                "digest",
            )
        return (
            [[("import_rows", 0.8)], [("archive", 0.7)]],
            {"embedding_index_input": 4, "embedding_query_input": 5},
            "digest",
        )

    monkeypatch.setattr("cueatlas.semantic.retrieve", retrieve)
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for name, body in (
        ("import_rows", "Import rows"),
        ("archive", "Archive manifest"),
        ("release", "Release manifest"),
        ("review", "Review manifest"),
    )[:catalog_size]:
        learn.observe(name, 1, name, name, "test", body, outcome=name, distinct=True)
        learn.publish(name, 1, name, "test", distinct=True)

    def decide(request, methods):
        return choose_local(request, methods, "chat", embedding_model="embed")

    request = "Import only valid records. Email the result."

    def respond(groups):
        resp = http.getresponse.return_value.__enter__.return_value
        resp.status = 200
        resp.read = lambda: json.dumps(
            {
                "message": {"content": json.dumps(groups)},
                "prompt_eval_count": 10,
                "eval_count": 3,
            }
        ).encode()

    revision = atlas.documents().revision
    respond([{"end": 1, "op": "import_rows"}, {"end": 2, "op": "?"}])
    card = learn.request_handoff("new", request, decide)
    assert card["status"] == "no_match"
    assert [t["status"] for t in card["tasks"]] == ["ready", "no_match"]
    assert card["usage"] == {
        "input": 19,
        "output": 3,
        "llm_input": 10,
        "embedding_index_input": 4,
        "embedding_query_input": 5,
    }
    assert card["retrieval"]["spans"][1]["reason"] == "unsupported_or_unresolved"
    assert "cue" not in card and atlas.documents().revision == revision
    respond([{"end": 1, "op": "import_rows"}])
    with pytest.raises(SemanticResponseError, match="incomplete"):
        learn.request_handoff("new", request, decide)

    calls = []

    def disputed(model, port, prompt, content, schema, max_output):
        calls.append(schema["type"])
        answer = (
            [{"end": 2, "op": "import_rows"}]
            if schema["type"] == "array"
            else "Email" not in content
        )
        return {"message": {"content": json.dumps(answer)}}, {"input": 10, "output": 3}

    monkeypatch.setattr("cueatlas.semantic._chat", disputed)
    for text, status in (
        (request, "no_match"),
        ("Import valid records. Leave out the rest.", "ready"),
    ):
        card = learn.request_handoff("new", text, decide)
        assert card["status"] == status
        assert card["usage"] == {
            "input": 35,
            "output": 6,
            "llm_input": 20,
            "embedding_index_input": 4,
            "embedding_query_input": 11,
        }
        assert card["retrieval"]["spans"][1]["same_task"] == (status == "ready")
    assert calls == ["array", "boolean", "array", "boolean"]

    # An incomplete plan is retried once as independent labels. Both calls
    # count even when the missing phrase turns out to be unsupported.
    answers = iter(([{"end": 1, "op": "import_rows"}], ["import_rows", "?"]))
    monkeypatch.setattr(
        "cueatlas.semantic._chat",
        lambda *args: (
            {"message": {"content": json.dumps(next(answers))}},
            {"input": 10, "output": 3},
        ),
    )
    repaired = learn.request_handoff("new", request, decide)
    assert [task["status"] for task in repaired["tasks"]] == ["ready", "no_match"]
    assert repaired["usage"]["llm_input"] == 20
    assert repaired["usage"]["output"] == 6

    independent_calls = []

    def independent(model, port, prompt, content, schema, max_output):
        independent_calls.append(content)
        answer = "import_rows" if content == "Import the valid rows." else "?"
        return {"message": {"content": json.dumps(answer)}}, {"input": 10, "output": 3}

    monkeypatch.setattr("cueatlas.semantic._chat", independent)
    card = learn.request_handoff(
        "new", "Import the valid rows. Then also print a receipt.", decide
    )
    assert [task["status"] for task in card["tasks"]] == ["ready", "no_match"]
    assert independent_calls == ["Import the valid rows.", "Then also print a receipt."]


def test_index_reuse_and_rerank_before_truncation(monkeypatch):
    from cueatlas import retrieval

    digest = ["v1"]
    monkeypatch.setattr(
        retrieval,
        "local_json",
        lambda *a: {"models": [{"name": "fixture:v", "digest": digest[0]}]},
    )
    points = {
        "ask": [1.0, 0.0],
        "strong": [1.0, 0.0],
        "wrong": [0.0, 1.0],
        "close": [0.8, 0.6],
    }
    calls = []

    def embed(port, model, texts):
        calls.append(tuple(texts))
        return [points[text] for text in texts], len(texts)

    monkeypatch.setattr(retrieval, "embed", embed)
    docs = {f"wrong_{i}": ("strong", "wrong") for i in range(6)}
    docs["right_result"] = ("close", "strong")
    for n in range(2):
        ranks, usage, _ = retrieval.retrieve(
            11434, "fixture:v", ["ask"], docs, set(docs)
        )
        assert ranks[0][0][0] == "right_result"
        assert usage["embedding_index_input"] == (3 if n == 0 else 0)
        assert usage["embedding_query_input"] == 1
    digest[0] = "v2"
    assert (
        retrieval.retrieve(11434, "fixture:v", ["ask"], docs, set(docs))[1][
            "embedding_index_input"
        ]
        == 3
    )
    assert calls.count(("ask",)) == 3


def test_ranked_catalog_can_consider_workflows_beyond_fifty(tmp_path):
    atlas = Atlas(tmp_path)
    atlas.init()
    learn = Learning(atlas)
    for i in range(51):
        work = f"service-{i}"
        learn.observe(
            work, 1, work, f"Goal {i}", "Witness", f"Perform {i}", distinct=True
        )
        learn.publish(work, 1, work, "Verified", distinct=True)

    def decide(request, methods):
        assert len(methods) == 51
        return next(iter(methods)), {"input": 2, "output": 1}

    assert learn.request_handoff("new", "A job", decide)["reason"] == "candidate_limit"
    assert (
        learn.request_handoff("new", "A job", decide, ranked=True)["status"] == "ready"
    )


def test_contrasts_do_not_displace_verified_cues(monkeypatch):
    from cueatlas import retrieval

    monkeypatch.setattr(
        retrieval,
        "local_json",
        lambda *a: {"models": [{"name": "fixture:separate", "digest": "z"}]},
    )

    def embed(port, model, texts):
        return [
            [1.0, 0.0] if t.startswith("contrast") else [0.8, 0.6] for t in texts
        ], len(texts)

    monkeypatch.setattr(retrieval, "embed", embed)
    supported = {"one", "two", "three", "four"}
    docs = {
        x: (x, x)
        for x in (*supported, "contrast1", "contrast2", "contrast3", "contrast4")
    }
    ranks, _, _ = retrieval.retrieve(
        11434, "fixture:separate", ["contrast-query"], docs, supported
    )
    assert sum(k in supported for k, _ in ranks[0]) == 3
    assert sum(k not in supported for k, _ in ranks[0]) == 2
