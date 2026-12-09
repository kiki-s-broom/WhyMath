# 관문 ④ — 네 번째 단원 드라이런 diff 측정 (S73 · 게이트 본체)

> **판정: 미통과 — no-go** (바뀐 165줄 전부 코어 갭 — 그중 코어 코드만 91줄 · 기준 20줄 초과 · 단원 갭 0줄 · 그 외 0줄). 4단계(파일럿)로 가지 않고 **S61~S73을 반복**한다(지시문 「판정」 줄: 첫 줄 "아니오" → S61~S73 반복, 코어 갭 20줄 이하일 때만 "조건부").
>
> AI 회귀 720(④)은 끝까지 돌았고 차단 지표 M4·M5가 미달이다(세 단원도 같은 러너에서 미달이었다 · M5는 기존보다 많다). 이 판정은 바뀌지 않는다 — 본체 줄은 diff 줄 수만 본다.

- 판정일: 2026-12-09 · 판정 세션: S73(자동 실행)
- 시작 커밋(S73 브랜치를 딴 main): `784475369`
- 판정 기준 커밋: 작업 브랜치 `claude/dazzling-ramanujan-ypbouv`의 `12dd2e09c` (PR #2098 머지 전 · 미머지 근거임을 밝혀 둔다)
- 단원: `poly_muldiv`(다항식의 곱셈과 나눗셈 · 접두 `PM-` · 30문항). 지시문의 `poly_calc`·`PC-`와 같은 단원이다(봉인 판 `golden/PREREG.md` 1번 줄 · DECISIONS_AUTO S71).

## 1. diff 원문 (지시 ⑥)

명령: `git diff --stat 784475369 12dd2e09c -- '*.py' '*.dart'`

>  src/backend/golden/core/grade.py            | 18 +++++++-
>  src/backend/golden/core/sim/errors.py       | 70 +++++++++++++++++++++++++++++
>  src/mobile/lib/golden/golden_api.dart       |  3 +-
>  tests/golden/test_api_units.py              |  6 +--
>  tests/golden/test_app_pair_guide.py         |  6 +++
>  tests/golden/test_core_grade.py             |  7 +++
>  tests/golden/test_engine.py                 |  3 +-
>  tests/golden/test_golden_path.py            |  8 ++--
>  tests/golden/test_mixed_session.py          |  3 +-
>  tests/golden/test_s47_unit_confusion.py     | 13 +++---
>  tests/golden/test_s68r1_characterization.py | 11 +++--
>  tests/golden/test_sim_nightly_workflow.py   | 15 ++++---
>  tests/golden/test_unit_switch.py            |  2 +-
>  13 files changed, 135 insertions(+), 30 deletions(-)

바뀐 줄(더한 줄 + 지운 줄) = **165줄**. 단원 폴더 5파일(`units/poly_muldiv/` — `unit.yaml`·`problems.json`·`misconceptions.json`·`error_rules.yaml`·`glossary.md`)과 출처 파일은 `.py`/`.dart`가 아니라 이 숫자에 들지 않는다.

## 2. 바뀐 줄마다 분류 (지시 ⑦)

분류 정의는 지시문 그대로다 — **코어 갭**: core가 이 단원을 받으려면 바뀌어야 했던 줄(비교기·파서·프롬프트 가정) / **단원 갭**: `unit.yaml`에 필드가 없어서 코드로 쓴 줄 / **그 외**: 단원 무관 버그.

| # | 파일 · 위치 | 줄 | 무엇이 바뀌었나 | 분류 | 이유 |
| --- | --- | --- | --- | --- | --- |
| 1 | `core/grade.py` 104~106행 | 5 | 파싱 허용 문자 `x`만 → 영문 소문자 전부 | 코어 갭 | 30문항 중 17문항의 답에 `a`·`b`·`y`·`m`·`n`이 있어 정답도 오답으로 채점됐다(파서 가정) |
| 2 | `core/grade.py` 202~214행 | 13 | 공개 함수 `parse_unevaluated` — 문항 식을 계산하지 않은 구조로 읽기 | 코어 갭 | 아래 3이 식 모양(괄호)을 봐야 한다 · 주입기는 옛 모듈을 직접 import하지 못하므로(검사 `test_injector_imports_no_llm_loader_or_network`) 채점기를 거친다 |
| 3 | `core/sim/errors.py` 899~964행 | 66 | 다항식 식 구조 주입기 연산 3개(`pm_first_only`·`pm_negative`·`pm_exponent_product`) | 코어 갭 | 기존 연산은 일차식·연립·부등식 세 구조만 안다 — 규칙 언어(`error_rules.yaml`)로는 새 구조의 틀린 답을 만들 수 없다(DESIGN §5 예측 1) |
| 4 | `core/sim/errors.py` 1028~1031행 | 4 | 연산 표 `OPERATIONS`에 3개 등록 | 코어 갭 | 3과 같음 |
| 5 | `src/mobile/lib/golden/golden_api.dart` 63~64행 | 3 | 식 입력 안내 「x를 쓴 식으로…」 → 「문제에 나온 문자를 써서…」 | 코어 갭 | 앱 화면 캡처로 발견 — x 아닌 문자의 17문항에서 틀린 안내(프롬프트·화면 가정) |
| 6 | `tests/golden/test_golden_path.py` 11~23행 | 8 | e2e 단원 목록을 손으로 적은 3개 → 단원 폴더에서 자동 발견 | 코어 갭 | 지시 ③ 「4단원 자동 parametrize 확인 — 안 되면 첫 번째 코어 갭」 그대로 |
| 7 | `tests/golden/test_api_units.py` 73·96·99행 | 6 | 「단원 3개」 단언 → 폴더 수 | 코어 갭 | 단원 수 고정(6과 같은 부류) |
| 8 | `tests/golden/test_engine.py` 311행 | 3 | 옛 스냅숏과 단원 집합이 같아야 함 → 스냅숏 뒤 생긴 폴더만 더해짐 허용 | 코어 갭 | 단원 목록 고정 |
| 9 | `tests/golden/test_mixed_session.py` 121행 | 3 | 세션 단원 목록 고정 → 폴더 + `mixed` | 코어 갭 | 단원 목록 고정 |
| 10 | `tests/golden/test_s47_unit_confusion.py` 69·117~121·207행 | 13 | 용어집·남의 단원 용어 검사를 3단원 고정 → 스냅숏 단원은 그대로 비교, 나머지는 폴더 전부 | 코어 갭 | 단원 목록 고정 |
| 11 | `tests/golden/test_s68r1_characterization.py` 90~116행 | 11 | 특성화 스냅숏 비교를 스냅숏에 있는 단원으로 한정 | 코어 갭 | 단원 목록 고정 |
| 12 | `tests/golden/test_sim_nightly_workflow.py` 65~113행 | 15 | 야간 스모크 360 = 120×3 → 480 = 120×4 | 코어 갭 | 단원 수 고정(워크플로 yml도 같이 바뀜 — 3절) |
| 13 | `tests/golden/test_unit_switch.py` 61행 | 2 | 단원 집합 `==` → `>=` | 코어 갭 | 단원 목록 고정 |
| 14 | `tests/golden/test_core_grade.py` 220~226행 | 7 | 새 회귀 테스트: 모든 단원 전 문항이 자기 정답을 맞게 채점 | 코어 갭 | 1을 동결(되돌리면 RED 확인) |
| 15 | `tests/golden/test_app_pair_guide.py` 66~71행 | 6 | 새 회귀 테스트: 식 안내 문구에 영문자 없음 | 코어 갭 | 5를 동결(되돌리면 RED 확인) |

| 분류 | 줄 | 비고 |
| --- | --- | --- |
| **코어 갭** | **165** | 코어 코드 91줄(1~5) + 단원 수·목록을 고정한 테스트 61줄(6~13) + 새 갭 동결 테스트 13줄(14~15) |
| 단원 갭 | 0 | `unit.yaml` 필드 부족으로 코드에 쓴 줄 없음(DESIGN §5 예측 2는 일어나지 않았다) |
| 그 외 | 0 | |

- 테스트 줄을 코어 갭으로 센 근거: 지시 ③이 「4단원 자동 parametrize가 안 되면 첫 번째 코어 갭」이라 적었다 — 단원이 늘 때 테스트가 따라 늘지 않는 것은 core 쪽(검사 틀)이 새 단원을 받지 못한 것이다. 보수적으로 셌고(DECISIONS_AUTO S73), **테스트 줄을 모두 빼도 코어 코드만 91줄이라 판정은 같다.**
- 조건부(코어 갭 ≤ 20줄)가 될 여지: 없음. 가장 작게 세도(코어 코드 중 3·4의 연산 본체만) 70줄이다.

## 3. `.py`/`.dart` 밖에서 함께 바뀐 것 (참고 · 계산 제외)

| 파일 | 무엇 | 분류(같은 기준이었다면) |
| --- | --- | --- |
| `src/backend/golden/units/poly_muldiv/` 5파일 | 단원 데이터(문항 30 · 오개념 6 · 규칙 6 · 용어 5) | 데이터 — 원래 있어야 할 것 |
| `.github/workflows/golden-sim-nightly.yml` | 야간 스모크 스텝 하나 추가(480) | 코어 갭 — 다섯째 단원에도 손으로 한 줄 더해야 한다 |
| `src/backend/golden/core/CONTRACT.md` · `DESIGN.md` | 연산 목록 · 갭 표 · S73 실측 | 문서 |

## 4. 실행 결과

| 항목 | 결과 | 근거 |
| --- | --- | --- |
| ③ e2e 4단원 자동 parametrize | **5 passed** — `linear_fn`·`linear_ineq`·`poly_muldiv`·`sys_eq` + 혼합(`mixed`) | `tests/golden/test_golden_path.py` (코어 갭 6 수정 뒤) |
| tests/golden 전체 | 수정 전(코드 0줄): **13 failed / 2548 passed** · 수정 뒤: 통과(종료 코드 0) | 수정 전 실패 13건이 곧 「코드 0줄로는 안 된다」의 실측이다 · 최종 수치는 `S73/보고.md` |
| 가짜 모델 스모크 120(`poly_muldiv` · P1·P2·P5·P7) | 120세션 · M1 0.0 · M2 0.5 · M3 0.0 · M4 0 · M5 0 · 건너뜀 0 · 종료 코드 0 | 가짜 모델이라 M2(평균 턴 · 경고만)는 의미 없다 — 차단 지표 M1·M3·M4·M5만 본다 |
| ④ AI 회귀 720(`poly_muldiv` · 실제 모델 · AI 대체) | 714세션 + 건너뜀 6 · M1 0.0 · M2 0.983 · M3 0.0075 · **M4 2 · M5 5(차단 미달)** · 종료 코드 1 | Kiki 머신 2026-12-09 · 실행 HEAD `e7220610e`(#2098 머지) · 집계 파일 sha256 대조 후 `S73/`에 커밋 · 세 단원 비교는 `S73/보고.md` |
| ⑤ 앱 단원 목록 | 칩 4개(일차함수 · 일차부등식 · **다항식의 곱셈과 나눗셈** · 연립일차방정식) · 선택 → PM-01 1/30 표시 | `S73/S73_app_1_units.png`·`_2_selected.png`·`_3_first.png` · 앱 웹 빌드를 실제 서버에 붙임(S69 선례) · 호출 3건 전부 200 |
| ⑤ 부수 발견 | 식 입력 안내가 `x`를 적고 있었다 → 코어 갭 5로 수정 | 수정 전 화면 `S73/S73_app_3_first_before.png` |

## 5. 게이트 일곱 줄 중 이 세션이 정하는 것

| 줄 | 값 |
| --- | --- |
| ① 네 번째 단원 PR의 `.py`/`.dart` 변경 0줄 — **본체** | **아니오**(165줄 · 코어 갭 165 · 단원 갭 0) |
| ②~⑤·⑦ | S74·S75가 적는다 |
| ⑥ 세 번째 단원 실학생 15건 완료율 70% | **미실시(Kiki 결정 2026-11-17 · AI 대체)** — 판정 셈에서는 "아니오" 하나(S75가 GATE 표에 옮긴다) |

## 6. 다음 반복(S61~S73)이 없애야 할 갭 — 다섯째 단원이 0줄이 되려면

1. **주입기 연산이 식 구조마다 코드다.** 새 식 구조(예: 이차식·인수분해)가 오면 `errors.py`가 또 는다. 규칙 언어가 「분배 누락·부호·지수」 같은 변환을 식 구조와 무관하게 적을 수 있어야 한다.
2. **채점기 전처리가 표기를 가정한다.** 이번은 문자 집합이었다 — 다음 후보는 근호·분수 지수 등. 허용 표기를 단원 데이터에서 읽거나 전부 받는 쪽으로.
3. **테스트·야간 스모크가 단원 목록을 적는다.** 이번에 테스트 대부분은 폴더 자동 발견으로 바꿨지만 `test_sim_nightly_workflow.py`와 `golden-sim-nightly.yml`은 여전히 단원 이름을 하나씩 적는다(다섯째 단원이면 또 바뀐다). 야간 스모크를 단원 폴더 목록으로 도는 한 스텝(matrix)으로.
4. **앱 안내 문구는 단원 표기를 모른다.** 이번엔 문구에서 문자를 뺐다. 단원마다 안내가 달라야 하면 서버(`GET /golden/units`)가 안내를 내려야 한다(Contract 필드 후보 — 「다른 값을 가진 단원 2개」가 생길 때만).

덧붙임 — AI 회귀 720(`poly_muldiv`)에서 본 것(diff 줄 갭은 아니다 · 다음 반복에서 Kiki PC의 원 기록 `sessions.jsonl`로 확인):
- M5 렌더 깨짐 5세션(세 단원 최대 3) — 지수·나눗셈 표기가 원인인지.
- M3 판정 불일치 4/532턴(0.75% · 세 단원 최대 0.47%) — x 아닌 문자·나눗셈 식인지.
- 단원 혼동 16세션(「기울기」·「절편」) — 네 단원 공통(S66 `sys_eq` 111세션)이라 튜터 프롬프트 쪽 갭 후보.
