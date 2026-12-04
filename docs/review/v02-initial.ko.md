# Cue Atlas v0.2 독립 리뷰 (`4a4d41b`)

**판정: PASS (조건부)**

정적 검토만 했고 테스트는 실행하지 않았습니다. 22 pytest·Ruff·Promptfoo 5건은 제공된 이전 클론의 증거이며, 새 실행 증거는 첨부되지 않았습니다. 문서화된 README·`docs/task-workflows.md` 흐름을 코드로 추적한 결과 서술과 일치합니다. 계획 위치 3→5/4, 실패 후 3단계 복귀와 DETAILED 추천, seq 충돌 거부, 읽기 전용 차단이 모두 맞습니다.

## Blocker
없음.

## Important follow-ups (공개 릴리스 전 권장)

1. **정확한 메시지 참조가 접두 충돌로 모호해짐** — `discovery.ranked`, `Runs.guide`
   - `MSG-17` 조회 시 다른 Task의 `MSG-170`이 접두 일치(rank 2)로 함께 잡힙니다. `guide`는 `len(hits) != 1`만 보므로 `select_task`를 반환합니다.
   - 수용 조건: 최고 순위가 정확 일치(rank ≥4)이고 그 순위에 후보가 하나면 그 Task로 진행하고, `MSG-17`/`MSG-170` 공존 테스트를 추가합니다.

2. **차단된 실행을 닫을 방법이 없음** — `Runs.view`, `Runs.guide`, `Runs.start`
   - 핀 버전이나 원본이 바뀌면 "새 실행 시작"이 유일한 경로인데, 이전 실행은 계속 `active`로 남습니다. 이후 `task_context`는 항상 `select_run`을 반환하고, `listing`에는 차단 여부가 없습니다.
   - 수용 조건: 근거를 남기는 운영자 종료(또는 대체) 상태를 추가하고, 드리프트 → 새 실행 후 `guide`가 새 실행으로 바로 안내하는 테스트를 둡니다.

3. **메타데이터만 바꿔도 실행이 무효화됨** — `Runs.view`의 `changed`, `cli.execute`의 `task add`
   - 진행 중인 Task에 origin이나 label을 추가하면 Task 버전이 올라 실행이 영구 차단됩니다. 또한 `task add --expected N`은 `gate`/`link`와 달리 기존 labels·origins·needs를 보존하지 않아, 빠뜨리면 조회 진입점이 조용히 사라집니다.
   - 수용 조건: routes·needs가 같은 개정은 실행을 막지 않거나, 이 동작을 SPEC에 명시합니다. Task 개정은 생략된 필드를 보존하거나 명시적 삭제를 요구합니다.

4. **쓰기 잠금 안에서 Git 프로세스를 과다 실행** — `sources.locate`, `Runs.view`, `Runs.record`
   - `view`는 현재 단계가 아니라 계획 전체의 앵커 Cue마다 Git을 4번 실행하고, `record`는 `view`를 두 번 호출합니다(Cue당 8번). 이 작업이 `.write.lock`(타임아웃 10초) 안에서 돌아, 앵커가 많으면 Windows에서 다른 기록자가 타임아웃될 수 있습니다.
   - 수용 조건: `view`당 HEAD를 한 번만 해석하고 (commit, path) 단위로 캐시하거나 배치 처리합니다. `record` 내 두 번째 `view`는 결과를 재사용하고, 앵커 N개에 대한 호출 수 상한 테스트를 둡니다.

## Optional

- `--sources` 누락(`unverified`)이 `review_inputs`와 "refresh the source anchors" 오류로 표시되어 실제 드리프트와 구분되지 않습니다. 설정 누락 전용 action과 메시지를 권장합니다.
- `model.dependencies`가 `criterion`과 choice의 `label`/`reason` 안의 `[[...]]`를 검증하지 않아 SPEC의 "text or steps" 규칙과 어긋납니다.
- `Anchor.commit`은 저장만 되고 `inspect`에서 쓰이지 않습니다. 정보용임을 SPEC에 명시하거나 존재 검증을 추가하세요.
- `start_run` docstring은 "exact Route key"라고 하지만 Task도 받습니다.
- VALIDATION.md의 Promptfoo 설명에 `readonly-run` 케이스가 빠져 있습니다.
- 잠금 없는 판독(`events`, `load`)과 `os.replace`가 Windows에서 겹치면 일시적 `PermissionError`가 날 수 있습니다. 코드만으로는 확정하지 못했으니 동시 판독·기록 테스트로 확인하고, 필요하면 짧은 재시도를 넣으세요.
- `listing`과 `guide`는 호출마다 모든 실행 파일을 이력까지 읽습니다. 실행이 쌓이면 요약 인덱스를 고려하세요.

## 근거 요약

다국어 탐색(NFKC 정규화, 초성, 영문 이니셜), 선행 Task 조립, 순환 거부, 추천 규칙, 핀 버전 검증, 원자적 체크포인트는 코드상 SPEC과 일치합니다. 위 1–4는 데이터 손상 없이 호스트의 추가 선택이나 재시작으로 우회할 수 있어 blocker로 보지 않았습니다. 다만 `task_context` 한 번으로 이어간다는 핵심 약속을 운영 환경에서 약화시키므로 릴리스 전 수정을 권합니다. v0.2는 VALIDATION.md가 스스로 밝히듯 아직 독립 인증되지 않았고, lockfile이 생략되어 의존성 재현성은 검토하지 못했습니다.