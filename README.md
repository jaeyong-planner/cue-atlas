# Cue Atlas

A token-lean reference atlas and pattern-first workflow protocol for AI agents

AI 에이전트가 반복 작업의 절차를 저장하고, 다음 단계에 필요한 지시만 꺼내 쓰도록 돕는 도구입니다.

**Original developer** · Jaeyong Jeong ([jaeyong-planner](https://github.com/jaeyong-planner))

**New agent, new spreadsheet. Do you need to teach the same check again?** Yesterday’s agent verified the units and recorded them in a report. When today’s agent confirms the units in a different sheet, Cue Atlas can prompt it to record the verified unit. Each reusable step has a stable key and a completion criterion, so the handoff fits in a few lines.

**새 에이전트가 새 표를 맡을 때마다 같은 검수 방법을 다시 설명해야 할까요?** 어제 담당자는 표의 단위를 확인하고 보고서에 적었습니다. 오늘 담당자가 새 표의 단위를 확인하면, Cue Atlas는 ‘확인한 단위를 보고서에 적으세요’라는 다음 지시를 건넵니다. 재사용할 단계마다 고유 키(Cue)와 통과 기준이 있어 몇 줄로도 일을 이어받을 수 있습니다.

[Start by chatting with a coding AI](#start-by-chatting-with-a-coding-ai) · [Install the CLI](#install) · [Try your first handoff](#quickstart) · [Design a handoff](#design-a-handoff) · [Architecture](#architecture) · [Connect an MCP client](#connect-an-mcp-client) · [Usage guide](docs/usage.md) · [MIT license](LICENSE)

[코딩 AI와 대화로 시작하기](#start-by-chatting-with-a-coding-ai) · [CLI 설치](#install) · [첫 인계 실습](#quickstart) · [인계 절차 설계](#design-a-handoff) · [아키텍처](#architecture) · [MCP 클라이언트 연결](#connect-an-mcp-client) · [상세 사용법(영문)](docs/usage.md) · [MIT 라이선스](LICENSE)

## Start by chatting with a coding AI

**터미널 없이 코딩 AI와 대화로 시작하기**

Open your project folder in a coding AI that can run local tools. You describe the change and decide what success looks like. The AI runs Cue Atlas and checks the result. Copy the prompts below into the chat. If your chat only accepts text, ask it to draft the task and its success criterion, then paste that draft into a coding AI with access to the project.

프로젝트 폴더를 열고 도구를 실행할 수 있는 코딩 AI를 사용하세요. 사용자는 **무엇을 바꾸고, 어떻게 되면 성공인지** 말하면 됩니다. 설치와 명령 실행, 결과 확인은 AI에 맡기세요. 아래 문장을 대화창에 복사하면 됩니다. 글만 주고받는 채팅을 쓰고 있다면 거기서 작업과 완료 기준을 정리한 뒤, 그 내용을 프로젝트에 연결된 코딩 AI에 붙여 넣으세요.

**1. Let the AI set it up once.** Run this prompt in your project.

**1. 처음 한 번, AI에 준비를 맡기세요.** 프로젝트를 열고 다음과 같이 요청하세요.

> Set up Cue Atlas for this project using https://github.com/jaeyong-planner/cue-atlas. If it is already connected, use the existing atlas. Otherwise install it and create a local atlas for this project. Check that you can read it, and tell me where it is saved so I can use it in my next chat.

> https://github.com/jaeyong-planner/cue-atlas 를 보고 이 프로젝트에서 Cue Atlas를 쓸 수 있게 준비해 줘. 이미 연결돼 있으면 기존 기록을 사용하고, 처음이면 설치한 뒤 이 프로젝트용 저장 폴더를 만들어 줘. 실제로 읽을 수 있는지 확인하고, 다음 대화에서도 찾을 수 있게 저장 위치를 알려 줘.

**2. Ask for a real change.** Replace the example with a feature or bug from your own project.

**2. 원하는 변경을 평소처럼 말하세요.** 아래 예시를 내 프로젝트의 기능이나 버그로 바꿔도 됩니다.

> In my to-do app, clicking Add with an empty title creates a blank item. Fix it so an empty title adds nothing and “Buy milk” still adds one item. Check Cue Atlas for a matching procedure first. Record the steps you actually verify and what you observed. If this sequence is reusable, save it in the atlas. Give me the atlas location and work ID in one line I can paste into another chat.

> 할 일 앱에서 제목을 비우고 ‘추가’를 누르면 빈 항목이 생겨. 빈 제목이면 아무것도 추가되지 않고, ‘우유 사기’를 입력하면 한 건이 추가되게 고쳐 줘. 먼저 Cue Atlas에서 쓸 수 있는 절차가 있는지 찾아봐. 실제로 확인한 단계와 결과를 기록하고, 다시 쓸 수 있는 순서라면 저장해 줘. 마지막에 다음 대화에 붙여 넣을 수 있도록 저장 위치와 작업 ID를 한 줄로 알려 줘.

**3. Pick up in a new chat.** Open the same project folder. Paste the handoff line from step 2, then send this request. For a *different* bug, ask for a new work ID so its results stay separate.

**3. 새 대화에서 이어받으세요.** 같은 프로젝트 폴더를 열고 2단계에서 받은 한 줄을 붙여 넣은 뒤 아래처럼 요청하세요. *다른* 버그를 맡긴다면 그 결과를 따로 기록하도록 새 작업 ID를 요청하세요.

> Open that work ID in the saved atlas. Tell me the last recorded step. If there is a matching next step, tell me what to do and how to check it. If none is saved, say so. Label any new suggestion as your own.

> 방금 붙여 넣은 위치와 작업 ID로 기록을 열어 줘. 마지막으로 기록한 단계가 뭐였어? 이어서 할 단계가 저장돼 있으면 할 일과 완료 기준을 알려 줘. 맞는 다음 단계가 없으면 없다고 말해 줘. 새로 제안하는 일은 네 제안이라고 표시해 줘.

## Install

**처음 설치하기**

The CLI is the program you run by typing `cueatlas` in a terminal. To try it on your computer, you need Git, Python 3.12 or newer, and an internet connection for installation. The first exercise runs locally without an AI account or API key. Follow the block for your operating system, one line at a time. [Get Git](https://git-scm.com/downloads) · [Get Python](https://www.python.org/downloads/)

CLI는 터미널에 `cueatlas`라고 입력해 쓰는 프로그램입니다. 설치할 때는 Git과 Python 3.12 이상, 인터넷 연결이 필요합니다. 첫 실습은 AI 계정이나 API 키 없이 내 컴퓨터에서 할 수 있습니다. 아래에서 내 운영체제에 맞는 명령만 한 줄씩 실행하세요. [Git 다운로드](https://git-scm.com/downloads) · [Python 다운로드](https://www.python.org/downloads/)

### Windows (PowerShell)

Open **PowerShell** from the Start menu. Check the first two commands print version numbers and Python is at least 3.12. The remaining commands download the project, install the CLI in its own folder, and make it available in this window.

시작 메뉴에서 **PowerShell**을 여세요. 처음 두 줄에서 Git 버전과 Python 3.12 이상이 표시되는지 확인하세요. 나머지 줄은 프로젝트를 내려받고 전용 폴더에 CLI를 설치한 뒤, 이 창에서 `cueatlas` 명령을 쓸 수 있게 합니다.

```powershell
git --version
py -3 --version
git clone https://github.com/jaeyong-planner/cue-atlas.git
cd cue-atlas
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
$env:Path = "$PWD\.venv\Scripts;$env:Path"
cueatlas --help
```

### macOS or Linux

Open **Terminal**. Check the first two commands print version numbers and Python is at least 3.12. Then download and install the project.

**터미널**을 여세요. 처음 두 줄에서 Git 버전과 Python 3.12 이상이 표시되는지 확인한 뒤, 이어지는 명령으로 프로젝트를 내려받고 설치하세요.

```sh
git --version
python3 --version
git clone https://github.com/jaeyong-planner/cue-atlas.git
cd cue-atlas
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
cueatlas --help
```

**Ready?** If you see `usage: cueatlas` and a list of commands, installation worked. Stay in this window for the exercise. If Git or Python is missing, install it using the links above and reopen your terminal. In a later session, open the downloaded `cue-atlas` folder in a terminal and repeat just the line before `cueatlas --help` on Windows, or `. .venv/bin/activate` on macOS or Linux.

**설치 확인.** `usage: cueatlas`와 명령 목록이 보이면 성공입니다. 같은 창에서 아래 실습을 이어가세요. Git이나 Python 명령을 찾을 수 없으면 위 링크에서 설치한 뒤 터미널을 다시 여세요. 다음 날 다시 쓸 때는 내려받은 `cue-atlas` 폴더에서 터미널을 열고, Windows에서는 위의 `$env:Path` 줄만, macOS나 Linux에서는 `. .venv/bin/activate`만 다시 실행하면 됩니다.

## Quickstart

**첫 인계 실습**

Imagine two people checking different spreadsheets. The first person saves a two-step checklist. The second person finishes step one and asks what to do next. Copy the example as written into the same terminal, starting in the freshly cloned folder. The sample observations stand in for spreadsheet work you have already done.

서로 다른 표를 검수하는 두 사람을 떠올려 보세요. 첫 사람은 ‘단위 확인 → 결과 기록’이라는 순서를 저장합니다. 두 번째 사람은 자기 표에서 단위 확인을 마친 뒤 ‘이제 뭘 하지?’라고 묻습니다. 방금 내려받은 폴더에서 아래 예제를 그대로 실행하세요. 예제에 넣은 문장은 실제 사용자가 표를 확인한 뒤 남기는 기록에 해당합니다.

**1. Teach the first job.** Record two observations from a unit check, including the evidence for each one. Publish the verified sequence as a workflow.

**1. 첫 작업의 절차를 기록합니다.** 단위 검수의 두 단계에 각각 지시, 통과 기준, 실제로 확인한 결과를 남깁니다. `work publish`로 검증한 순서를 로컬 아틀라스에 저장해 재사용할 수 있게 합니다.

```sh
cueatlas init
cueatlas work observe JOB-1 --position 1 --title "Check units" --instruction "Compare the column unit with the source." --criterion "Both units match." --evidence "Confirmed both columns use kilograms."
cueatlas work observe JOB-1 --distinct --position 2 --title "Record result" --instruction "Write down the verified unit." --criterion "The result names the unit." --evidence "Recorded kilograms in the report."
cueatlas work publish JOB-1 --expected 2 --title "Unit review" --label "Unit review" --evidence "Checked the two-step sequence."
```

**2. Resume the procedure on a second job.** The first observation has the same instruction and completion criterion, so Cue Atlas can reuse its Cue and look up what followed it.

**2. 두 번째 작업에서 절차를 이어갑니다.** 이번 표의 단위는 그램입니다. 단위를 확인하는 지시와 통과 기준은 같으므로, 첫 단계의 Cue를 재사용해 그다음 할 일을 조회할 수 있습니다.

```sh
cueatlas work observe JOB-2 --position 1 --title "Check units" --instruction "Compare the column unit with the source." --criterion "Both units match." --evidence "Confirmed both columns use grams."
cueatlas work show JOB-2
```

**What success looks like.** In the last command’s output, look for `next_step`. Its `title` should be **Record result**. The second person now knows to write the unit in the report. The `criterion` field tells them how to check they are done.

**실습 성공 확인.** 마지막 명령의 출력에서 `next_step`을 찾으세요. 그 안의 `title`에 **Record result**(결과 기록)가 나오면 성공입니다. 두 번째 사람은 이제 보고서에 단위를 적으면 됩니다. 옆의 `criterion`에는 이 단계를 마쳤다고 판단하는 기준이 들어 있습니다.

**Try your own task.** Give it a new work ID in place of `JOB-1`. In each `work observe` command, write what to do under `--instruction`, what counts as done under `--criterion`, and what you actually saw under `--evidence`. You can write all three in Korean or English.

**내 작업에 적용하기.** `JOB-1` 자리에 새 작업 이름을 넣으세요. `work observe`에서 ‘할 일’은 `--instruction`, ‘끝났다고 볼 기준’은 `--criterion`, ‘실제로 확인한 결과’는 `--evidence`에 적습니다. 세 항목 모두 한국어나 영어로 작성할 수 있습니다.

By default these commands write to `./atlas/`. To work across sessions or projects, point each client at the same directory with `cueatlas --atlas PATH COMMAND`.

기본 저장 위치는 `./atlas/`입니다. 다른 세션이나 프로젝트에서 이어가려면 `cueatlas --atlas PATH COMMAND`의 `PATH`에 같은 아틀라스 디렉터리를 지정하세요.

## Design a handoff

**인계 절차 설계**

**1. Give each step one observable result.** Split “check the units and record the result” into two steps. The first passes when both units agree. The second passes when the report names the unit. Another agent can now tell exactly where to resume.

**1. 단계마다 눈으로 확인할 수 있는 결과를 하나씩 정하세요.** ‘단위를 확인하고 결과를 기록한다’를 두 단계로 나눕니다. 첫 단계는 원본과 표의 단위가 일치하면 통과하고, 둘째 단계는 보고서에 단위를 적으면 통과합니다. 그래야 다른 에이전트가 정확한 지점에서 이어받을 수 있습니다.

**2. Choose the next step by its required result.** Two imports can start with the same row check. One project keeps valid rows, while another rejects the whole file if any row fails. Record the verified result with `--outcome` and query with `--required-outcome`. If the response is `no_match`, leave the step open for a decision.

**2. 원하는 결과를 기준으로 다음 단계를 고르세요.** 두 프로젝트 모두 첫 단계에서 행을 검사하지만, 하나는 정상 행만 저장하고 다른 하나는 오류가 한 건이라도 있으면 파일 전체를 반려할 수 있습니다. 검증한 단계에는 `--outcome`으로 결과를 표시하고, 인계할 때는 `--required-outcome`으로 필요한 결과를 지정하세요. `no_match`이면 이 단계의 처리 방침을 확인할 때까지 인계를 보류합니다.

**3. Improve a known Cue and test the handoff on a fresh job.** When the method and success criterion still apply, use `work reinforce` to update the instruction under its existing key. On the next job, check both a supported continuation and an unsupported one. To measure savings, compare input tokens for the same task and model with the full history and with the Cue, including any follow-up reads or retries.

**3. 같은 방법은 기존 Cue에 보강하고 새 작업에서 인계를 점검하세요.** 방법과 통과 기준이 같으면 `work reinforce`로 기존 키의 지시를 개선합니다. 새 작업에서는 올바른 다음 단계가 나오는 경우와 미지원 요청에서 추천을 보류하는 경우를 모두 확인하세요. 토큰 절감량은 같은 모델과 작업에서 전체 이력을 전달했을 때와 Cue를 전달했을 때의 입력 토큰을 비교해 측정합니다. 추가 조회와 재시도에 쓴 토큰도 합산하세요.

## Architecture

**아키텍처**

```mermaid
flowchart TD
    CLI["cueatlas CLI"] --> Core["Shared Python core<br/>공통 Python 코어"]
    MCP["cueatlas-mcp · stdio"] --> Core
    Core --> Discovery["Find tasks and resolve Cues<br/>작업 검색 및 Cue 조회"]
    Core --> Learning["Record observations and publish workflows<br/>관찰 기록 및 절차 등록"]
    Core --> Runs["Start and resume runs<br/>실행 시작 및 재개"]
    Learning --> Gate["Version Gate<br/>버전 검사"]
    Gate --> Ledger["Local ledger and immutable revisions<br/>로컬 원장 및 버전 이력"]
    Discovery --> Ledger
    Runs --> Ledger
    Runs --> Checkpoints["Run checkpoints<br/>진행 지점 저장"]
```

| Concept<br>개념 | What it does<br>역할 |
| --- | --- |
| **Cue** | Gives one instruction a stable key such as `[[CHECK]]`. A host can read its summary first and resolve the body when needed.<br>하나의 지시를 `[[CHECK]]` 같은 고정 키로 식별합니다. 요약을 먼저 읽고 필요할 때 본문을 조회합니다. |
| **Route** | Orders the steps and the Cues each step requires. A route can declare choices, recommendations and retry paths.<br>단계의 순서와 필요한 Cue를 정합니다. 선택지, 권장 경로, 재시도 경로도 지정할 수 있습니다. |
| **Task** | Connects routes to a goal, prerequisite tasks, localized names and message references.<br>목표에 해당하는 경로, 선행 작업, 언어별 이름, 메시지 참조를 연결합니다. |
| **Version Gate** | Checks the expected revision, records evidence and commits the update under a writer lock. Earlier revisions remain readable.<br>수정의 기준 버전을 검사하고 쓰기 잠금 안에서 근거와 변경 사항을 저장합니다. 이전 버전도 조회할 수 있습니다. |
| **Run** | Pins a plan and records progress so another session can resume at the current step.<br>실행할 계획의 버전과 진행 지점을 저장해 다른 세션이 현재 단계에서 이어가게 합니다. |

Discovery supports exact keys, aliases, English word initials and Hangul initials. The bilingual access-review example finds the same task using `MSG-17`, `AR` or `ㄱㅎㄱㅌ`, then resumes a checkpoint with a recommended choice. [Walkthrough and sample commands](docs/task-workflows.md)

정확한 키, 별칭, 영문 단어의 머리글자, 한글 초성으로 작업을 찾을 수 있습니다. 권한 검토 예제에서는 `MSG-17`, `AR`, `ㄱㅎㄱㅌ` 중 어느 것으로 검색해도 같은 작업이 나옵니다. 저장한 단계에서 재개하면 권장 선택지도 확인할 수 있습니다. [권한 검토 예제와 명령어](docs/task-workflows.md)

Resolution budgets are measured in UTF-8 bytes. A host can request a small summary or a larger instruction body. Model token savings depend on the host prompt and workload. [Protocol and storage format](SPEC.md) · [Validation and measurements](VALIDATION.md)

조회 응답의 크기 한도는 UTF-8 바이트 기준입니다. 에이전트는 요약을 먼저 읽고 필요한 지시만 펼칠 수 있습니다. 실제 토큰 절감량은 모델에 보낸 프롬프트와 작업에 따라 달라집니다. [프로토콜과 저장 형식](SPEC.md) · [검증 결과와 측정 방법](VALIDATION.md)

## Connect an MCP client

**MCP 클라이언트 연결**

Configure your MCP client to launch a local stdio process. Set the executable to the installed `cueatlas-mcp` and pass `--atlas` followed by the absolute path to the atlas created above. For clients that accept an `mcpServers` configuration, replace both paths in this example.

MCP 클라이언트가 로컬 `cueatlas-mcp` 프로세스를 표준 입출력(stdio)으로 실행하도록 설정하세요. `mcpServers` 형식을 쓰는 클라이언트라면 아래 예제의 두 경로를 설치된 실행 파일과 앞서 만든 아틀라스의 절대 경로로 바꾸세요.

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

Windows 실행 파일은 `.venv\Scripts\cueatlas-mcp.exe`입니다. 서버는 읽기 전용으로 시작합니다. 클라이언트에서 `work_context`에 `{"work":"JOB-2"}`를 전달하면 빠른 시작 예제의 다음 단계가 반환됩니다. 관찰 결과나 진행 지점도 저장하려면 서버 실행 인수에 `--allow-writes`를 추가하세요.

## Checking earlier runs

**이전 완료 기록 확인**

When `guide` returns `completed`, the run still matches the current workflow and source anchors. After instructions or steps change, look for `start_run`. If Git sources are unavailable or changed, follow `configure_sources` or `review_inputs` first. Earlier completions remain in `previous_runs`.

`guide`는 현재 절차와 원문이 일치하는 실행만 `completed`로 안내합니다. 지시나 단계가 바뀌면 `start_run`, Git 원문 경로가 없으면 `configure_sources`, 원문이 바뀌면 `review_inputs`를 안내합니다. 이전 완료 기록은 `previous_runs`에서 확인할 수 있습니다.

## Project status

**프로젝트 상태**

The v0.7.1 release passed all 12 acceptance cases across three sample projects. We also measured next-step lookup speed. In a local Windows benchmark with 256 workflows, 95% of lookups finished within 16.31 ms on v0.5, down from 86.20 ms on v0.4. We still need more evidence from everyday use, especially on handoff accuracy and input tokens when people describe familiar work in unfamiliar words. [Benchmarks and test conditions](VALIDATION.md)

v0.7.1은 예제 프로젝트 3개의 인수 테스트 12건을 모두 통과했습니다. 다음 단계의 조회 속도도 측정했습니다. 워크플로우 256개를 등록한 로컬 Windows 환경에서 조회의 95%가 끝나는 시간은 v0.4의 86.20ms에서 v0.5의 16.31ms로 줄었습니다. 더 개선하려면 실제 사용 사례가 필요합니다. 특히 익숙한 일을 낯선 표현으로 요청할 때도 다음 단계를 정확히 찾는지, 그 과정에서 입력 토큰이 얼마나 드는지 확인하고 싶습니다. [성능 측정 결과와 시험 조건](VALIDATION.md)

The default branch contains the **v0.7.1 reference implementation** for explicit workflow discovery, learning from observed work and resumable handoffs. A separate draft PR evaluates semantic matching for unfamiliar wording. In one synthetic repeat, the experimental matcher treated an odd-row filter as a valid-row filter. Its deployment review is still open. [Experimental implementation and results](https://github.com/jaeyong-planner/cue-atlas/pull/1)

기본 브랜치의 **v0.7.1 참조 구현**은 등록된 키로 작업 찾기, 관찰한 절차 저장, 중간 단계 인계를 지원합니다. 처음 보는 표현을 의미로 연결하는 기능은 별도 PR에서 검토 중입니다. 합성 테스트에서는 ‘홀수 행만 남기기’를 ‘유효한 행만 남기기’로 잘못 연결한 사례가 있었습니다. [실험 구현과 평가 결과](https://github.com/jaeyong-planner/cue-atlas/pull/1)

## Development

**개발 및 테스트**

Install the test dependencies from the checkout, then run the unit tests and linter.

저장소 폴더에서 테스트 의존성을 설치하고 단위 테스트와 린터를 실행하세요.

```sh
python -m pip install -e ".[test]"
python -m pytest -q
python -m ruff check src tests
```

## License

**라이선스**

Released under the [MIT License](LICENSE). Retain the copyright and permission notices in copies or substantial portions.

MIT 라이선스로 배포합니다. 소프트웨어의 사본이나 상당 부분을 배포할 때는 저작권 및 이용 허락 고지를 함께 포함하세요. [라이선스 전문](LICENSE)

## Feedback

**의견과 추천**

If Cue Atlas helped your next agent pick up where you left off, please give the repository a **GitHub Star ⭐**. Know an open-source project we could learn from? Send me its link and the feature worth trying. I’d also love to hear what you changed for your own workflow, or where a handoff went wrong. [good1621@gmail.com](mailto:good1621@gmail.com)

Cue Atlas 덕분에 다음 에이전트가 하던 일을 잘 이어받았다면 저장소에 **GitHub Star ⭐**를 부탁드립니다. 참고할 만한 오픈소스가 있다면 링크와 함께 어떤 기능을 써 보면 좋을지 추천해 주세요. 내 작업에 맞게 바꿔 쓴 경험이나 인계가 어긋난 사례도 환영합니다. 언제든 편하게 연락 주세요. [good1621@gmail.com](mailto:good1621@gmail.com)
