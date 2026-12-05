# Reference implementation validation

The context-size fixture and historical verification below describe v0.1. The v0.2 checks are recorded in the task workflows section. Independent second review passed for the v0.1 candidate at `1da7719`. See the [second review](docs/review/second-review.ko.md). The repository was private at the time of that review.

## Method-selection compatibility replay

Compared the same observations before and after the method-selection refactor against commit `28d47ed`. The replay ran all three project fixtures, reinforced a Cue, retried its pinned observation, requested candidate review for its historical definition, and read the same work through CLI and MCP. The serialized results and SHA-256 digests of all 22 persisted files (excluding locks) matched. A snapshot regression also checks that a reader cannot retrieve a revision committed after its snapshot. The package and ledger format remain at v0.7.1.

## Grok-reviewed method revisions and alias lookup (v0.7.1)

The [Korean review record](docs/review/v071-grok.ko.md) distinguishes Grok's code-excerpt review from locally reproduced behavior. Regression cases in `tests/test_grok_review.py` cover historical fingerprints, ambiguous current owners, pinned retries, and exact/initial lookup of aliases outside the 40-label response preview. An upgrade fixture written with the v0.7 wheel was read without migration or ledger writes.

The final wheel and source archive passed 48/48 tests on native Windows and 48/48 on Ubuntu under WSL using Python 3.12. The three-project acceptance suite passed all 12 cases in three paired runs. The local Promptfoo MCP suite passed 9/9. Semgrep reported zero findings or errors, Trivy reported zero vulnerabilities or secrets, and Gitleaks reported no leaks in the staged source.

## Work resumption, same-script review and concurrent writers (v0.7)

On v0.6.0, opening a partially completed JSONL job without repeating its outcome changed zero compatible options into one incompatible option. An unseen French paraphrase of an English method created a duplicate. The v0.7 fixtures cover resumption through CLI and MCP, read-only previews, unrelated and matching observations, retries of older positions, and a Latin-script alias confirmed on the original ID. An actual v0.6 wheel wrote a tagged workflow that v0.7 opened and linted with no writes and the original workflow ID. A requirement omitted from that old trace led to a choice on resume.

The [twenty-pair replay](eval/three_projects/results-v07.json) uses the same twelve acceptance inputs. Run `uv run --locked python eval/three_projects/trial.py --pairs 20` to reproduce. The [multiwriter benchmark](eval/multiwriter.py) starts four independent processes with 257 seeded methods. Exactly one same-revision write wins, and each process then updates 64 different methods and reads an outcome-constrained work context after each update. The final check replays the history, verifies every method version and counts committed events.

| Installed wheel test environment | Committed writes | Verified reads | Same-version conflicts | Write median / p95 | Read median / p95 |
| --- | ---: | ---: | ---: | --- | --- |
| Windows, Python 3.12.13 | 257 | 256 | 3 | 14.32 / 285.20 ms | 2.59 / 3.79 ms |
| Ubuntu (WSL), Python 3.12.3 | 257 | 256 | 3 | 15.00 / 85.22 ms | 0.92 / 1.64 ms |

The packaged source tests passed 44/44 on native Windows and 44/44 on Ubuntu under WSL against the installed wheel. Local Promptfoo passed 9/9. Semgrep reported zero findings or errors, Trivy reported zero vulnerabilities or secrets, and Gitleaks reported no leaks.

Run `uv run --locked python eval/multiwriter.py`. These are local synthetic samples; the release checks ran concurrently on the same machine. Whole-ledger replacement, first-read replay costs and the need for a host to establish an initial outcome still apply.

## Required outcomes and ledger growth (v0.6)

See the [Claude review and before/after history measurements](docs/review/v06-claude.ko.md) and the [twenty-pair replay](eval/three_projects/results-v06.json). Reproduce with `uv run --locked python eval/three_projects/trial.py --pairs 20` and `uv run --locked python eval/history_load.py --samples 10`. The CLI and MCP share the outcome filter. A separate-process test warms the reader, writes a revision from a CLI child, rejects the pinned page and confirms the stale workflow has left the actionable set.

The v0.6.0 wheel and its source distribution passed all 41 packaged tests on native Windows (Python 3.12) and Ubuntu under WSL (Python 3.12). The cross-process cache regression ran in both suites. The local MCP Promptfoo suite passed 9/9. Semgrep reported zero findings or errors, Trivy reported zero vulnerabilities and secrets, and Gitleaks reported no leaks in the staged source. A separate upgrade check used the actual v0.5 wheel to write a published workflow and v0.6 to open it, verify identical unconstrained context, explicitly reinforce the original workflow ID with an outcome, and lint the full history.

## Distribution verification (v0.5.0, 2026-12-04)

A clean build of commit `b0a26b2` installed successfully, but its source distribution omitted `BRIEF_ECHO.md` and the examples used by the shipped tests. The acceptance test failed with a missing-file error. The source manifest now includes these inputs, the protocol and evaluation materials, and the lockfile.

Built the source distribution and its wheel with `uv build`. Installed the wheel with its test extra in fresh Python 3.12 environments, extracted the source archive outside the Git checkout and ran its tests against the installed package. All 36 tests passed on Windows and all 36 passed on Ubuntu under WSL. Each run used its own pytest temporary directory. The Windows artifact also reproduced the three-project trial in one pair, including the incompatible next step for partial ingestion and the duplicate from an unregistered Korean paraphrase. These checks cover local CLI and stdio MCP operation.

## Three-project trial (v0.5)

The [Korean evaluation report](docs/three-projects.ko.html) covers three working CLI tools, twelve fixed acceptance cases, twenty paired runs and one incorrect continuation. The [measurements](eval/three_projects/results.json) include per-run timings. Reproduce the historical v0.5 behavior at commit `b0a26b2` with `uv run --locked python eval/three_projects/trial.py --pairs 20`.

## Context size

Run `uv run --locked --with tiktoken python eval/budget.py` from the repository. The four-Cue table fixture uses the cl100k_base tokenizer. Each approach receives the same task line, and the script checks that the evidence needed to answer the unit question is present. The selective case includes all four compact index entries and the selected Cue body. Counts cover assembled reference text; transport metadata, model outputs and tool-call round trips are outside the measurement.

| Context | Tokens |
| --- | ---: |
| Task plus four raw bodies (no keys or summaries) | 144 |
| Task plus four Resolve results, each with its key and summary | 174 |
| Task plus compact index and one Resolve result | 89 |
| Task plus compact index and all four Resolve results | 204 |

For the one-Cue task the selective context saved 55 tokens (38.2%) against the raw-body baseline, or 85 tokens (48.9%) against the fully resolved baseline. When all four bodies were needed, retaining the index cost 30 extra tokens (17.2%) over fully resolved output. This is a deterministic fixture result. Model task success and production workload savings are unmeasured.

## Acceptance checks

The automated suite covers the brief and licensing decisions, actual CLI and MCP entry points, summary fallback, missing references, per-step rendering, write permissions, stale writes, recoverable ledger interruption and revision integrity. Follow the README in a clean clone for the installation and tutorial.

The local Promptfoo suite calls the MCP tool dispatcher through a deterministic Python provider. It checks rejected instruction overrides, unlisted tools, read-only proposals, read-only run starts and a valid write. Set `PROMPTFOO_PYTHON` to the installed environment's Python executable and run `promptfoo eval -c eval/promptfooconfig.yaml --no-cache --no-write`. No model endpoint is required.

The local pre-commit hook runs Semgrep OSS, Trivy filesystem vulnerability and secret scanning, and Gitleaks against staged contents. To enable it in a shell with these tools installed, use `git config core.hooksPath .githooks`. Unavailable scanners are explicitly reported.

## Historical verification

The documentation-only change from `0cc5600` to `d412b71` recorded this historical run. Commit `0cc5600` was installed from a new private remote clone on Windows with Python 3.12. The README installation, Cue and Route example, CLI lint, stdio MCP round trip, 16 automated tests and Ruff checks passed. The local Promptfoo evaluation passed all four cases. Semgrep reported zero findings, Trivy reported zero dependency vulnerabilities and zero secrets, and Gitleaks reported zero findings on the staged tree and commit history. These results describe the checked revision and tool databases at the time of testing.

## v0.2 task workflows

The navigation suite creates a Git source fixture and crosses CLI and stdio MCP process boundaries. It checks Hangul and English initials, Spanish and Japanese labels, collisions, message origins, prerequisite ordering, shared prerequisites, cycle rejection, source relocation and drift, expired retry budgets, checkpoint conflicts and resuming a saved failure. A decision test selects a nonrecommended path explicitly; another exercises the after-failure recommendation. The discovery test forbids the reader from opening revision bodies while searching modern ledger metadata.

The [initial Claude review](docs/review/v02-initial.ko.md) identified four corrections at `4a4d41b`. The [follow-up review](docs/review/v02-followup.ko.md) confirmed all four at `da714c6`. The maintainer subsequently confirmed 29 passing pytest cases for that revision and addressed the five additional nonblocking findings in `52dfcca`.

The [final Claude review](docs/review/v02-final.ko.md) passed all five follow-up corrections at `52dfcca`. Additional regression assertions subsequently exercised a small budget through stdio MCP and a corrupt, correctly named checkpoint.

A fresh Windows clone of `52dfcca` installed with Python 3.12 and `uv sync --locked --extra test` passed all 29 pytest cases, Ruff and five local Promptfoo scenarios. The staged Semgrep OSS, Trivy and Gitleaks checks reported zero findings. The tests also cover exact message references, ambiguous matches, checkpoints after a label edit, local retirement with evidence and guide retries using the reported minimum byte budget.

For an efficiency comparison, the maintainer ran the same two-marker fixture against `4a4d41b` and `52dfcca`, counting actual Git subprocesses while recording one successful step. Both markers were in one file. Calls fell from 16 to 4. The regression test asserts the four operations and checks that both markers are returned. Service latency, LLM task success, and very large run histories have not been benchmarked.

## v0.3 learning from observed work

With the locked v0.3.0 installation on Windows, all 32 pytest cases, eight local Promptfoo scenarios and Ruff passed.

The learning fixture starts with an initialized, empty atlas. CLI observations precede a new stdio MCP session that reuses a step in another language, identifies a shared two-step segment, publishes it and starts the workflow by its bracketed Cue. Independent checks cover publication on the first occurrence, distinct-work support counts, reversed order, duplicate concurrent observations, drift and interrupted multi-document commits. Promptfoo includes read-only denials for observation and publication and an injection rejection on the learning path.

A separate live synthetic example used two independent Claude calls. The first received an English two-action table-review note and extracted reusable instructions and completion criteria. The second received a Korean paraphrase and only the synthetic Cue catalog. It selected both generated Cue IDs in the original order. Cue Atlas identified the two-step recurrence and started a run from the published workflow Cue. This one example demonstrates the handoff; it does not estimate general semantic matching accuracy.

## v0.4 next-step recommendations

The locked Windows installation passed 34 pytest cases, Ruff and eight local Promptfoo scenarios. CLI and stdio MCP returned the same next-step choice. The tests also cover competing workflows, a stricter completion criterion, changed Cue revisions, repeated first steps, retries at old positions, and stable pagination. The reader test checks that querying an option does not open action Cue bodies or the unrelated published Route in its fixture.

A separate compatibility check used the v0.3 implementation at `9098b51` to write two workflows with the same first step and one new work observation. The v0.4 reader offered both expected next steps and verified the full history. The ledger bytes before and after the query were identical. These checks measure behavior on fixtures. Large-catalog latency and production task success remain unmeasured.

## v0.5 same-level method reinforcement

The locked Windows installation passed 36 pytest cases, nine local Promptfoo scenarios and Ruff.

Using the original v0.4 code at `7a2f5dd`, a compatibility fixture wrote an observation, two learned Cues and a workflow. v0.5 opened the unchanged ledger, reported the changed Cue and versions 1→2, and reinforced the existing workflow after the updated step was checked. The workflow ID persisted, its next step returned to the options list, and full history validation passed.

In a separate temporary atlas, one meaningful method revision was followed by 100 identical submissions at the current version. The ledger remained byte-for-byte identical across the 100 calls and the revision directory had the same files and sizes. This check covers method reinforcement. Each newly reported work position still records execution evidence.

Run `python eval/continuations.py --workflows 32 256 --samples 40` in the installed environment to repeat the read benchmark. The fixture publishes two-step workflows sharing one first Cue, then calls the normal work-context reader with one observed step and a page limit of one. The following are local Windows results from 40 reads per size, with process and filesystem caches available.

| Published workflows | v0.4 Route reads per request | v0.5 Route reads per request | v0.4 p95 | v0.5 p95 |
| ---: | ---: | ---: | ---: | ---: |
| 32 | 32 | 1 | 9.75 ms | 2.50 ms |
| 256 | 256 | 1 | 86.20 ms | 16.31 ms |

The v0.5 measurements use newly published workflow cards. Legacy cards need reconstruction on their first read. The catalog still scans ledger data, and these fixtures cover neither production p95 nor human preferences among tied results.
