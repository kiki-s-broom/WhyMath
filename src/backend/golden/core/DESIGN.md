# Subject Contract 설계 (S61 · 2026-12-05 · 기준 main `7e810ea8` · 인용 F-Q1 · F-Q3)

> 입력은 장부 `core/HISTORY.md`(S70 이동 · 옛 `golden/CONTRACT.md`) 「장부 완성 (S60)」 절의 21줄(3/3 10 · 2/3 6 · 1/3 5)과 공유 계약 스키마 초안이다.
> 규칙: 필드는 **두 단원 이상이 다른 값**일 때만 둔다(공통 규칙 5) · 1/3은 core 상수 · 코드 없음 · 네 번째 단원을 떠올리지 않는다.
> 이 문서가 공유 계약 §3-1·§3-2 초안을 확정한다(초안이 정한 대로 필드는 빠지기만 했다 — 7개 → 2개).

## 1. 장부 21줄이 가는 곳

| 장부 줄(S60 표) | 라벨 | 가는 곳 | 다른 값을 가진 단원 |
| --- | --- | --- | --- |
| 단원 이름 | 3/3 | `unit.yaml` `name_ko` | 일차함수, 연립일차방정식 |
| (장부 밖 — 폴더 이름) | — | `unit.yaml` `unit_id` = 폴더 이름 | `linear_fn`, `sys_eq` |
| B1 문항 파일 | 3/3 | 폴더 파일 `problems.json`(이름 고정 → 필드 없음) | 셋 다 다름 |
| B4 오개념 파일 | 3/3 | 폴더 파일 `misconceptions.json` | 11개, 9개 |
| B5 주입기 규칙 표 | 3/3 | 폴더 파일 `error_rules.yaml`(표) + core 연산 모음 | 일차함수 OP 표, 연립 `_se_*` 표 |
| B3 튜터 용어 | 3/3 | 폴더 파일 `glossary.md`(낱말만 · 이름은 `unit.yaml`로) | 낱말 3개, 4개 |
| B2 답 유형 | 3/3 | **문항 칸** `answer_kind`(지금 그대로) — 단원 필드 아님 | `pair`, `range` · 일차함수는 한 단원에 `number`·`expression` 둘 |
| 성취기준 · 문항 ID 접두 | 3/3 | 문항 칸 `concept`·`id`(지금 그대로) | 셋 다 다름 |
| 문항의 식 칸 | 3/3 | 문항 칸 — `answer_kind`가 정한다(`pair` → `equations` · `range` → `inequality` · `number`·`expression` → 없음, 본문에서 읽음) | `equations`, `inequality` |
| B9 앱 입력 안내 | 3/3 | **앱 상수 4개**(답 유형 → 안내 문구 · S69 지시대로) — 단원 필드도 서버 칸도 아니다. 답 유형으로 고르므로 다트에 단원 문자열이 0개 | 순서쌍, 부등호 |
| 문항 `unit` 칸 | 2/3 | **지운다** — 단원 = 폴더(로더가 붙인다) | (일차함수만 없음) |
| 난이도·연계 오개념·후보 칸 | 2/3 | 문항 칸(선택) — 단원 필드 아님 | (일차함수만 없음) |
| 문항 출처 · 스펙 파일 | 2/3 | 범위 밖 — 문항 파이프라인(`content/`)의 몫 · `source`는 문항 칸 | (일차함수만 손·코퍼스) |
| 주입기 `op_code` | 2/3 | `error_rules.yaml`의 행 칸 | `OP_01`~`OP_08`, `OP_00` |
| 개념 오개념 고르기 | 2/3 | core 규칙 하나: 「문항 `misconception_ids` 중 규칙 표에 있는 첫 ID」 · 일차함수 문항은 S64가 지금 함수(`topic_misconception`)의 출력을 그 칸에 옮긴다 → 1/3(S62 DECISIONS) | (일차함수만 문항 종류로) |
| B6 BKT · B7 숙련도 키 · B8 혼합 · 되묻기 상한 · 학년 | 1/3 | core 상수(3절) | — |
| (장부 밖) 튜터 시스템 프롬프트 `golden/tutor_prompt.md` 1행 「일차함수 문제」 | — | 「수학 문제」로 바꾸고 단원 이름은 용어 줄(`name_ko`)만 싣는다(`LATER.md` — S67 직전 단원 공용 프롬프트 정리 · S62 DECISIONS) — 지금 세 단원 공통 프롬프트에 한 단원 이름이 박혀 있다 | (셋 다 같은 문장) |

- 2/3 여섯 줄은 모두 「일차함수만 1단계에 만들었다」는 시기 차이다(S60). 하나는 지우고(문항 `unit` 칸), 둘은 범위 밖으로 보내고(출처 · 스펙 파일 — 문항 파이프라인 몫 · `source` 값은 문항 칸으로 남는다), 둘은 문항·규칙 표의 **행 칸**이 되고(선택 칸 · `op_code`), 하나(개념 오개념)는 일차함수 데이터를 맞춰 상수 규칙이 된다. 2/3 줄에서 `unit.yaml` 필드로 간 것은 없다.

## 2. 폴더와 스키마 (§3-1 · §3-2 확정)

- 폴더: `src/backend/golden/units/<unit_id>/` 하나에 파일 다섯 — `unit.yaml` · `problems.json` · `misconceptions.json` · `error_rules.yaml` · `glossary.md`(코드 0개).

| `unit.yaml` 필드 | 뜻 | 다른 값을 가진 단원 | 장부 |
| --- | --- | --- | --- |
| `unit_id` | 폴더 이름과 같아야 한다(로더 검사) | `linear_fn`, `sys_eq` | (폴더) |
| `name_ko` | 화면·튜터 용어 줄에 쓰는 이름 | 일차함수, 연립일차방정식 | B3 |

- **초안에서 빠진 필드 다섯:** `answer_type`(단원이 아니라 문항 칸 — 일차함수가 두 값) · `grade`(1/3) · `max_turns`(1/3) · `bkt`(1/3) · `mastery_key`(1/3). 늘어난 필드 없음.
- **`UnitSpec`:** `(unit_id, name_ko, root)` + 로더가 셈하는 `answer_types`(그 단원 문항의 `answer_kind` 집합 · 저장하지 않는다). `validate()`는 파일 5개 · `unit_id` = 폴더 이름 · 문항마다 `answer_kind ∈ ANSWER_TYPES` · 식 칸이 답 유형과 맞는지를 본다.
- **`GET /golden/units`(S69):** `[{"unit_id","name_ko","answer_types"}]` — 초안의 `answer_type` 한 값이 목록이 된다.
- **`problems.json` 칸:** 필수 `id`·`stem`·`answer`·`answer_kind`·`hint1`·`concept`·`source` · 답 유형별 `equations`/`inequality` · 선택 `difficulty`·`misconception_ids`·`cand_id`. `unit` 칸은 없다.
- **`error_rules.yaml`:** 행 = (오개념 ID 또는 OP 코드, 연산 이름, `op_code`). 조건문·식 없음(데이터). 연산은 core 연산 모음의 이름이며 모음은 **문항의 식 구조**(본문 일차식 · `equations` · `inequality`)로 나뉜다. 같은 오개념 ID가 단원마다 다른 연산을 가리킬 수 있다(`M0021` — S60).
- **매칭용 표**(`misconception_answers_*.json`)는 Contract 파일이 아니다 — 문항 × 규칙 표로 로드 때 셈한다. S64가 지금 파일 셋(70 · 102 · 81행)과 같은지 확인한다.

## 3. 상수 (1/3 — core에 박는다 · 값과 단원 기록)

| 상수 | 값 | 같은 값을 가진 단원 | core 위치(S62~S64) | 필드로 돌아오는 조건 |
| --- | --- | --- | --- | --- |
| BKT 네 값 | `p_init` 0.2 · `p_transit` 0.3 · `p_guess` 0.2 · `p_slip` 0.1 | 일차함수 · 연립(제안값) · 부등식(제안값) | `core/mastery.py` | 보정으로 두 단원 값이 갈리면(장부 B6 줄 갱신) |
| 숙련도 키 | (닉네임, 단원) | 셋 다 | `core/mastery.py` · 저장 표 그대로 | — |
| 혼합 세션 | `mixed` = 불러온 단원이 **둘 이상**이면 그 전부를 폴더 이름 순으로 번갈아. 지금과 두 곳이 다르다 — ①순서: 지금 표(`linear_fn`·`sys_eq`·`linear_ineq`)와 둘째·셋째가 바뀐다 ②참여: 지금은 세 단원이 다 켜져야 생기는데(`test_mixed_session.py` 112~113행 동결) `GOLDEN_UNITS=linear_fn,sys_eq`에서도 생긴다. legacy가 기본인 동안 이 기대값은 **엔진별로 나눈다** — 엔진 플래그가 생기는 S65 몫(legacy 기대 유지 · S66부터 기본은 core). core에서 깨지는 단언은 같은 파일 114~115행(참여 · HTTP 422)과 149행(순서)이고, 108~113행은 legacy 함수를 직접 불러 무관하다 | 셋 다 참여 | `core/loader.py` | 단원마다 참여 여부가 갈리면 |
| 되묻기 상한 | 3 | 셋 다 | `core/tutor.py` | — |
| 학년 | 중2 | 셋 다 | 쓰는 코드 없음(문서만) | — |

- **core에 두지 않는 것 — 기본 단원:** `unit`을 보내지 않는 옛 요청의 기본값(`DEFAULT_UNIT = "linear_fn"` · `problems.py` 14행 → `api.py` 76행)은 API 층의 호환 값으로 남긴다. core에는 기본 단원이 없다(`load_all()`은 전부를 돌려주고 고르지 않는다). 폴더 이름 첫째로 셈하면 우연히 같은 값이라 네 번째 단원 이름에 따라 기본이 바뀌고, 필드로 두면 2/3 필드가 생기고, 필수화는 옛 앱을 깬다. `unit` 필수화 여부는 S68(legacy 삭제) 때 다시 본다.

## 4. core로 옮길 함수와 특성화 90케이스 배분

| 옛 파일 · 함수 | core | 특성화(S63 `grade_90.json`) |
| --- | --- | --- |
| `grade.py` 전처리 — 넷이 공유하는 것은 `_SYMBOL_MAP`·`_strip_affixes`·`_parse`(성분·양변 읽기)뿐. `normalize`(마지막 `=` 뒤만 답)는 `number`·`expression`만 쓴다 — `pair`·`range`는 NFKC·공백을 따로 하고 그 규칙을 **일부러 쓰지 않는다**(`x=3, y=1` → `1` · `x<=2`의 `=`가 잘리므로). 공유 계약 §3-4의 「전처리 함수 하나」는 이 공통분만 뜻한다(재해석 — DECISIONS 기록). §3-4가 적은 한글 「엑스」 처리는 지금 `grade.py`에 없다 — S63은 특성화에 없는 동작을 더하지 않는다 | `core/grade.py` | 공통분은 90 전부 · `normalize`는 30(24 + 6) |
| `grade.py` `_same_number` | `core/grade.py` `number` | 24(일차함수 수 답) · 순서쌍 성분으로 30 재사용 |
| `grade.py` `_same_expression` | `core/grade.py` `expression` | 6(일차함수 식 답) |
| `grade.py` `_parse_pair`·`_same_pair` | `core/grade.py` `pair` | 30(연립) |
| `grade.py` `_parse_range` | `core/grade.py` `range` | 30(부등식) |
| `grade.py` `is_correct`(진입점 · 답 유형 표로 비교기 선택) | `core/grade.py` | 90 = 24 + 6 + 30 + 30 |
| `problems.py` `load_problems`·`problems_path`·`unit_of`·`known_units`·`known_session_units`·`session_units`·`pick`·`find_problem`·`public_view` | `core/loader.py`(`load_all`) · `api.py` | 0 — e2e `test_golden_path.py`·`test_mixed_session.py` |
| `tutor.py` `_glossary_table`·`unit_glossary`·`build_user_prompt` | `core/tutor.py`(용어 슬롯) | 0 — `test_unit_glossary.py`·`test_s10_log_fixes.py` |
| `mastery/bkt.py` `_params_table`·`bkt_params`·`update`·`update_mastery`·`posterior_mastery`·`apply_learning` · `mastery/__init__.py` `bkt_initial` | `core/mastery.py` | 0 — `characterization/test_t3_bkt.py`·`test_mastery_params.py` |
| `eval/misconception.py` `answer_table`·`match_misconception`·`description_table`·`misconceptions_path`·`answers_path` | `core/loader.py` + `core/` 매칭 | 0 — `test_t2_misconception_match.py`·`test_t2_misconception_sys_eq.py` + 매칭용 표 253행 대조(S64) |
| `sim/errors.py` `inject`·`inputs_for`·`topic_misconception`·`_inject_sys_eq`·`_inject_linear_ineq`·`load_*_table`·`misconception_answer_rows` + 연산 `_op01`~`_op08`·`_se_*`·`_li_*` | `core/sim/errors.py`(연산 모음) + 단원 `error_rules.yaml` | 0 — 매칭용 표 253행 · 개념 오개념 90문항 대조(S64) |

- 90케이스는 전부 비교기(`grade`) 몫이다: `number` 24 · `expression` 6 · `pair` 30 · `range` 30. 나머지 함수의 동치는 위 「특성화」 열의 기존 테스트·대조가 맡는다.
- 옮기지 않는 것: `eval/leak_guard.py`·`sim/metrics.py`(단원 문자열 없음 · 답 모양으로만 갈림) · `content/`(문항 파이프라인 · 범위 밖).

## 5. 이 설계가 틀렸다면 S73에서 어떻게 드러나는가

1. 새 단원 문항의 식 구조가 지금 셋(본문 일차식 · `equations` · `inequality`) 밖이면 주입기 연산이 없어 `core/sim/errors.py`가 바뀐다 → **코어 갭**.
2. 새 단원이 3절 상수(BKT · 되묻기 3 · 혼합 참여)와 다른 값을 요구하면 core 상수를 고쳐야 한다 → **단원 갭**(그 상수를 필드로 되돌리면 다음엔 0줄).
3. 새 단원 답이 4종 안이어도 전처리·유출 정규화가 그 표기를 받지 못하면 `core/grade.py`·`leak_guard`가 바뀐다(앱 입력 안내는 답 유형 상수라 4종 안이면 그대로) → **코어 갭**.

- **S73 실측(2026-12-09 · `golden/reports_phase3/GATE.md`):** 1·3이 드러났다(다항식 식 구조의 주입기 연산 3개 · 채점기가 문자 `x`만 받음). 3의 괄호 「앱 입력 안내는 4종 안이면 그대로」는 틀렸다 — 식 안내 문구가 `x`를 적고 있어 x 아닌 문자를 쓰는 17문항에서 틀린 안내가 됐다(앱 화면 캡처로 발견 · 코어 갭). 2는 없었다(단원 갭 0). 예측에 없던 넷째 — `tests/golden`과 야간 스모크가 단원 수·목록을 고정해 둔 곳 — 도 코어 갭으로 셌다.
