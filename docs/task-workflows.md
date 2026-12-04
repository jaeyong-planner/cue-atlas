# Find a task and resume its workflow / 작업을 찾아 이어가기

From the repository root, install Cue Atlas using the README. You need Git and a fresh atlas. The example source is committed at `examples/access/policy.md`.

README의 설치 절차를 마친 뒤 저장소 루트에서 실행합니다. 예제는 Git에 커밋된 권한 정책 문단을 가리킵니다.

```console
cueatlas init
cueatlas --sources . link ACCESS-RULE examples/access/policy.md access-rule --summary "Access policy" --evidence "Reviewed both role decisions"
cueatlas route add ACCESS-REVIEW --summary "Check permissions" --label "Access Review" --label "권한 검토" --from examples/access/steps.json --evidence "Verified check order"
cueatlas route add DECIDE --summary "Choose a review path" --from examples/access/choices.json --evidence "Reviewed both choices"
cueatlas task add TASK-41 --summary "Verify the roles" --route ACCESS-REVIEW --evidence "Registered prerequisite"
cueatlas task add TASK-42 --summary "Review and report" --route DECIDE --needs TASK-41 --origin MSG-17 --label "Access Review" --label "권한 검토" --label "Revisión de acceso" --label "アクセス確認" --evidence "Linked the request"
cueatlas find "ㄱㅎㄱㅌ" --kind task
cueatlas find AR --kind task
cueatlas find MSG-17 --kind task
cueatlas --sources . guide MSG-17
cueatlas task assemble TASK-42
cueatlas --sources . run start TASK-42
```

Copy the returned `id` in place of RUN_ID. Each pass or failure records the observation you supply. Perform the actual check before reporting its result. The example below assumes the first two checks succeeded. / 반환된 실행 ID를 RUN_ID 자리에 넣으세요. 실제로 검사를 수행한 후 본인이 관찰한 근거를 기록합니다. 다음은 처음 두 검사에 성공한 예입니다.

```console
cueatlas --sources . run pass RUN_ID --expected 0 --evidence "Implemented both role checks"
cueatlas --sources . run pass RUN_ID --expected 1 --evidence "Observed guest refusal and editor success"
cueatlas --sources . run show RUN_ID
cueatlas --sources . run pass RUN_ID --expected 2 --choice STANDARD --evidence "Both role checks passed"
```

Step 3 offers STANDARD (go to step 5) and DETAILED (go to step 4). If the final check fails, record `run fail RUN_ID --expected 3 --evidence "…"` with the same global `--sources .` flag. The run returns to step 3 and recommends DETAILED with its authored reason. Both choices remain available. A recommendation selects nothing until a caller records a choice and evidence. Excess failures pause for a local operator's `run retry`.

3단계에서 일반 검토 또는 상세 검토를 선택합니다. 마지막 검사에 실패해 이 단계로 돌아오면 상세 검토를 추천하고 이유를 표시합니다. 선택과 근거, 실패 후 돌아간 위치는 이력에 남습니다. 같은 문단이 이동하면 위치를 다시 찾고, 원문이 달라지거나 사라지면 새 근거로 다시 확인해야 합니다.

## A different LLM session / 다른 LLM 세션에서

Configure a stdio MCP host to launch `cueatlas-mcp --atlas ABSOLUTE_ATLAS_PATH --sources ABSOLUTE_GIT_ROOT`. Add `--allow-writes` only for sessions authorized to record progress. In another host with the same atlas and source checkout:

Start with `task_context(query="MSG-17")`. It returns the next action, a choice of matching tasks or runs, or the saved step with recommendations. The same read-only call works before and after handoff. / 메시지 ID만 알고 있다면 이 호출 하나로 시작하세요.

For lower-level access:

1. `find_tasks(query="MSG-17")` or `find_tasks(query="AR")` returns compact candidates. Resolve collisions by selecting an exact key.
2. `assemble_task(key="TASK-42", limit=5)` returns prerequisite-first steps with Cue references.
3. `list_runs()` finds saved run IDs. `resume_run(run_id=…)` returns the current criterion, pinned versions, source status, recent evidence, choices and recommendation.
4. `record_step(run_id=…, expected=…, passed=true, choice="DETAILED", evidence=…)` records a result in a write-enabled session. Use `run_history` for older decisions.

작업 번호, 메시지 참조, 언어별 별칭은 같은 Task를 찾는 진입점입니다. 같은 사전과 Git 원본을 사용할 수 있는 CLI·MCP 호스트끼리 이어집니다. 다른 기기에서는 원본 Git 커밋과 실행 체크포인트 파일도 함께 전달해야 합니다. 메신저 메시지를 Task로 등록하는 과정은 명시적이며, 메신저 계정 접근이나 자동 수집은 필요하지 않습니다.

## Retiring a superseded run / 교체된 실행 닫기

After a policy or task criterion changes, use `cueatlas run close RUN_ID --expected SEQ --evidence "Replaced after policy review"`. Supply the sequence shown by `run show`. This local operator action preserves history and stops guides from returning the old run. Start the reviewed Task again to pin the revised inputs. Updating only translated labels or message origins leaves existing runs usable.

정책이나 완료 기준이 바뀌면 기존 실행을 닫은 근거를 남기고 새로 시작합니다. 별칭이나 메시지 참조만 바꾼 경우에는 진행 중인 단계에서 이어갑니다. Task 개정에서 생략한 별칭·메시지 참조·선행 작업은 보존되며, 의도적으로 비울 때는 `--clear-labels`, `--clear-origins`, `--clear-needs`를 사용합니다.
