**최종 판정: PASS** (리비전 52dfcca, da714c6 이후 다섯 가지 후속 수정 모두 통과)

diff에 수정 목록이 따로 없어 동작 단위로 다섯 개로 묶었고, SPEC.md와 테스트 변경은 해당 수정의 근거로 함께 보았습니다.

| # | 수정 | 판정 | 정적 검증 결과 |
|---|------|------|------|
| 1 | 정확 검색과 광범위 검색 분리 (`atlas.py` `discover`) | PASS | 정확 키 단축 경로가 `prefer_exact`일 때만 적용되어, 광범위 검색은 정확 키를 맨 앞에 두고 다른 종류의 부분 일치도 반환하며, `guide`는 다른 종류의 키 `AR`에 가려지지 않고 Task `FIRST` 하나로 좁혀집니다. |
| 2 | 실행 파일이 아닌 이름 무시 (`runs.py` `listing`) | PASS | 32자리 16진수가 아닌 파일명만 건너뛰고 유효한 이름의 `load`는 예외 처리로 감싸지 않아, 손상된 정상 체크포인트는 여전히 오류로 드러납니다. |
| 3 | 작은 예산 존중 (`SummaryBudgetError`, `increase_budget`) | PASS | 예산을 몰래 늘리지 않고 요약 전체의 정확한 UTF-8 바이트 수를 `minimum_budget`으로 돌려주며, 이 값으로 재시도하면 통과하고, `ValueError` 하위 클래스라 `guide` 외 호출자의 동작은 그대로입니다. |
| 4 | `search_cues` 설명 문구 (`server.py`) | PASS | 새 문구(키, 번역 라벨, 초성/이니셜, 부분 일치 순위)가 `discover`와 `ranked`의 실제 동작과 일치합니다. |
| 5 | `.gitignore`에 `/atlas/` 추가 | PASS | 루트에 고정된 디렉터리 패턴이라 기본 런타임 atlas 폴더만 제외하고 `src/cueatlas/atlas.py`에는 영향이 없습니다. |

**유지관리자가 실행한 것 (제가 재현하지 않음)**
- 동일 커밋의 깨끗한 클론에서 Python 3.12와 잠금 의존성으로 pytest 29건, Ruff, 로컬 Promptfoo 5/5가 모두 통과했습니다.
- 커밋 훅의 Semgrep/Trivy/Gitleaks 결과는 0건입니다.
- Git 서브프로세스 수는 기준 16회에서 최종 4회로 줄었습니다.

**제가 정적으로 확인한 것 (명령 실행 없음)**
- 제공된 diff와 `atlas.py`, `runs.py`, `discovery.py`, `model.py`, `server.py`, `tests/test_navigation.py` 전문을 읽고 위 경로를 추적했습니다.
- `sources.py`와 `cli.py`는 제공되지 않아, 16 대 4 수치와 CLI 인자 연결은 독립적으로 확인하지 못했습니다.

**차단 사유가 아닌 테스트 공백**
- 수정 2: 유효한 이름의 체크포인트가 손상된 경우 오류가 드러나는지는 코드로만 확인되며, 이를 고정하는 테스트는 없습니다.
- 수정 3: `increase_budget`는 CLI `guide`로만 테스트되고 MCP `task_context` 경로는 테스트되지 않습니다.