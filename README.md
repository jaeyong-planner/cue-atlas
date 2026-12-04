# Cue Atlas

A token-lean reference atlas and pattern-first workflow protocol for AI agents

Keep short keys and summaries in context. Find a Route for a recurring task, then Resolve the Cues its current step needs. Each change goes through the Version Gate and retains the earlier text and evidence.

## Task workflows

Find a Task by its message reference, stable key, translated title, Hangul initials or English word initials. Assemble prerequisite Tasks and reusable Routes in order. At a decision step, the host receives the available paths, the recommended option and its reason. A saved checkpoint carries the selected path and evidence into a new session.

[English and Korean walkthrough / 한국어·영어 작업 예제](docs/task-workflows.md)

## Install and try it

Requires Python 3.12 or newer. From the cloned repository in an activated virtual environment, run:

```console
python -m pip install -e ".[test]"
cueatlas init
cueatlas add CHECK --summary "Check table headings" --from examples/check.txt --evidence "Checked the sample table"
cueatlas route add REVIEW --summary "Review a table" --from examples/review.json --evidence "Verified the step order"
cueatlas index
cueatlas route match table
cueatlas route run REVIEW --budget 160
cueatlas resolve "[[CHECK]]" --budget 30
cueatlas lint
python -m pytest -q
python -m ruff check src tests
```

The 30-unit example returns the key and summary. The 160-unit step includes the body. Edit a copy of the sample and submit a revision with `cueatlas gate CHECK --expected 1 --evidence "Checked revised headings" --from examples/check.txt`. Repeating a stale request returns a version conflict. Run the commands from the cloned repository. To use a separate atlas directory, prefix commands with `cueatlas --atlas PATH COMMAND`.

## MCP

Launch `cueatlas-mcp --atlas PATH` with a local stdio client. The Cue tools are `list_cues`, `search_cues`, `resolve`, `get_route` and `propose_version`. Start with `task_context` to go from a message or title to the next action. Use `find_tasks` and `assemble_task` for task discovery and planning. Use `start_run`, `list_runs`, `resume_run`, `run_history`, and `record_step` for checkpoints. To verify anchored Cues with `get_source`, launch with `--sources PATH` pointing to their Git directory. Calling `get_route` without a name lists matching Routes. The default server is read-only. A local operator can grant writes to this atlas with the launch flag `--allow-writes`. Both adapters use the same validation, budget calculation and version history. All returned material is reference data.

See [the protocol specification](SPEC.md) for the file format, budget and consistency rules.

## Reuse

Copyright (c) 2026 Jaeyong Jeong. You may use, copy, modify and redistribute this specification and reference implementation under the [MIT License](LICENSE). Retain the copyright and permission notices in copies or substantial portions.
