# SPDX-License-Identifier: MIT
"""Loopback vector retrieval and contract reranking for individual request spans."""

import http.client
import json
import math
import re
from collections import OrderedDict
from threading import Lock

# Only the checked catalog is cached. Never cache a user's request.
_cache = OrderedDict()
_lock = Lock()
TOP_K = 3
MIN_SCORE = 0.30
JUDGE_WEIGHT = 0.10
MIN_MARGIN = 0.02


def local_json(port, path, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    try:
        conn.request(
            "GET" if payload is None else "POST",
            path,
            None if payload is None else json.dumps(payload).encode(),
            {"Content-Type": "application/json"},
        )
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError(
                    f"local embedding service returned HTTP {response.status}"
                )
            return json.load(response)
    finally:
        conn.close()


def embed(port, model, texts):
    result = local_json(
        port, "/api/embed", {"model": model, "input": texts, "truncate": False}
    )
    count = result.get("prompt_eval_count")
    vectors = result.get("embeddings")
    if (
        type(count) is not int
        or count < 0
        or not isinstance(vectors, list)
        or len(vectors) != len(texts)
    ):
        raise ValueError("invalid local embedding response")
    normalized = []
    for vector in vectors:
        if (
            not isinstance(vector, list)
            or not vector
            or not all(type(x) in (int, float) and math.isfinite(x) for x in vector)
        ):
            raise ValueError("invalid embedding vector")
        norm = math.sqrt(math.fsum(x * x for x in vector))
        if not norm or not math.isfinite(norm):
            raise ValueError("invalid embedding norm")
        normalized.append(tuple(x / norm for x in vector))
    return normalized, count


def retrieve(port, model, clauses, documents, supported):
    """Retrieve by operation, rerank against its checked completion criterion.

    Documents maps a menu label to (operation, criterion). Negative examples are
    indexed in the same space and can compete with a supported method.
    """
    resolved = model if ":" in model else model + ":latest"
    versions = local_json(port, "/api/tags")["models"]
    digest = next((row["digest"] for row in versions if row["name"] == resolved), None)
    if not digest:
        raise ValueError("configured embedding model is not installed locally")
    texts = tuple(dict.fromkeys(text for pair in documents.values() for text in pair))
    index_key = port, resolved, digest, texts
    index_tokens = 0
    with _lock:
        index = _cache.get(index_key)
        if index is None:
            index = {}
            for start in range(0, len(texts), 64):
                chunk = texts[start : start + 64]
                vectors, tokens = embed(port, resolved, list(chunk))
                index.update(zip(chunk, vectors, strict=True))
                index_tokens += tokens
            _cache[index_key] = index
            if len(_cache) > 16:
                _cache.popitem(last=False)
        else:
            _cache.move_to_end(index_key)
    queries, query_tokens = embed(port, resolved, clauses)

    def cosine(query, text):
        return math.fsum(a * b for a, b in zip(query, index[text], strict=True))

    rankings = []
    for position, query in enumerate(queries):
        # References such as "the rest" borrow the preceding phrase’s subject.
        # Other clauses keep their own query vector, including additional duties.
        fragment = clauses[position].casefold()
        if position and re.search(
            r"\b(?:the rest|the remaining ones|el resto|le reste|o resto|den rest)\b|나머지",
            fragment,
        ):
            previous = queries[position - 1]
            combined = [
                0.75 * a + 0.25 * b for a, b in zip(query, previous, strict=True)
            ]
            norm = math.sqrt(math.fsum(x * x for x in combined))
            query = tuple(x / norm for x in combined)

        shortlist = []
        # A counterexample is a veto candidate; it never displaces an executable Cue.
        for executable, k in ((True, TOP_K), (False, 2)):
            initial = sorted(
                (
                    (label, cosine(query, action))
                    for label, (action, _) in documents.items()
                    if (label in supported) == executable
                ),
                key=lambda x: (-x[1], x[0]),
            )[: 2 * k]
            ranked = [
                (label, 0.65 * similarity + 0.35 * cosine(query, documents[label][1]))
                for label, similarity in initial
            ]
            ranked.sort(key=lambda x: (-x[1], x[0]))
            shortlist.extend(ranked[:k])
        rankings.append(sorted(shortlist, key=lambda x: (-x[1], x[0])))
    return (
        rankings,
        {"embedding_query_input": query_tokens, "embedding_index_input": index_tokens},
        digest,
    )


def decision_gate(label, ranking, *, supported):
    """Scores are ranking signals, not calibrated probabilities."""
    if not supported:
        return "unsupported_or_unresolved", None
    scores = dict(ranking)
    if label not in scores:
        return "outside_top_k", None
    score = scores[label]
    rival = max((v for k, v in ranking if k != label), default=-1.0)
    margin = score + JUDGE_WEIGHT - rival
    if score < MIN_SCORE:
        return "weak_evidence", margin
    if margin < MIN_MARGIN:
        return "insufficient_margin", margin
    return "accepted", margin
