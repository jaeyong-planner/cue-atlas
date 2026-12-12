# SPDX-License-Identifier: MIT
import asyncio
import json
import subprocess
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_adapters import executable

from cueatlas.atlas import Atlas, VersionGate
from cueatlas.model import Cue, Route, Step, Task
from cueatlas.runs import Runs
from cueatlas.sources import locate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "access"


def git(root, *args):
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@invalid.test",
            *args,
        ],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def source(tmp_path):
    repo = tmp_path / "sources"
    repo.mkdir()
    git(repo, "init", "--quiet")
    (repo / "policy.md").write_bytes((EXAMPLES / "policy.md").read_bytes())
    git(repo, "add", "policy.md")
    git(repo, "commit", "-qm", "Fixture")
    return repo


def configure(root, source):
    def cli(*args):
        cmd = [
            executable("cueatlas"),
            "--atlas",
            str(root),
            "--sources",
            str(source),
            *args,
        ]
        p = subprocess.run(cmd, capture_output=True, encoding="utf-8", check=True)
        return json.loads(p.stdout)

    cli("init")
    cli(
        "link",
        "ACCESS-RULE",
        "policy.md",
        "access-rule",
        "--summary",
        "Access policy",
        "--evidence",
        "Checked paragraph",
    )
    cli(
        "route",
        "add",
        "ACCESS-REVIEW",
        "--label",
        "권한 검토",
        "--label",
        "Access Review",
        "--label",
        "Revisión de acceso",
        "--label",
        "アクセス確認",
        "--summary",
        "Check permissions",
        "--from",
        str(EXAMPLES / "steps.json"),
        "--evidence",
        "Checked order",
    )
    return cli


def test_multilingual_search_collisions_and_old_format(tmp_path, source, monkeypatch):
    atlas = Atlas(tmp_path / "atlas")
    cli = configure(atlas.root, source)
    for q in [
        "권한 검토",
        "ㄱㅎㄱㅌ",
        "AR",
        "ar",
        "REVISIÓN DE ACCESO",
        "アクセス確認",
        "[[ACCESS-REVIEW]]",
    ]:
        rows = cli("find", q, "--kind", "route")
        assert [r["key"] for r in rows] == ["ACCESS-REVIEW"]
        assert rows[0]["sources"][0]["marker"] == "access-rule"
    save = VersionGate(atlas)
    save.record(
        Route(
            key="ASSET-REPORT",
            summary="Asset Report",
            steps=[Step(title="Count", cues=["[[ACCESS-RULE]]"])],
            version=1,
        ),
        evidence="Compared labels",
        expected=0,
    )
    assert {r["key"] for r in atlas.discover("AR", "route")} == {
        "ACCESS-REVIEW",
        "ASSET-REPORT",
    }
    with pytest.raises(ValueError, match="exact Route"):
        Runs(atlas, source).start("AR")
    with monkeypatch.context() as patch:
        patch.setattr(atlas, "read", lambda *args: pytest.fail("search opened a body"))
        assert len(atlas.discover("AR", "route")) == 2
    # A pre-0.2 ledger and document can still be opened and searched.
    import hashlib

    raw = b'---\n{"key":"OLD","summary":"Old cue","version":1,"kind":"cue"}\n---\nOld body'
    old = Atlas(tmp_path / "legacy")
    old.init()
    old.revision("OLD", 1).write_bytes(raw)
    old.path("gate.log").write_text(
        json.dumps(
            {
                "key": "OLD",
                "version": 1,
                "evidence": "Legacy",
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert old.discover("OC")[0]["key"] == "OLD"
    assert old.snapshot(history=True)["OLD"].body == "Old body"


def test_committed_section_moves_changes_and_disappears(tmp_path, source):
    cli = configure(tmp_path / "atlas", source)
    path = source / "policy.md"
    old = cli("source", "ACCESS-RULE")
    content = path.read_text("utf-8")
    path.write_text("Extra heading\n\n" + content, encoding="utf-8")
    git(source, "commit", "-qam", "Move paragraph")
    moved = cli("source", "ACCESS-RULE")
    assert moved["status"] == "current" and moved["line"] == old["line"] + 2
    path.write_text(content.replace("A guest", "Any guest"), encoding="utf-8")
    git(source, "commit", "-qam", "Change paragraph")
    assert cli("source", "ACCESS-RULE")["status"] == "changed"
    path.write_text("# Unrelated content", encoding="utf-8")
    git(source, "commit", "-qam", "Remove paragraph")
    assert cli("source", "ACCESS-RULE")["status"] == "unavailable"
    with pytest.raises(ValueError):
        locate(source, "../policy.md", "access-rule")


def test_cli_to_new_mcp_session(tmp_path, source):
    root = tmp_path / "atlas"
    cli = configure(root, source)
    cli(
        "task",
        "add",
        "TASK-42",
        "--origin",
        "MSG-17",
        "--label",
        "권한 검토",
        "--label",
        "Access Review",
        "--route",
        "ACCESS-REVIEW",
        "--summary",
        "Verify access",
        "--evidence",
        "Linked request",
    )
    run = cli("run", "start", "TASK-42")
    rid = run["id"]
    cli(
        "run",
        "pass",
        rid,
        "--expected",
        "0",
        "--evidence",
        "Implemented both decisions",
    )
    failed = cli(
        "run", "fail", rid, "--expected", "1", "--evidence", "Guest edit still accepted"
    )
    assert failed["step"] == 1 and failed["versions"] == {
        "TASK-42": 1,
        "ACCESS-REVIEW": 1,
        "ACCESS-RULE": 1,
    }

    async def separate_session(writable):
        args = ["--atlas", str(root), "--sources", str(source)]
        if writable:
            args.append("--allow-writes")
        params = StdioServerParameters(command=executable("cueatlas-mcp"), args=args)
        async with (
            stdio_client(params) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            for query in ("TASK-42", "MSG-17", "ㄱㅎㄱㅌ", "AR"):
                found = await session.call_tool("find_tasks", {"query": query})
                assert found.structuredContent["tasks"][0]["key"] == "TASK-42"
            plan = await session.call_tool(
                "assemble_task", {"key": "TASK-42", "limit": 1}
            )
            assert (
                plan.structuredContent["total"] == 2
                and len(plan.structuredContent["steps"]) == 1
            )
            found = await session.call_tool("list_runs", {})
            assert rid in found.content[0].text
            resumed = (
                await session.call_tool("resume_run", {"run_id": rid})
            ).structuredContent
            assert resumed["history"][-1]["evidence"] == "Guest edit still accepted"
            assert resumed["sources"]["ACCESS-RULE"]["status"] == "current"
            assert resumed["seq"] == 2 and resumed["step"] == 1
            params = {
                "run_id": rid,
                "expected": 2,
                "passed": True,
                "evidence": "Corrected both decisions",
            }
            checked = await session.call_tool("record_step", params)
            if not writable:
                assert checked.isError
                return
            assert checked.structuredContent["step"] == 2
            params.update(
                expected=3, evidence="Observed guest rejection and editor success"
            )
            assert (await session.call_tool("record_step", params)).structuredContent[
                "status"
            ] == "complete"

    asyncio.run(separate_session(False))
    asyncio.run(separate_session(True))
    assert cli("run", "show", rid)["seq"] == 4


def test_retry_limit_conflict_and_drift(tmp_path, source):
    root = tmp_path / "atlas"
    cli = configure(root, source)
    runs = Runs(Atlas(root), source)
    rid = runs.start("ACCESS-REVIEW")["id"]
    for n in (0, 2):
        runs.record(rid, n, "pass", "Implemented")
        runs.record(rid, n + 1, "fail", "Edit check failed")
    assert runs.show(rid)["status"] == "needs_owner"
    with pytest.raises(ValueError, match="not active"):
        runs.record(rid, 4, "pass", "Retesting")
    cli(
        "run",
        "retry",
        rid,
        "--expected",
        "4",
        "--evidence",
        "Owner authorized one retry cycle",
    )
    with pytest.raises(ValueError, match="conflict"):
        runs.record(rid, 4, "pass", "Old report")
    path = source / "policy.md"
    path.write_text(
        path.read_text("utf-8").replace("A guest", "Each guest"), encoding="utf-8"
    )
    git(source, "commit", "-qam", "Revised rule")
    assert runs.show(rid)["review_required"] == ["ACCESS-RULE"]
    with pytest.raises(ValueError, match="review"):
        runs.record(rid, 5, "pass", "Old evidence")
    cli(
        "link",
        "ACCESS-RULE",
        "policy.md",
        "access-rule",
        "--expected",
        "1",
        "--summary",
        "Updated rule",
        "--evidence",
        "Read revised paragraph",
    )
    assert runs.show(rid)["versions"]["ACCESS-RULE"] == 1
    assert runs.start("ACCESS-REVIEW")["versions"]["ACCESS-RULE"] == 2


def test_compose_prerequisites_choices_and_recommendations(tmp_path, source):
    cli = configure(tmp_path / "atlas", source)
    cli(
        "route",
        "add",
        "DECIDE",
        "--summary",
        "Choose review path",
        "--from",
        str(EXAMPLES / "choices.json"),
        "--evidence",
        "Checked branches",
    )

    def task(key, needs=(), route="ACCESS-REVIEW", expected=0):
        args = [item for dep in needs for item in ("--needs", dep)]
        cli(
            "task",
            "add",
            key,
            "--summary",
            "Example task",
            "--expected",
            str(expected),
            "--route",
            route,
            "--evidence",
            "Checked prerequisites",
            *args,
        )

    task("BASE")
    task("LEFT", ["BASE"])
    task("RIGHT", ["BASE"])
    task("FINISH", ["LEFT", "RIGHT"], "DECIDE")
    plan = cli("task", "assemble", "FINISH")
    assert plan["total"] == 9
    assert [s["task"] for s in plan["steps"]] == ["BASE"] * 2 + ["LEFT"] * 2 + [
        "RIGHT"
    ] * 2 + ["FINISH"] * 3
    with pytest.raises(subprocess.CalledProcessError):
        task("BASE", ["FINISH"], expected=1)
    runs = Runs(Atlas(tmp_path / "atlas"), source)
    state = runs.start("FINISH")

    def record(outcome, choice=None):
        nonlocal state
        state = runs.record(
            state["id"], state["seq"], outcome, "Checked fixture", choice
        )

    for _ in range(6):
        record("pass")
    assert state["step"] == 7 and state["recommendation"]["key"] == "STANDARD"
    with pytest.raises(ValueError, match="select"):
        record("pass")
    record("pass", "STANDARD")
    assert state["step"] == 9
    record("fail")
    assert state["step"] == 7 and state["recommendation"]["key"] == "DETAILED"
    record("pass", "DETAILED")
    assert state["step"] == 8
    record("pass")
    record("pass")
    assert state["status"] == "complete" and state["history_count"] == 11
    assert len(state["history"]) == 5
    history = runs.history(state["id"], 6, 1)
    assert history["events"][0]["choice"] == "STANDARD"


def test_mcp_offers_options_and_records_a_nondefault_choice(tmp_path, source):
    root = tmp_path / "atlas"
    cli = configure(root, source)
    cli(
        "route",
        "add",
        "PATHS",
        "--summary",
        "Choose review depth",
        "--from",
        str(EXAMPLES / "choices.json"),
        "--evidence",
        "Reviewed available paths",
    )
    cli(
        "task",
        "add",
        "TASK-99",
        "--summary",
        "Access review",
        "--route",
        "PATHS",
        "--origin",
        "MSG-99",
        "--evidence",
        "Registered request",
    )
    assert cli("guide", "MSG-99")["action"] == "start_run"
    run = cli("run", "start", "TASK-99")

    async def choose():
        params = StdioServerParameters(
            command=executable("cueatlas-mcp"),
            args=["--atlas", str(root), "--sources", str(source), "--allow-writes"],
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            retry = (
                await session.call_tool(
                    "task_context", {"query": "MSG-99", "budget": 0}
                )
            ).structuredContent
            assert retry["action"] == "increase_budget"
            guided = (
                await session.call_tool(
                    "task_context",
                    {"query": "MSG-99", "budget": retry["minimum_budget"]},
                )
            ).structuredContent
            assert guided["action"] == "record_step"
            view = guided["run"]
            assert view["recommendation"]["key"] == "STANDARD"
            assert {c["key"] for c in view["choices"]} == {"STANDARD", "DETAILED"}
            args = {
                "run_id": run["id"],
                "expected": 0,
                "passed": True,
                "evidence": "Requested an extra check",
            }
            assert (await session.call_tool("record_step", args)).isError
            updated = (
                await session.call_tool("record_step", {**args, "choice": "DETAILED"})
            ).structuredContent
            assert (
                updated["step"] == 2 and updated["history"][-1]["choice"] == "DETAILED"
            )

    asyncio.run(choose())


def test_exact_discovery_and_non_task_key_shadow(tmp_path, source):
    cli = configure(tmp_path / "atlas", source)
    cli(
        "add",
        "AR",
        "--summary",
        "Other kind",
        "--from",
        str(EXAMPLES / "policy.md"),
        "--evidence",
        "Registered",
    )

    def add(key, origin, label):
        cli(
            "task",
            "add",
            key,
            "--summary",
            "Work item",
            "--route",
            "ACCESS-REVIEW",
            "--origin",
            origin,
            "--label",
            label,
            "--evidence",
            "Checked request",
        )

    add("FIRST", "MSG-17", "Access Review")
    add("SECOND", "MSG-170", "Next item")
    assert cli("guide", "MSG-17")["key"] == "FIRST"
    assert cli("guide", "AR")["key"] == "FIRST"
    broad = [row["key"] for row in cli("find", "AR")]
    assert broad[0] == "AR" and "FIRST" in broad
    started = cli("run", "start", "FIRST")
    atlas_dir = tmp_path / "atlas"
    (atlas_dir / "runs" / "unrelated.json").write_text("{}", encoding="utf-8")
    retry = cli("guide", "FIRST", "--budget", "0")
    assert retry["action"] == "increase_budget" and retry["run_id"] == started["id"]
    assert (
        cli("guide", "FIRST", "--budget", str(retry["minimum_budget"]))["action"]
        == "record_step"
    )
    add("THIRD", "MSG-17", "Third")
    assert {r["key"] for r in cli("guide", "MSG-17")["candidates"]} == {
        "FIRST",
        "THIRD",
    }
    assert len(cli("find", "MSG-17", "--kind", "task")) == 3
    (atlas_dir / "runs" / (started["id"] + ".json")).write_text("{", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        Runs(Atlas(atlas_dir)).guide("FIRST")


def test_task_metadata_revisions_and_retired_run(tmp_path, source):
    cli = configure(tmp_path / "atlas", source)

    def put(key, expected, summary="Check roles", *options):
        return cli(
            "task",
            "add",
            key,
            "--expected",
            str(expected),
            "--summary",
            summary,
            "--route",
            "ACCESS-REVIEW",
            "--evidence",
            "Reviewed",
            *options,
        )

    put("PREP", 0)
    put(
        "WORK",
        0,
        "Check roles",
        "--origin",
        "MSG-1",
        "--needs",
        "PREP",
        "--label",
        "Permission audit",
    )
    old = cli("run", "start", "WORK")
    put("WORK", 1, "Check roles", "--label", "Updated audit")
    found = cli("find", "MSG-1", "--kind", "task")[0]
    assert found["needs"] == ["PREP"] and found["origins"] == ["MSG-1"]
    assert cli("guide", "MSG-1")["action"] == "record_step"
    assert cli("run", "show", old["id"])["versions"]["WORK"] == 1
    put("WORK", 2, "Revised criteria", "--clear-needs")
    found = cli("find", "MSG-1", "--kind", "task")[0]
    assert found["labels"] == ["Updated audit"] and found["needs"] == []
    assert cli("guide", "WORK")["action"] == "review_inputs"
    new = cli("run", "start", "WORK")
    assert cli("guide", "WORK")["action"] == "select_run"
    with pytest.raises(subprocess.CalledProcessError):
        cli(
            "run",
            "close",
            old["id"],
            "--expected",
            "5",
            "--evidence",
            "Incorrect sequence",
        )
    cli(
        "run",
        "close",
        old["id"],
        "--expected",
        "0",
        "--evidence",
        "Superseded after review",
    )
    assert cli("run", "history", old["id"])["events"][-1]["outcome"] == "close"
    assert cli("guide", "WORK")["run"]["id"] == new["id"]
    cli(
        "run",
        "close",
        new["id"],
        "--expected",
        "0",
        "--evidence",
        "Operator closed duplicate",
    )
    assert cli("guide", "WORK")["action"] == "start_run"
    put("WORK", 3, "Revised criteria", "--clear-labels", "--clear-origins")
    assert not cli("find", "MSG-1", "--kind", "task")


def test_record_uses_one_git_snapshot_for_same_file(tmp_path, source, monkeypatch):
    from cueatlas import sources

    policy = source / "policy.md"
    policy.write_text(
        policy.read_text("utf-8")
        + "\n<!-- cue:extra -->\nSecond role\n<!-- /cue:extra -->\n",
        "utf-8",
    )
    git(source, "commit", "-qam", "Add second source marker")
    root = tmp_path / "atlas"
    cli = configure(root, source)
    cli(
        "link",
        "SECOND",
        "policy.md",
        "extra",
        "--summary",
        "Second",
        "--evidence",
        "Reviewed",
    )
    atlas = Atlas(root)
    step = Step(title="Compare", cues=["[[ACCESS-RULE]]", "[[SECOND]]"])
    VersionGate(atlas).record(
        Route(key="BOTH", summary="Compare", version=1, steps=[step, step]),
        expected=0,
        evidence="Reviewed",
    )
    runs = Runs(atlas, source)
    state = runs.start("BOTH")
    original = sources.git
    calls = []

    def counted(root, *args):
        calls.append(args[0])
        return original(root, *args)

    monkeypatch.setattr(sources, "git", counted)
    result = runs.record(state["id"], 0, "pass", "Checked both")
    assert result["step"] == 2
    assert calls == ["rev-parse", "ls-tree", "cat-file", "cat-file"]
    assert set(result["sources"]) == {"ACCESS-RULE", "SECOND"}


def test_completed_runs_only_cover_the_verified_plan(tmp_path, monkeypatch):
    atlas = Atlas(tmp_path / "atlas")
    atlas.init()
    runs = Runs(atlas)

    def save(doc):
        VersionGate(atlas).record(
            doc, expected=doc.version - 1, evidence="Checked import plan"
        )

    def complete():
        state = runs.start("IMPORT")
        for seq in range(state["step_count"]):
            runs.record(state["id"], seq, "pass", "All rows matched")
        return state["id"]

    cue = Cue(key="ROWS", summary="Check rows", version=1, body="Compare row counts")
    step = Step(title="Validate rows", cues=["[[ROWS]]"])
    route = Route(key="CHECK", summary="Validate", steps=[step], version=1)
    task = Task(key="IMPORT", summary="Import", routes=["CHECK"], version=1)
    for doc in (cue, route, task):
        save(doc)
    prior = sorted(complete() for _ in range(3))
    save(task.model_copy(update={"version": 2, "labels": ["검수"], "origins": ["M-1"]}))
    # The same historical Task is shared by multiple finished runs.
    atlas.documents()
    events = atlas.events
    scans = []

    def count_scans():
        scans.append(1)
        return events()

    monkeypatch.setattr(atlas, "events", count_scans)
    view = runs.guide("M-1")
    assert view["action"] == "completed" and view["completed_runs"] == prior
    assert len(scans) == 1
    extra = Step(title="Reconcile totals", cues=["[[ROWS]]"])
    save(route.model_copy(update={"version": 2, "steps": [step, extra]}))
    view = runs.guide("IMPORT")
    assert view["action"] == "start_run" and view["plan"]["total"] == 2
    assert view["previous_runs"] == prior and view["completed_runs"] == []
    current = complete()
    view = runs.guide("IMPORT")
    assert view["completed_runs"] == [current] and view["previous_runs"] == prior
    save(cue.model_copy(update={"version": 2, "body": "Compare every row"}))
    assert runs.guide("IMPORT")["action"] == "start_run"
    assert runs.show(current)["status"] == "complete"
    complete()
    save(task.model_copy(update={"version": 3, "summary": "Import every row"}))
    assert runs.guide("IMPORT")["action"] == "start_run"


def test_guide_checks_one_current_source_snapshot_for_all_completions(
    tmp_path, source, monkeypatch
):
    from cueatlas import sources

    root = tmp_path / "atlas"
    cli = configure(root, source)
    atlas = Atlas(root)
    VersionGate(atlas).record(
        Task(key="WORK", summary="Check", version=1, routes=["ACCESS-REVIEW"]),
        expected=0,
        evidence="Reviewed policy",
    )
    assert Runs(atlas).guide("WORK")["action"] == "configure_sources"
    runs = Runs(atlas, source)
    ids = []
    for _ in range(2):
        rid = runs.start("WORK")["id"]
        ids.append(rid)
        for seq in (0, 1):
            runs.record(rid, seq, "pass", "Both roles verified")
    assert Runs(atlas).guide("WORK")["action"] == "configure_sources"
    original = sources.git
    calls = []

    def counted(root, *args):
        calls.append(args[0])
        return original(root, *args)

    monkeypatch.setattr(sources, "git", counted)
    assert runs.guide("WORK")["completed_runs"] == sorted(ids)
    assert calls == ["rev-parse", "ls-tree", "cat-file", "cat-file"]
    path = source / "policy.md"
    path.write_text(path.read_text("utf-8").replace("A guest", "Each guest"), "utf-8")
    git(source, "commit", "-qam", "Change access policy")
    view = cli("guide", "WORK")
    assert view["action"] == "review_inputs" and not view["completed_runs"]
    assert view["review_required"] == ["ACCESS-RULE"]
    assert view["sources"]["ACCESS-RULE"]["status"] == "changed"
    assert view["previous_runs"] == sorted(ids)
