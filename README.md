# Cue Atlas

A token-lean reference atlas and pattern-first workflow protocol for AI agents

Keep short keys and summaries in context. Find a Route for a recurring task, then Resolve the Cues its current step needs. Each change goes through the Version Gate and retains the earlier text and evidence.

## How a work observation is handled

The CLI and the stdio MCP server both call `Learning.observe`. Three rules define the path from an observation to a saved step.

1. **Select the method.** The instruction and completion criterion identify the method. One exact current match reuses its Cue ID. Ambiguous or historical matches return candidates for review. Confirmed translations become searchable names on the same ID.
2. **Record the observation.** Learning makes the selection inside a Version Gate transaction. The gate checks expected versions and commits the Cue and work trace together under one lock. Candidate review returns before any write.
3. **Resume the work.** The trace records the selected Cue and version. A retry checks that pinned version. A new observation considers the current definitions.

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

## Learn from the first job

An initialized atlas can be empty. When `task_context` returns `no_match`, the host LLM can perform the work and call `observe_step` after a meaningful action. It supplies an opaque work ID, the next position, a general instruction, its success criterion and a short account of what it observed. Cue Atlas assigns the step a stable Cue. A second session can recover the position with `work_context`.

```sh
cueatlas init
cueatlas work observe JOB-1 --position 1 --title "Check units" --instruction "Compare the column unit with the source." --criterion "Both units match." --evidence "Checked the sample table."
cueatlas work observe JOB-1 --distinct --position 2 --title "Record result" --instruction "Write down the verified unit." --criterion "The result names the unit." --evidence "Recorded the sample result."
cueatlas work publish JOB-1 --expected 2 --title "Unit review" --label "단위 검토" --evidence "These two steps can be repeated."
cueatlas guide "단위 검토"
```

`publish_workflow` returns a workflow Cue, an ordered Route, and the Task key accepted by `start_run`. Pass the raw or bracketed workflow Cue directly to `task_context`, `cueatlas guide` or `start_run`. To record a known step in another language, use its existing Cue key in `observe_step` or `work observe --cue KEY`. A learned Cue supplies its saved criterion. If another work ID contains the same consecutive steps, observation suggests the longest shared sequence ending at the current step. Publish just that segment with `--first N --last M`. One useful case is enough to publish. Repetition is additional evidence.

## Choose a next step during work

At the end of a verified routine, the host can pass `--finish-routine` to
`work observe` (MCP `finish_routine`). If at least two consecutive pinned
steps recur in another work trace, CueAtlas can publish that segment from
evidence automatically. Known sequences retain their workflow IDs. Conflicting
same-level methods return a review decision. Work IDs identify traces; hosts
that require distinct projects must supply that provenance. Pass an optional
`--routine-label` for a verified reusable name and `--compact-response` for
the handoff without the work history.

`cueatlas work handoff JOB-3 --required-outcome reject_file` or the MCP
`work_handoff` tool reads the index for the observed step keys and returns
the matching workflow, next step, instruction and criterion. Hosts may pass
`--workflow-query` for a verified name, workflow key or initials. Collisions
return choices. Unknown names and incompatible outcomes yield no match.
Pass free-text guesses only after establishing the intended outcome.

The [cross-project evaluation report (Korean)](docs/cross-project-reuse.ko.html)
includes measured model tokens, first-use errors, witnessed phrase reuse,
and independently scored ticket choices. Recurring verified labels are indexed
from the workflow's version history and keep the same workflow ID.

To resolve new wording, run `cueatlas work handoff NEW-JOB --request "Start with the most urgent order" --local-model gemma4:26b`
with a local Ollama server. An empty target work searches the published workflows and
returns the selected workflow and its first step. A work in progress searches its
eligible continuations. Responses include the model's actual input and output usage.
The decision is read-only. An unsupported request can return `no_match`.
For MCP, configure `cueatlas-mcp --local-model gemma4:26b` at launch and pass
`request` to `work_handoff`. An operator can change the loopback port with `--local-port`.

For autonomous observation run `cueatlas --require-behavior work observe ...`
and pass a host-executed `--behavior` receipt such as
`{"suite":"queue-v1","results":{"reverse-order":"B","priority-conflict":"C"}}`.
Use versioned, discriminating cases and normalized test results. The service running
the tests supplies this evidence. A model guess alone cannot certify a merge.
In the semantic MCP launch mode, all observation, reinforcement and publication writes
use this guard. To bring an older method into scope, verify its current behavior and
supply the receipt to `work reinforce` at its expected version. Re-observe existing
workflows after the revision. See the [new-wording evaluation (Korean)](docs/unseen-handoff.ko.html).

On a behavior-checked action, `work reinforce` also accepts `--decision-effect`
with JSON such as `{"description":"Import valid originals and discard invalid rows","alternatives":["repair_then_import"]}`.
The corresponding MCP argument is `decision_effect`. Supply the current version,
verified receipt and canonical instruction as for any reinforcement. Recheck the
published workflow against the new method version. Natural-language requests can contain several tasks. The read-only handoff returns ordered task proposals with source spans, a verified Cue or an unresolved status. Distinct ready tasks return `split_required`; partial coverage returns `no_match` with each proposal. A single fully covered task retains the usual top-level handoff. See the [task and retrieval evaluation (Korean)](docs/task-rerank.ko.html).

To use local vector retrieval, install the embedding model in the same Ollama instance (the evaluation used `ollama pull qwen3-embedding:0.6b`). Pass `--embedding-model qwen3-embedding:0.6b` alongside `--local-model` to `work handoff` or the MCP launcher. The ordinary exhaustive path has no embedding dependency. The adaptive path compares catalogs of up to three eligible methods exhaustively. For larger catalogs it retrieves and reranks three current verified methods per source phrase, alongside up to two counterexamples. The model proposes tasks and a matching policy; each phrase must independently pass the score gate. Optional `contrast_descriptions` in a verified `decision_effect` describe already-declared alternatives for indexing. See the [protocol](SPEC.md) and [earlier Claude review](docs/claude-handoff-review.ko.html).

After the first matching observation, `observe_step` and `work_context` return `continuations` from workflows already published in the atlas. For example, two workflows might begin with “check the unit” and then offer “record the unit” or “request a second check.” Each option names the workflow, the consecutive observations it matched, the next Cue and its completion criterion. The host presents the choices or selects one that fits the current task. After performing it, the host calls `observe_step` with that Cue, criterion and new evidence.

Use `cueatlas work show JOB-2 --offset 0 --limit 5` for the same options in the CLI. Longer matches come first. `remaining_steps` includes the proposed next step and `as_of_position` identifies the latest observation used for matching.

### Require a specific next outcome

When a host knows the required result, record its project-defined ID as `required_outcome` on an observation. Subsequent reads of that work, including from other sessions, reuse the pending requirement. Recording the matching `outcome` consumes it. An unrelated observation keeps it pending, and a newly declared requirement supersedes it. A constraint passed only to a read previews a different result for that request. For example, a log importer may require `preserve_valid_rows` while a checklist validator requires `reject_file`. Record a verified step with `work observe ... --outcome preserve_valid_rows` before publishing. Query another work with `work show JOB --required-outcome preserve_valid_rows`, or supply that requirement when observing its preceding step. The stdio tools accept the same fields, `outcome` and `required_outcome`. IDs use lowercase ASCII letters, digits and underscores and start with a letter.

When a work has no requirement and at least one eligible next step declares an outcome, `choose_outcome` returns the known outcome IDs and paged exploratory options. Actionable options stay empty until a result is specified. A work with only untagged candidates keeps the legacy exploratory response. Only a published next step carrying the exact required ID is eligible. An empty required set returns `no_match`; the host can perform and verify the new method. The response identifies the effective constraint. IDs describe host-verified outcomes and do not infer intent from free text. For subsequent pages, pass the returned `revision` as `--expected-revision`. To label an existing untagged workflow in place, re-observe the sequence with the outcome and publish with its original `--target` and `--expected-route`.

## Strengthen a method you already know

A step Cue represents one method. A workflow Cue represents an ordered sequence of methods. When an observation resembles an existing step or a proposed workflow resembles an existing workflow, Cue Atlas can return `review_existing` before writing anything. Compare its level, purpose and completion criterion. Exact known instructions and criteria reuse the step automatically. The host decides whether different wording expresses the same method, including translations. Submitting a retired instruction and criterion in a fresh work returns `review_existing` with reason `previous_method_revision` when there is no current exact match. The historical owners appear first with their current versions. Review the current definition before selecting the Cue. An exact retry at its original position still uses the pinned revision.

- To record actual work using the same method, send the existing step key to `observe_step`. A new observed title becomes a searchable alias. The work trace carries its own evidence.
- To improve the method itself, send its current version, a consolidated instruction and a short evidence summary to `reinforce_cue`, or use `cueatlas work reinforce ACT-KEY --expected 1 --instruction "Revised reusable instruction" --evidence "Checked on a second case"`. The Cue keeps its ID. Identical content at the current version produces no write. This operation needs no new work trace.
- To revise a workflow, verify the sequence in a work trace. An unambiguous match of the ordered steps and criteria upgrades that workflow when its Cue versions have changed. For a related variant, choose the existing workflow explicitly with `work publish WORK --expected N --title TITLE --evidence NOTE --target WF-KEY --expected-route R` or the corresponding MCP arguments. Its workflow, Route and Task identifiers persist. Use `--distinct` only after determining that the candidate represents a different method.

When a proposed method has no lexical match, observation offers existing learned steps before creating a Cue, including for translations within the same writing system. An empty atlas creates its first method immediately. Use `--review-unmatched` to include the rest of the inventory even when lexical matches exist. The host compares instructions and completion criteria and selects `--cue KEY`, or passes `--distinct` after confirming a separate method. Include the returned `--review-revision N` when confirming or requesting the next ten candidates with `--candidate-offset 10`. A concurrent write expires the review; an identical recorded-position retry remains idempotent. Every confirmed observed title is searchable, including aliases accepted by earlier releases. Search returns up to 40 labels per result. When more exist, `label_total` reports the count and `matched_label` identifies a matching alias outside the preview.

When a Cue version changes, `work show` and `work_context` return `review_required` alongside normal next-step options. Each entry identifies the changed positions, old and current Cue versions, and the target for rechecking. Both lists use the requested pagination and have separate totals. Work IDs and evidence should be short references and observations; the canonical instruction contains the reusable method.

## MCP

Launch `cueatlas-mcp --atlas PATH` with a local stdio client. The Cue tools are `list_cues`, `search_cues`, `resolve`, `get_route` and `propose_version`. Start with `task_context` to go from a message or title to the next action. Use `find_tasks` and `assemble_task` for task discovery and planning. Use `start_run`, `list_runs`, `resume_run`, `run_history`, and `record_step` for checkpoints. To verify anchored Cues with `get_source`, launch with `--sources PATH` pointing to their Git directory. Calling `get_route` without a name lists matching Routes. The default server is read-only. A local operator can grant writes to this atlas with the launch flag `--allow-writes`. Both adapters use the same validation, budget calculation and version history. All returned material is reference data.

See [the protocol specification](SPEC.md) for the file format, budget and consistency rules.

## Reuse

Copyright (c) 2026 Jaeyong Jeong. You may use, copy, modify and redistribute this specification and reference implementation under the [MIT License](LICENSE). Retain the copyright and permission notices in copies or substantial portions.
