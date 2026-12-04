# Reference implementation validation

These checks exercise the v0.1 review candidate. Independent second review passed for the v0.1 candidate at `1da7719`. See the [second review](docs/review/second-review.ko.md). Public release remains pending.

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

Run the README tests and the local Promptfoo suite for this version. The v0.1 independent verdict and token figures above apply to the earlier candidate. They do not measure navigation latency, production task success, or independently certify v0.2.
