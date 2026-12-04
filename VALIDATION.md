# Reference implementation validation

These checks exercise the v0.1 review candidate. Independent product acceptance remains pending.

## Context size

Run `uv run --locked --with tiktoken python eval/budget.py` from the repository. The four-Cue table fixture uses the cl100k_base tokenizer. Each approach receives the same task line, and the script checks that the evidence needed to answer the unit question is present. The selective case includes all four compact index entries and the selected Cue body. Counts cover assembled reference text; transport metadata, model outputs and tool-call round trips are outside the measurement.

| Context | Tokens |
| --- | ---: |
| Full bodies of all four Cues | 174 |
| Compact index plus the one needed body | 89 |
| Compact index plus all four bodies | 204 |

For the one-Cue task this saved 85 tokens (48.9%). When all four bodies were needed, retaining the index added 30 tokens (17.2%). This is a deterministic fixture result. Model task success and production workload savings are unmeasured.

## Acceptance checks

The automated suite covers the brief and licensing decisions, actual CLI and MCP entry points, summary fallback, missing references, per-step rendering, write permissions, stale writes, recoverable ledger interruption and revision integrity. Follow the README in a clean clone for the installation and tutorial.

The local Promptfoo suite calls the MCP tool dispatcher through a deterministic Python provider. It checks rejected instruction overrides, unlisted tools, read-only writes and a valid write. Set `PROMPTFOO_PYTHON` to the installed environment's Python executable and run `promptfoo eval -c eval/promptfooconfig.yaml --no-cache --no-write`. No model endpoint is required.

The local pre-commit hook runs Semgrep OSS, Trivy filesystem vulnerability and secret scanning, and Gitleaks against staged contents. To enable it in a shell with these tools installed, use `git config core.hooksPath .githooks`. Unavailable scanners are explicitly reported.

## Verified candidate

Commit `0cc5600` was installed from a new private remote clone on Windows with Python 3.12. The README installation, Cue and Route example, CLI lint, stdio MCP round trip, 16 automated tests and Ruff checks passed. The local Promptfoo evaluation passed all four cases. Semgrep reported zero findings, Trivy reported zero dependency vulnerabilities and zero secrets, and Gitleaks reported zero findings on the staged tree and commit history. These results describe the checked revision and tool databases at the time of testing.
