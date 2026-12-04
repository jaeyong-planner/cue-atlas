## 판정: REJECT (범위가 좁은 재작업, 구현 자체는 의도 충족)

정적 검토만 했고, 테스트·설치·토큰 계수는 직접 실행하지 않았습니다.

### 차단 사항

**1. 효율 수치의 기준선이 라벨과 다름 — `eval/budget.py: main()`, `VALIDATION.md` "Context size"**
- `baseline = title + atlas.resolve(current, keys, 2000)["text"]`는 본문만이 아니라 `[[KEY]] summary` 헤더 4줄을 포함합니다. 표의 라벨은 "Full bodies of all four Cues"입니다.
- 표의 204 − 174 = 30은 인덱스 4줄과 개행의 크기이므로, 기준선에는 약 29토큰의 헤더가 들어 있습니다.
- 본문만의 기준선은 약 145토큰, 절감은 약 39%로 추정됩니다(제 추정이며 측정값 아님). 공개 수치 48.9%는 라벨 기준으로 과대 표시입니다.
- 소유자가 효율 주장의 범위를 명시적으로 요구했으므로 차단으로 봅니다. 수정은 라벨을 "키·요약 포함 Resolve 출력"으로 바꾸거나, 본문 전용 기준선을 추가해 수치를 다시 내는 것입니다.

**2. 저장소 내 검증 기록이 다른 커밋을 가리킴 — `VALIDATION.md` "Verified candidate"**
- 기록 대상은 `0cc5600`이고 검토 대상은 `d412b71`입니다. 두 커밋의 차이는 번들에 없습니다.
- 운영자의 별도 실행 기록이 `d412b71`을 대상으로 한다는 확인이 있으면 해소됩니다. 그 전에는 클린 클론 재현성을 이 스냅샷의 사실로 인정할 수 없습니다.

### 충족 확인 (코드 근거)

- **태그라인**: `README.md`, `pyproject.toml`, `BRIEF_ECHO.md`에 동일하게 있습니다.
- **Cue `[[KEY]]`**: `model.py`의 `KEY`/`REF`/`reference()`/`refs()`가 문법, 64자 제한, 기형 참조 거부를 처리합니다.
- **Resolve**: `Resolve.render()`가 요약을 먼저 예약한 뒤 요청 순서대로 본문을 확장하고, `units`는 출력 텍스트의 바이트 수와 일치합니다. README의 30/160 예시도 산술상 맞습니다.
- **Route**: `Atlas.route()`가 단계별 예산으로 순서대로 렌더링하고, 탐색은 `Atlas.index(kind="route", query=…)`와 MCP `get_route`가 맡습니다.
- **Version Gate**: `VersionGate.record()`가 증거를 필수로 받고, 기대 버전 불일치를 거부하며, `history/KEY.vN.md`를 보존합니다. `Atlas.snapshot(history=True)`가 다이제스트와 참조를 재검증합니다.
- **어댑터**: CLI와 stdio MCP가 같은 코어를 쓰며, 쓰기는 `--allow-writes`가 있을 때만 됩니다.
- **라이선스**: MIT, 2026 Jaeyong Jeong, 모든 `.py`의 SPDX 헤더, README 재사용 고지가 있습니다.
- **내부 식별자**: 발견하지 못했습니다. 참조 도구는 모두 공개 OSS입니다.

### 측정과 가정의 구분

- **측정(운영자 주장, 미확인)**: 174/89/204 토큰, 16개 테스트 통과, 스캐너 결과. 테스트 개수 16과 백분율 산술은 코드와 일치합니다.
- **가정**: `SPEC.md`의 "바이트 단위가 토크나이저를 보수적으로 예산화한다"는 측정 없는 설계 가정입니다. 부록이 문자 기반 추정을 허용하므로 수용하되, "가정"이라고 적기를 권합니다.
- **적절히 한정됨**: 전체 본문이 필요할 때의 +30토큰 불리함, 모델 과제 성공률과 실사용 절감 미측정은 명시되어 있습니다.

### 비차단 개선

- **strict 모드 확인**: `cli.py: execute()`와 `atlas.py: decode()`가 `strict=True` 모델에 dict 형태의 `steps`를 넘깁니다. pydantic strict 모드가 이를 받는지 정적으로 확신하지 못했습니다. `test_adapters`가 이 경로를 지나므로 `d412b71` 실행 기록으로 확인하면 됩니다.
- **의존성 하한**: `filelock>=4.2.1`이 실제로 존재하는 버전인지 확인하지 못했습니다. 클린 설치 기록으로 확인이 필요합니다.
- **내부 절차 문구**: `BRIEF_ECHO.md`(테스트가 존재를 강제)와 "acceptance remains pending", "private remote clone" 문구는 공개 시점에 낡은 정보가 됩니다. 공개 게이트 전에 정리하세요.
- **SPDX 범위**: `.md`, `.yaml`, `.json`, `pyproject.toml`에는 헤더가 없습니다. REUSE 규격 준수를 뜻한 것이라면 보완이 필요합니다. `pyproject.toml`에 `authors`도 없습니다.
- **Route 탐색**: 키와 요약의 단일 부분 문자열 매칭뿐이라 다단어 질의("review table")는 실패하고, 단계 제목은 검색되지 않습니다.
- **Windows 동시성**: 읽기는 잠금 없이 하므로, `atomic()`의 `os.replace`가 읽기와 겹치면 일시적 `PermissionError`가 날 수 있습니다.
- **튜토리얼**: 기본 `atlas/`가 클론 안에 생기는데 `.gitignore`에 없습니다. "새 디렉터리에서 실행" 안내는 `examples/` 상대 경로와 맞지 않습니다. `cueatlas index`는 색인을 만드는 것이 아니라 조회만 합니다.
- **입력 필터**: `model.py`의 `BLOCK`/`safe()`는 이메일 형태와 Cf 문자(ZWJ 이모지 등)를 일괄 거부해 정상 내용도 막을 수 있습니다. 한계는 SPEC에 적혀 있습니다.

### 재심 조건

차단 1을 수정하고 `d412b71` 이후 커밋에 대한 실행 기록을 제시하면 PASS가 가능합니다.