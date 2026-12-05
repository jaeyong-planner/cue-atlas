# Cue Atlas

A token-lean reference atlas and pattern-first workflow protocol for AI agents

An agent checks the units in a spreadsheet today. Tomorrow, a different agent checks another spreadsheet. **Cue Atlas lets the second agent pick up the verified procedure at the next step.** It stores each reusable instruction under a stable key, records what counted as success, and returns the matching step from a local atlas.

[Quickstart](#quickstart) · [Architecture](#architecture) · [Connect an MCP client](#connect-an-mcp-client) · [Usage guide](docs/usage.md) · [MIT license](LICENSE)

## Install

You need Git and Python 3.12 or later. The CLI and MCP server are included in the same package. From a terminal, clone the repository and create a virtual environment.

```sh
git clone https://github.com/jaeyong-planner/cue-atlas.git
cd cue-atlas
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS or Linux, or `.\.venv\Scripts\Activate.ps1` in Windows PowerShell. Then install from the checkout.

```sh
python -m pip install .
cueatlas --help
```

## Quickstart

Run these commands from the repository root with a fresh atlas. The example uses two jobs and needs no API key or model download.

**1. Teach the first job.** Record two observations from a unit check, including the evidence for each one. Publish the verified sequence as a workflow.

```sh
cueatlas init
cueatlas work observe JOB-1 --position 1 --title "Check units" --instruction "Compare the column unit with the source." --criterion "Both units match." --evidence "Confirmed both columns use kilograms."
cueatlas work observe JOB-1 --distinct --position 2 --title "Record result" --instruction "Write down the verified unit." --criterion "The result names the unit." --evidence "Recorded kilograms in the report."
cueatlas work publish JOB-1 --expected 2 --title "Unit review" --label "Unit review" --evidence "Checked the two-step sequence."
```

**2. Resume the procedure on a second job.** The first observation has the same instruction and completion criterion, so Cue Atlas can reuse its Cue and look up what followed it.

```sh
cueatlas work observe JOB-2 --position 1 --title "Check units" --instruction "Compare the column unit with the source." --criterion "Both units match." --evidence "Confirmed both columns use grams."
cueatlas work show JOB-2
```

Look at `continuations.options[0]` in the JSON response. The workflow is **Unit review**, one step has matched, and the next step is **Record result**. Its completion criterion is **The result names the unit.** The response also contains the Cue key a new session can resolve. The host performs the check and records its evidence.

By default these commands write to `./atlas/`. To work across sessions or projects, point each client at the same directory with `cueatlas --atlas PATH COMMAND`.

## Architecture

```mermaid
flowchart TD
    CLI["cueatlas CLI"] --> Core["Shared Python core"]
    MCP["cueatlas-mcp · stdio"] --> Core
    Core --> Discovery["Find tasks and resolve Cues"]
    Core --> Learning["Record observations and publish workflows"]
    Core --> Runs["Start and resume runs"]
    Learning --> Gate["Version Gate"]
    Gate --> Ledger["Local ledger and immutable revisions"]
    Discovery --> Ledger
    Runs --> Ledger
    Runs --> Checkpoints["Run checkpoints"]
```

| Concept | What it does |
| --- | --- |
| **Cue** | Gives one instruction a stable key such as `[[CHECK]]`. A host can read its summary first and resolve the body when needed. |
| **Route** | Orders the steps and the Cues each step requires. A route can declare choices, recommendations and retry paths. |
| **Task** | Connects routes to a goal, prerequisite tasks, localized names and message references. |
| **Version Gate** | Checks the expected revision, records evidence and commits the update under a writer lock. Earlier revisions remain readable. |
| **Run** | Pins a plan and records progress so another session can resume at the current step. |

Discovery supports exact keys, aliases, English word initials and Hangul initials. The bilingual access-review example finds the same task using `MSG-17`, `AR` or `ㄱㅎㄱㅌ`, then resumes a checkpoint with a recommended choice. [Walkthrough and sample commands](docs/task-workflows.md)

Resolution budgets are measured in UTF-8 bytes. A host can request a small summary or a larger instruction body. Model token savings depend on the host prompt and workload. [Protocol and storage format](SPEC.md) · [Validation and measurements](VALIDATION.md)

## Connect an MCP client

Configure your MCP client to launch a local stdio process. Set the executable to the installed `cueatlas-mcp` and pass `--atlas` followed by the absolute path to the atlas created above. For clients that accept an `mcpServers` configuration, replace both paths in this example.

```json
{
  "mcpServers": {
    "cue-atlas": {
      "command": "/absolute/path/to/.venv/bin/cueatlas-mcp",
      "args": ["--atlas", "/absolute/path/to/atlas"]
    }
  }
}
```

On Windows, the executable is `.venv\Scripts\cueatlas-mcp.exe`. The server starts read-only. A client can call `work_context` with `{"work":"JOB-2"}` to retrieve the continuation from the quickstart. Add `--allow-writes` to the launch arguments when the host should record observations or checkpoints.

## Project status

The default branch contains the **v0.7.1 reference implementation** for explicit workflow discovery, learning from observed work and resumable handoffs. A separate draft PR evaluates semantic matching for unfamiliar wording. In one synthetic repeat, the experimental matcher treated an odd-row filter as a valid-row filter. Its deployment review is still open. [Experimental implementation and results](https://github.com/jaeyong-planner/cue-atlas/pull/1)

## Development

Install the test dependencies from the checkout, then run the unit tests and linter.

```sh
python -m pip install -e ".[test]"
python -m pytest -q
python -m ruff check src tests
```

## License

Released under the [MIT License](LICENSE). Retain the copyright and permission notices in copies or substantial portions.
