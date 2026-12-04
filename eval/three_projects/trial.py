# SPDX-License-Identifier: MIT
"""Run three tools against fixed acceptance cases, with and without CueAtlas."""

import argparse
import json
import math
import platform
import statistics
import subprocess
import sys
import tempfile
from functools import partial
from pathlib import Path
from shutil import which
from time import perf_counter_ns

from cueatlas.atlas import Atlas
from cueatlas.learning import Learning

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
VERIFY = "Compare actual output with an independently calculated expected result."
VERIFIED = "All example outputs match the expected results."
STRICT = "Reject the entire input when any record is invalid."
STRICTER = STRICT + " Check both the exit code and empty stdout after a valid prefix."
REJECTED = "Invalid input returns an error and empty stdout."
PRESERVED = "Good rows survive and the rejected-row count is exact."


def check_cases(project, phase):
    names = []
    for name, sample, expected in CASES[project][phase]:
        run = subprocess.run(
            [sys.executable, "-X", "utf8", str(HERE / (project + ".py"))],
            input=sample,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=False,
        )
        if expected is None:
            passed = (
                run.returncode == 2 and run.stdout == "" and bool(run.stderr.strip())
            )
        else:
            passed = (
                run.returncode == 0
                and json.loads(run.stdout) == expected
                and not run.stderr
            )
        if not passed:
            raise AssertionError((project, name, run.stdout, run.stderr))
        names.append(name)
    return names


def ms(start):
    return round((perf_counter_ns() - start) / 1_000_000, 3)


def record_step(
    learn,
    project,
    evidence,
    position,
    title,
    criterion=None,
    instruction=None,
    cue=None,
    distinct=False,
    review_revision=None,
):
    required = "preserve_valid_rows" if project == "latency" else "reject_file"
    phase = "normal" if position == 1 else "invalid"
    return learn.observe(
        project,
        position,
        title,
        criterion,
        ", ".join(evidence[phase]),
        instruction,
        cue,
        distinct,
        review_revision=review_revision,
        required_outcome=required if position == 1 else None,
        outcome=required if position == 2 else None,
    )


def run_projects(root):
    evidence = {}
    choices = []
    steps = []
    workflows = []
    checks = {}
    if root:
        atlas = Atlas(root)
        atlas.init()
        learn = Learning(atlas)
        ledger = atlas.path("gate.log")
    for project in ("restock", "checklist", "latency"):
        evidence[project] = {"normal": check_cases(project, "normal")}
        if root:
            record = partial(record_step, learn, project, evidence[project])
            if project == "restock":
                first = record(1, "Verify expected output", VERIFIED, VERIFY)
            elif project == "checklist":
                before = ledger.read_bytes()
                similar = record(
                    1,
                    "Verify expected output",
                    VERIFIED,
                    "Independently check the reported totals.",
                )
                assert similar["status"] == "review_existing"
                checks["candidate_review_no_write"] = ledger.read_bytes() == before
                first = record(1, "결과 대조", cue=similar["candidates"][0]["cue"])
                assert first["cue"] == steps[0]["cue"]
            else:
                found = atlas.discover("ㄱㄱㄷㅈ", "cue")
                checks["korean_initials_resolve"] = found[0]["key"] == steps[0]["cue"]
                first = record(1, "Verify expected output", cue=found[0]["key"])
            options = first["continuations"]["options"]
            offered = options[0]["next_step"] if options else None
            wanted = PRESERVED if project == "latency" else REJECTED
            compatible = (
                atlas.documents()[offered["cue"]].learned_criterion == wanted
                if offered
                else None
            )
            if project == "latency":
                checks["fresh_session_retains_requirement"] = (
                    Learning(Atlas(root)).show(project)["continuations"]
                    == first["continuations"]
                )
                checks["incompatible_next_step_withheld"] = (
                    not options and first["continuations"]["status"] == "no_match"
                )
            choices.append(
                {
                    "project": project,
                    "required": wanted,
                    "options": len(options),
                    "offered": offered["cue"] if offered else None,
                    "top1_correct": compatible,
                }
            )
            steps.append({"cue": first["cue"], "status": first["status"]})

        evidence[project]["invalid"] = check_cases(project, "invalid")
        if not root:
            continue
        if project == "restock":
            proposed = record(2, "Handle invalid input", REJECTED, STRICT)
            assert proposed["status"] == "review_existing"
            second = record(
                2,
                "Handle invalid input",
                REJECTED,
                STRICT,
                distinct=True,
                review_revision=proposed["review_revision"],
            )
        elif project == "checklist":
            assert compatible
            key = offered["cue"]
            revised = learn.reinforce(
                key,
                1,
                STRICTER,
                "Validated error code and stdout with mixed checklist rows",
            )
            changes = learn.show(project)["continuations"]
            checks["stale_route_withheld"] = (
                not changes["options"] and changes["review_total"] == 1
            )
            change = changes["review_required"][0]["changed_steps"][0]
            checks["revision_1_to_2"] = (
                change["cue"],
                change["published_version"],
                change["current_version"],
            ) == (key, 1, 2)
            second = record(2, "Handle invalid input", cue=key)
            before = ledger.read_bytes()
            retry = record(2, "Handle invalid input", cue=key)
            noop = learn.reinforce(key, revised["version"], STRICTER, "Retried")
            checks["retry_no_write"] = (
                retry["status"] == "already_recorded"
                and noop["status"] == "unchanged"
                and ledger.read_bytes() == before
            )
        else:
            before = ledger.read_bytes()
            args = (
                2,
                "Handle invalid input",
                PRESERVED,
                "Skip malformed rows and summarize the remaining values.",
            )
            similar = record(*args)
            checks["different_criterion_flagged"] = (
                similar["status"] == "review_existing"
                and steps[1]["cue"] in [item["cue"] for item in similar["candidates"]]
                and ledger.read_bytes() == before
            )
            second = record(
                *args, distinct=True, review_revision=similar["review_revision"]
            )
            assert second["cue"] != steps[1]["cue"]
        steps.append({"cue": second["cue"], "status": second["status"]})
        title = (
            "Partial ingestion review"
            if project == "latency"
            else "Strict input review"
        )
        publication = learn.publish(
            project, 2, title, "All four acceptance cases passed"
        )
        if publication["status"] == "review_existing" and project == "latency":
            publication = learn.publish(
                project, 2, title, "Partial ingestion verified", distinct=True
            )
        workflows.append(publication)
    if not root:
        return evidence
    docs = atlas.documents()
    checks["workflow_identity_after_reinforcement"] = (
        all(
            workflows[0][key] == workflows[1][key]
            for key in ("workflow_cue", "route", "task")
        )
        and workflows[1]["status"] == "reinforced"
    )
    checks["distinct_workflow"] = (
        workflows[0]["workflow_cue"] != workflows[2]["workflow_cue"]
    )
    checks["reload_preserves_observations"] = all(
        Learning(Atlas(root)).show(name)["version"] == 2 for name in evidence
    )
    assert all(checks.values()), checks
    return {
        "fixtures": evidence,
        "checks": checks,
        "steps": steps,
        "workflows": workflows,
        "choices": choices,
        "canonical_steps": sum(k.startswith("ACT-") for k in docs),
        "canonical_workflows": sum(k.startswith("WF-") for k in docs),
        "ledger_events": len(atlas.events()),
        "ledger_bytes": ledger.stat().st_size,
        "history_bytes": sum(f.stat().st_size for f in (root / "history").glob("*.md")),
    }


def distribution(samples):
    return {
        "median": round(statistics.median(samples), 3),
        "p95": sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=20)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("--pairs must be positive")
    pairs = []
    identities = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for i in range(args.pairs):
            order = ["off", "on"] if i % 2 == 0 else ["on", "off"]
            row = {}
            for mode in order:
                start = perf_counter_ns()
                result = run_projects(root / str(i) if mode == "on" else None)
                row[mode] = ms(start)
                if mode == "on":
                    details = result
                else:
                    baseline = result
            assert details["fixtures"] == baseline
            pairs.append(row)
            identities.append(
                (
                    [item["cue"] for item in details["steps"]],
                    [item["workflow_cue"] for item in details["workflows"]],
                )
            )
        last = root / str(i)
        learner = Learning(Atlas(last))
        details["identical_ids_across_runs"] = all(
            item == identities[0] for item in identities
        )
        learner.observe(
            "shared-prefix",
            1,
            "Verify expected output",
            None,
            "Read latency probe",
            cue=details["steps"][0]["cue"],
        )
        context = learner.show("shared-prefix")
        details["options_after_learning_both"] = len(
            context["continuations"]["exploratory_options"]
        )
        assert details["options_after_learning_both"] == 2
        assert (
            context["continuations"]["options"] == []
            and context["continuations"]["status"] == "choose_outcome"
        )
        for tag in ("reject_file", "preserve_valid_rows"):
            filtered = learner.show("shared-prefix", limit=1, required_outcome=tag)[
                "continuations"
            ]
            assert (
                filtered["total"] == 1
                and filtered["options"][0]["next_step"]["outcome"] == tag
            )
        details["both_outcomes_resolve_after_learning"] = True
        # Launch the installed CLI in a new interpreter to check durable IDs and ranking.

        exe = which("cueatlas", path=str(Path(sys.executable).parent))
        actual = subprocess.run(
            [exe, "--atlas", str(last), "work", "show", "shared-prefix"],
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        details["cli_agrees_after_restart"] = json.loads(actual.stdout) == context
        assert (
            details["cli_agrees_after_restart"] and details["identical_ids_across_runs"]
        )
        timings = []
        for _ in range(100):
            start = perf_counter_ns()
            learner.show("shared-prefix")
            timings.append(ms(start))
        # Performed after all canonical counts and timings, for an unseen alias.
        before = (last / "gate.log").read_bytes()
        probe = learner.observe(
            "language-probe",
            1,
            "정답 비교",
            "예상값과 관측값이 일치한다",
            "결괏값 확인",
            "미리 구한 값과 실제 출력이 일치하는지 대조한다",
        )
        details["unregistered_korean_method"] = probe["status"]
        assert (
            probe["status"] == "review_existing"
            and before == (last / "gate.log").read_bytes()
        )
        selected = next(
            item for item in probe["candidates"] if item["criterion"] == VERIFIED
        )
        confirmed = learner.observe(
            "language-probe",
            1,
            "정답 비교",
            None,
            "Verified equivalence",
            cue=selected["cue"],
            review_revision=probe["review_revision"],
        )
        assert (
            confirmed["status"] == "reused"
            and confirmed["cue"] == details["steps"][0]["cue"]
        )
        assert learner.atlas.discover("ㅈㄷㅂㄱ", "cue")[0]["key"] == confirmed["cue"]
        details["confirmed_alias_reuses_original"] = True
    output = {
        "python": platform.python_version(),
        "platform": platform.system(),
        "pairs": pairs,
        "elapsed_ms": {
            mode: distribution([row[mode] for row in pairs]) for mode in ("off", "on")
        },
        "paired_overhead_ms": distribution(
            [round(row["on"] - row["off"], 3) for row in pairs]
        ),
        "context_read_100_ms": distribution(timings),
        "details": details,
    }
    serialized = json.dumps(output, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(serialized + "\n", encoding="utf-8")
    print(json.dumps(output["elapsed_ms"]))
    print(json.dumps(details["choices"]))


if __name__ == "__main__":
    main()
