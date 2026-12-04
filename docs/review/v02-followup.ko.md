# Cue Atlas v0.2 후속 리뷰 — `da714c6`

**판정: PASS (정적 코드 검토 기준, 해당 흐름에 남은 차단 결함 없음)**

제공된 스냅샷을 읽기만 했고, 아무것도 실행하지 않았습니다. 이 리비전의 pytest는 아직 진행 중이므로, 그 완료가 릴리스 전에 남은 유일한 조건입니다.

## 기존 지적 4건 처리 결과

| # | 지적 | 판정 | 근거 |
|---|---|---|---|
| 1 | 정확한 origin이 접두 일치에 가려짐 | 해결 | `discovery.py` `ranked()`는 정확 일치(4)를 접두 일치(2)보다 높게 매기고, `prefer_exact`이면 최고 순위만 반환합니다. `runs.py` `guide()`가 이 옵션을 쓰며, 정확 일치가 여럿이면 `select_task`를 돌려줍니다. |
| 2 | 오래된 실행을 닫을 수 없음 | 해결 | `runs.py` `close()`는 `inputs()`를 거치지 않아 드리프트 상태에서도 닫힙니다. 순번 검사와 이력 보존이 있고, `guide()`는 `closed`를 활성 목록에서 뺍니다. 닫힌 실행에 `record()`를 하면 거부됩니다. MCP에는 노출되지 않아 로컬 운영자 전용입니다. |
| 3 | Task 부분 수정 시 데이터 손실·실행 무효화 | 해결 | `cli.py` `execute()`가 생략된 `labels/origins/needs`를 이전 문서에서 보존하고, `--clear-*`는 상호 배타 그룹입니다. `runs.py` `inputs()`는 Task의 `labels/origins/version`만 다르면 변경으로 보지 않습니다. `summary/needs/routes` 변경은 `review_inputs`가 됩니다. |
| 4 | record 중 Git 명령 중복 | 해결 | `sources.py` `inspect_many()`는 HEAD를 한 번 읽고 경로별로 한 번만 파일을 읽습니다. `record()`는 `inputs()`를 한 번 계산해 두 `view()`에 재사용합니다. |

## 추가 확인 항목

- **결정 문구 참조:** `model.py` `dependencies()`가 criterion과 choice의 label·reason까지 검사합니다.
- **소스 미설정 안내:** `guide()`는 `unverified`가 있으면 `configure_sources`를 우선 반환하고, `start()`와 `record()`도 같은 오류를 먼저 냅니다.
- **교차 종류 검색:** `atlas.py` `discover()`의 정확 키 지름길은 종류가 일치할 때만 적용되어, 같은 이름의 Cue가 Task 검색을 가리지 않습니다.
- **다국어 탐색:** 쿼리와 라벨이 같은 `fold()`(NFKC+casefold)를 거쳐 한글 초성, 영문 머리글자, 스페인어·일본어 라벨이 일관되게 맞습니다.
- **추천과 문서 예제:** `view()`의 `after_failure`/`default` 선택과 `tasks.py`의 단계 오프셋 변환이 `docs/task-workflows.md`의 3→5, 3→4, 실패 시 3 복귀와 일치합니다.

## 현재의 경미한 결함 (비차단)

1. `--kind` 없는 `cueatlas find AR`은 동명 키 문서 하나만 반환해 다른 종류의 일치 항목을 가립니다. SPEC의 "다른 종류의 키가 Task를 가리지 않는다"는 문장은 Task 지정 경로에서만 성립합니다.
2. `runs.py` `listing()`은 `runs/`에 규칙 밖 `*.json`이 하나라도 있으면 예외를 내어 `guide` 전체가 실패합니다.
3. `guide`의 기본 예산 4096은 Cue가 매우 많은 단계에서 요약 최소치에 못 미쳐, 안내 대신 오류가 날 수 있습니다. `record()`는 16384를 써서 안전합니다.
4. `server.py` `search_cues`의 설명("literal text")이 실제 순위 검색과 다릅니다.
5. `.gitignore`에 README 예제가 만드는 기본 `atlas/`가 없습니다.

## 향후 확장 관찰 (결함 아님)

- `events()`가 호출마다 원장 전체를 다시 파싱하고, `listing()`이 모든 실행 파일을 읽어 비용이 선형으로 늘어납니다.
- 한두 글자 쿼리는 부분 일치가 많아지며, 초성의 접두 일치는 지원하지 않습니다.
- Route나 Cue는 라벨만 고쳐도 실행이 차단됩니다. SPEC에 적힌 범위와는 일치합니다.

## 실행 증거 구분

- **유지관리자 보고(본 리뷰가 검증하지 않음):** Promptfoo 5건, Ruff, Semgrep·Trivy·Gitleaks 0건.
- **미완료:** 이 리비전의 pytest. 스냅샷을 세어 보면 수집 항목은 29개(함수 21개)로 보이며, "22건"은 이전 클론의 수치라 이 리비전의 근거가 되지 못합니다.

조직 지침의 AIOS 연동은 수행하지 않았습니다. 읽기 전용 리뷰이고 쓰기가 금지되어 있어서이며, 이 결과를 AIOS 이력에 남기려면 대상 경로를 알려주세요.