# SPDX-License-Identifier: MIT
import json
from io import BytesIO
from unittest.mock import MagicMock

import pytest

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning
from cueatlas.retrieval import decision_gate
from cueatlas.semantic import SemanticResponseError, choose_local
from cueatlas.task_plan import parts


@pytest.mark.parametrize(
    "text,count",
    [
        ("정상 행을 가져오고 메일을 보내줘.", 2),
        ("If one row is bad, reject the entire file.", 1),
        ('Show "check and approve". Then wait.', 2),
        ("Find item 3.14. Then copy it.", 2),
        ("Compare between A and B.", 1),
        ("Read A and then write B.", 2),
        ("검수해。通知して。", 2),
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


def test_one_call_preserves_every_source_and_gates_each_part(monkeypatch, tmp_path):
    http = MagicMock()
    monkeypatch.setattr(
        "cueatlas.semantic.http.client.HTTPConnection", lambda *args, **kw: http
    )

    def retrieve(port, model, clauses, documents, supported):
        assert len(clauses) == 2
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
    ):
        learn.observe(name, 1, name, name, "test", body, outcome=name, distinct=True)
        learn.publish(name, 1, name, "test", distinct=True)

    def decide(request, methods):
        return choose_local(request, methods, "chat", embedding_model="embed")

    request = "Import only valid records. Email the result."

    def respond(groups):
        resp = http.getresponse.return_value.__enter__.return_value
        resp.status = 200
        resp.read = BytesIO(
            json.dumps(
                {
                    "message": {"content": json.dumps(groups)},
                    "prompt_eval_count": 10,
                    "eval_count": 3,
                }
            ).encode()
        ).read

    revision = atlas.documents().revision
    respond([{"end": 2, "op": "import_rows"}])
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
    assert card["retrieval"]["spans"][1]["reason"] == "outside_top_k"
    assert "cue" not in card and atlas.documents().revision == revision
    respond([{"end": 1, "op": "import_rows"}])
    with pytest.raises(SemanticResponseError, match="incomplete"):
        learn.request_handoff("new", request, decide)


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
    docs = {"wrong_result": ("strong", "wrong"), "right_result": ("close", "strong")}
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
