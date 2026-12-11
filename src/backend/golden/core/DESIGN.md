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
- **`problems.json` 칸:** 필수 `id`·`stem`·`answer`·`answer_kind`·`hint1`·`concept`·`source` · 답 유형별 `equations`/`inequality` · 선택 `difficulty`·`misconception_ids`·`cand_id`·`expression`. `unit` 칸은 없다.
- **`error_rules.yaml`:** 행 = (오개념 ID 또는 OP 코드, 연산 이름, `op_code`). 조건문·식 없음(데이터). 연산은 core 연산 모음의 이름이며 모음은 **문항의 식 구조**(본문 일차식 · `equations` · `inequality`)로 나뉜다. 같은 오개념 ID가 단원마다 다른 연산을 가리킬 수 있다(`M0021` — S60). **S62R부터는 식 칸 연산 8개가 식 구조를 모르고, 같은 오개념 ID는 단원이 달라도 같은 연산이다(6-2).**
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

## 6. 반복 회차(S61R) — 갭 G1~G4를 없애는 설계 (2026-12-10 · 기준 main `00325466` · 인용 F-Q3)

> 입력: `golden/reports_phase3/GATE.md` 2절 분류표(165줄 · 전부 코어 갭)와 6절 갭 넷 · 이 문서 1~5절 · `CONTRACT.md` · `golden/LATER.md` S68·S70 줄. 코드 없음.
> 규칙: 새 `unit.yaml` 필드는 「다른 값을 가진 단원 2개」가 있을 때만(공통 규칙 5) — **이번 설계의 새 필드는 0개다.** 봉인 단원(`golden/PREREG_R.md`)은 열지 않았다 — 아래는 「다음 단원이 무엇이든」으로만 쓴다.
> 1회차 수치 이유: S73에서 단원 하나를 더하는 데 바뀐 165줄 = 주입기 70(G1) · 채점기 18(G2) · 단원 목록을 적은 테스트·CI 61+α(G3) · 앱 안내 3(G4) · 갭 동결 테스트 13.

### 6-1. 갭별 방법 — 한눈에

| 갭 | 지금 가정이 있는 곳(파일·줄) | 없애는 방법(하나) | 단원 데이터에 새로 생기는 것 | 바뀌는 파일 · 예상 줄(세션) |
| --- | --- | --- | --- | --- |
| G1 주입기 | `core/sim/errors.py` — 연산이 식 구조 넷마다 따로: 본문 일차식 `op01`~`op08`(358~512행) · 연립 `se_*`(649~750) · 부등식 `li_*`(834~893) · 다항식 `pm_*`(901~964) · 연산 표 `OPERATIONS`(1004~1031) · 연립 토큰이 문자 `x`·`y`만 앎(525행 `_TOKEN`). 같은 오개념이 구조마다 두 번 구현됐다: M0021(`se_transpose_sign`·`li_transpose_sign`) · M0022(`se_partial_multiply`·`li_partial_multiply`) · M0017(`se_distribute_first_only`·`pm_first_only`) · M0018(`se_negative_distribute`·`pm_negative`) | 연산을 **「식 트리 다시쓰기 하나」 + 「답 유형별 풀기·쓰기 넷」**으로 가른다(6-2). 다시쓰기는 문항 식 칸(`equations`·`inequality`·`expression`)을 SymPy 트리로 읽어 맞는 첫 자리 하나를 틀리게 바꾸고, 풀기·쓰기는 답 유형 4종(닫힌 집합)에만 매인다 | 필드 0. 규칙 표 `error_rules.yaml`의 칸은 그대로(`op`·`variant`·`op_code`) — 세 단원 표의 `op` **값**만 새 이름으로(데이터). 「적용 아님」 연산 둘은 빈 단계 `steps: []`로 | `core/sim/errors.py` +200 / −300 · `CONTRACT.md` 2-3 연산 목록 · 단원 표 3개(데이터) · 새 테스트 +120 (S62R) |
| G2 채점기 표기 | `core/grade.py` — ①허용 문자 목록 `_ALLOWED`(106행: 숫자·영문 소문자·`+-*/^().`) ②`clean`(165행)이 NFKC를 기호 표보다 먼저 해 위첨자가 숫자가 된다(`x²` → `x2`) ③`parse`의 `local_dict={"x": _X}`(193행) ④순서쌍 `_PAIR_XY`(109행)·`_read_pair`(244행)가 문자 `x`·`y`와 그 순서를 가정 ⑤범위 `_read_range`(275~281행)가 문자 `x` 하나를 가정. 실측(이 세션): `x²` → 안전 파싱 거부 · `X+1`·`√4` → 허용 안 됨 — 셋 다 「읽을 수 없음 = 오답」 | **전부 받는다**(단원 데이터에서 읽지 않는다): ①문자 목록 판정을 없애고 안전 파서(`safe_parse_expr` · 길이 상한 그대로)가 읽으면 받는다 ②표기 표 하나(core 상수)를 NFKC **앞에**: 위첨자 숫자 → `^n` · `√` → `sqrt` · `π` → `pi` · 대문자는 대문자로(대소문자 구분) ③순서쌍·범위의 문자 이름과 순서는 **문항 식 칸에서 셈한다**(`equations`의 자유 문자 · 알파벳 순 / `inequality`의 자유 문자 하나) — 새 칸이 아니라 이미 있는 칸의 계산 | 필드 0. 허용 표기는 학생에 딸린 성질이라 네 단원이 같다 → 상수(공통 규칙 5). 문자 이름은 문항 식 칸에서 셈하므로 칸이 늘지 않는다 | `core/grade.py` +45 / −15(비교기 둘이 문항의 문자 목록을 받는 꼴로 · `is_correct`가 넘김) · `core/sim/errors.py` `_ray_text` 1줄 · 특성화 90케이스 그대로 통과 · 새 테스트 +60 (S63R) |
| G3 단원 목록을 적는 곳 | ①야간 스모크 `.github/workflows/golden-sim-nightly.yml` 97~111행 — 단원마다 스텝 하나(이름 4개를 손으로) · 머리 주석·잡 이름의 「480 = 120 × 4단원」 ②그 검사 `tests/golden/test_sim_nightly_workflow.py` 66·78·113행 — 단원 이름 목록과 480을 적는다 ③혼합 세션 `problems.SESSION_MIXES`(39행) — `mixed` = 세 단원 고정(3절이 정한 「불러온 단원이 둘 이상이면 전부」와 다르다 · 넷째 단원은 지금도 혼합에 안 든다 — 실패는 안 내고 조용히 빠진다) ④`golden/LATER.md` S70 줄의 `test_golden_path.UNITS`는 **이미 해소**(S73이 폴더 자동 발견으로 바꿈). 탐침 실측은 6-3 | ①②야간 스모크를 **단원 목록 잡 + matrix 잡**으로: 첫 잡이 로더(`load_all()`)의 폴더 이름을 JSON으로 내고, 둘째 잡이 `strategy.matrix.unit`을 그 목록에서 받는다(`fail-fast: false` — 앞 단원 실패가 뒤 단원을 막지 않는 지금 성질 그대로). 세션 수는 「120 × 단원 수」로만 적고 숫자를 박지 않는다. 검사는 이름 목록 대신 「matrix 원천이 로더 · 스텝 하나 · 단원당 120」을 본다 ③`mixed` 구성원을 `load_all()` 폴더 이름 순으로(3절 그대로 · 넷째 단원부터 혼합에 든다 — 혼합 순서 기대값은 바뀐다) | 필드 0 · 파일 0 · 문항 칸 0 | `golden-sim-nightly.yml` 약 30줄(스텝 4 → 잡 2) · `test_sim_nightly_workflow.py` 약 25줄 · `problems.py` 3줄 · `test_mixed_session.py` 기대값 몇 줄 (S64R). 워크플로는 `golden/` 밖이라 S64R이 PR 본문에 이유를 쓰고 `backlog.py amend GOLD-48 --path .github/workflows/golden-sim-nightly.yml --reason …`로 범위를 선언한다(CLAUDE.md 골든 패스 규칙 · S73도 같은 파일을 고쳤다) |
| G4 앱 안내 문구 | `src/mobile/lib/golden/golden_api.dart` — 순서쌍 안내 `kPairInputGuide`(54행 「x, y 순서로…」) · 범위 안내 `kRangeInputGuide`(60행 「x > (수)…」)가 문자를 적는다(S73은 식 안내 64행만 고쳤다) | 안내는 **답 유형 상수 그대로 두고 문자를 뺀다**(S73 식 안내와 같은 방식): 순서쌍 「문제에 나온 문자의 알파벳 순서대로 쉼표로 구분해 입력」 · 범위 「문제에 나온 문자와 부등호로 입력」. 순서 말(알파벳 순)은 G2 ③의 채점 순서와 같은 상수다 | 필드 0 · 서버 칸 0. 「같은 답 유형인데 안내가 달라야 하는 단원 2개」가 없다(순서쌍 1단원 · 범위 1단원) — 생기면 그때 `GET /golden/units`가 안내를 내린다(`GATE.md` 6절 4) | `golden_api.dart` 4줄 · `tests/golden/test_app_pair_guide.py` 동결 +8 (S64R) |

- **S63R 결과(2026-12-11 · 기준 main `3ccafc6a`):** 채점 전처리의 가정을 셋 중 하나로 처리했다 — ①허용 문자 목록 `_ALLOWED` → **없앰**(안전 파서 `safe_parse_expr`가 식별자·크기를 거른다 · 남긴 core 상수는 「식 문법은 ASCII」 하나: 안전 파서가 한글 낱자도 기호로 읽어 `모르겠어요`가 식이 되는 것을 실측으로 막음) ②표기 표 → **전부 받기**(위첨자 숫자·음수 → `^(…)` · `√` → `sqrt(…)` · `π` → `pi`, NFKC **앞**) · 대문자는 대문자(구분) ③파서 `local_dict={"x": …}` · 순서쌍 `x=…, y=…` · 범위 `x` 하나 → **문항 데이터에서 읽기**(순서쌍은 식 칸 문자 이름 순 `formula_letters` · 범위는 정답의 문자). 그대로 둔 core 상수: 기호 표(`−`·`×`·`÷`·`·`) · 접두·꼬리 낱말 · 마지막 `=` 규칙(`number`·`expression`) · 길이 상한 100 — 학생에 딸린 성질이라 네 단원이 같다(공통 규칙 5). 특성화 90케이스·네 단원 자기 정답 그대로 초록, 새 표기 11개마다 오답 대조군(`tests/golden/test_s63r_grade_notation.py`). 순서쌍 문항에 식 칸이 없으면 이름 붙은 꼴(`x=3, y=1`)을 받지 않는다 — CONTRACT 2-1대로 `pair`면 식 칸 필수라 실제 문항에는 없다.

- **S64R 결과(2026-12-11 · 기준 main `537b8e2e`):** G3 — 단원 이름을 적어 새 단원마다 손으로 고쳐야 하던 곳 **10 → 0**: 야간 스모크(단원별 스텝 4 · 머리·잡 이름의 「480 = 120 × 4단원」 → 로더 목록 잡 + matrix 한 스텝) · 그 검사(단원 이름 목록·합계 480·폴더 넷 → 「matrix 원천이 로더 · 스텝 하나 · 단원당 120 · 워크플로에 단원 이름 0」) · `problems.SESSION_MIXES` 고정 표(→ `session_mixes()` = 아는 단원이 둘 이상이면 폴더 전부 · 3절 규칙 그대로) · 그 고정 순서를 단언하던 테스트 넷(혼합 순환 · 받는 단원 값 · 섀도 행 · 엔진 스냅숏의 혼합 줄 — 규칙으로 셈). 혼합 순서가 폴더 이름 순으로 바뀌고 넷째 단원부터 혼합에 든다(3절이 이미 정한 것). 단원 리터럴 허용 목록 10항목 → 7항목(13 → 10개). G4 — 네 단원 판정: 같은 답 유형에서 안내가 달라야 하는 단원 2개가 없다(순서쌍 1 · 범위 1 · 식 2는 이미 문자 없음) → 서버 칸 없이 순서쌍·범위 안내에서 문자를 뺐다(`test_app_pair_guide.py`가 네 안내 모두 영문자 0을 동결). 가짜 단원 복제(`test_s64r_fake_unit_follows.py`)가 로더·스모크 목록·러너·혼합·`GET /golden/units`·e2e 수집을 코드 변경 없이 집는지 본다.

### 6-2. G1 규칙 언어 — 연산 이름 목록(식 구조 무관 · 데이터)

규칙 표는 지금처럼 「행 = 오개념 ID → 단계 목록(`op`·`variant`·`op_code`)」이다. 조건문·반복·식은 표에 쓰지 않는다(공통 규칙 4). 바뀌는 것은 **`op`가 가리키는 연산이 식 구조를 모른다**는 것 하나다. 연산은 「입력 자리 → 바꾼 자리」로만 정의하고, 그 자리가 연립의 한 식이든 부등식이든 다항식이든 같은 함수가 맞는 첫 자리를 찾는다(못 찾으면 후보 없음 = 지금의 `None`). 바꾼 트리는 답 유형의 **바른** 풀기(`number` 풀이 · `pair` 연립 풀이 · `range` 해집합 · `expression` 전개)로 답이 되고 답 유형 표기로 쓰인다. 새 연산은 **지금 네 단원 연산이 하는 일의 합집합**뿐이다(없는 의미를 미리 더하지 않는다 — 「미래 필드」 금지와 같은 이유).

| 연산 이름 | 입력(트리의 자리) | 출력(바꾼 자리) | 대신하는 지금 연산 | 오개념 |
| --- | --- | --- | --- | --- |
| `distribute_first_only` (변형 `mul`·`div`) | `a·(p+q+…)` · `(p+q+…)/a` | `a·p + q + …` · `p/a + q + …` | `se_distribute_first_only` · `pm_first_only` | M0017 · M0563 |
| `distribute_keep_sign` | `a<0`인 `a·(p+q+…)` | `a·p − a·q − …`(둘째 항부터 부호 그대로) | `se_negative_distribute` · `pm_negative` | M0018 |
| `exponent_product` | 같은 밑의 곱 `b^m · b^n` | `b^(m·n)`(한쪽에만 있는 문자는 그대로) | `pm_exponent_product` | M0561 |
| `transpose_keep_sign` | 관계식 `L ⋈ R`(등호·부등호)의 한 변 항 `t` | `t`를 부호 그대로 반대 변으로 | `se_transpose_sign` · `li_transpose_sign` | M0021 |
| `scale_partial` (변형 `const`·`side`) | 관계식에 수 `k`를 곱하는 첫 단계(분수 계수면 분모 최소공배수 · 연립 소거면 계수 맞춤 수) | 상수항 하나(`const`) 또는 한 변(`side`)에만 `k`를 안 곱함 | `se_partial_multiply` · `li_partial_multiply` · `se_lhs_only` | M0022 · M0566 |
| `keep_direction` | 부등식 `c·v ⋈ d`, `c<0` | `v ⋈ d/c`(방향 그대로) | `li_keep_direction` | M0564 · M0028 |
| `flip_on_transpose` | 부등식에서 항 옮기기 | 옮길 때마다 방향을 뒤집음 | `li_transpose_flips` | M0565 |
| `first_relation_only` | 관계식 둘 이상 | 첫 식만 쓰고 나머지 문자는 0 | `se_one_equation` | M0029 |
| (빈 단계 `steps: []`) | — | 틀린 답 없음 | `se_not_applicable` · `li_not_applicable` | M0023 · M0228 · M0571 |

- 본문 일차식 연산 `op01`~`op08`은 **그대로 둔다** — 일차함수 한 단원만 쓰고, 식 변환이 아니라 본문 글(기울기·절편 읽기)을 읽는 개념 연산이다. 다음 단원이 쓸 이름이 아니다.
- 연산 15개(`se_*` 7 · `li_*` 5 · `pm_*` 3) → 8개 + 빈 단계. 세 단원 표의 `op` 값을 바꾸고 `M0021`처럼 단원마다 다른 연산을 가리키던 ID는 같은 이름이 된다(구조가 달라도 같은 연산).
- **같음의 기준(S62R 완료 조건):** 네 단원 전 문항 × 전 규칙의 주입 결과(틀린 답 글자 · `op_code` · 오개념 ID)가 바꾸기 전과 같다 — 세 단원은 특성화 `injector_legacy.json`, 넷째 단원은 S62R이 바꾸기 전에 뜬 스냅숏. 다른 칸이 나오면 다시쓰기 정의를 고치고, 하나로 합칠 수 없는 연산(예: `scale_partial`의 두 변형)은 **구조 무관인 채로** 이름을 나눈다(DECISIONS_AUTO 한 줄).
- **다음 단원이 오면 이 줄이 바뀌는가:** 그 단원 오개념이 위 8개로 적히면 0줄. 8개 밖의 새 변환(새 종류의 잘못)이면 연산 하나(+약 20줄)가 는다 — **남는 코어 갭 후보 1**. 그때도 표는 그 행을 빈 단계로 둘 수 있어(코드 0줄 · 그 오개념의 주입만 빠짐) 단원 PR은 0줄로 설 수 있다. 빠진 주입 수는 S73R 보고에 「주입 가능 오개념 n/N」으로 적는다.
- **S62R 결과(2026-12-11 · 기준 main `1074aec7`):** 연산 8개 + 빈 단계로 바꿨다. 식 구조 전용 연산 **15 → 0**(`se_*` 7 · `li_*` 5 · `pm_*` 3). 남은 구조 전용 연산은 본문 일차식 개념 연산 `op01`~`op08` 8개 — 식 칸이 없는 일차함수 문항의 본문 글(기울기·절편·함숫값)을 읽는 연산이라 식 트리 다시쓰기로 옮길 자리가 없다(G1 잔여 갭 · 다음 단원이 본문만 있는 `number` 문항이면 주입 0으로 드러난다). 특성화: 네 단원 × 30문항 × 입력 38 = 4,560칸 중 다른 칸 7(전부 다항식 단원 — 빼기 기호 뒤 괄호의 밖 인수를 −k로 보게 돼 연립 단원 옛 주입기와 뜻이 같아졌다 · M0018 새 주입 5 · M0017 남은 항 부호 2 · 표 `tests/golden/characterization/injector_s62r_diff.json`). `scale_partial` 변형 이름은 6-2 표의 `const`·`side` 대신 **곱하는 수를 정하는 법**으로 `lcm`·`match`(두 변형 모두 상수항 하나를 안 곱하는 같은 다시쓰기라 「무엇을 안 곱하나」로는 갈리지 않는다 · DECISIONS_AUTO).

### 6-3. G3 탐침 — 다섯째 단원 폴더만 더하면 무엇이 깨지는가(실측 · 코드 0줄)

- 방법: main `00325466`의 별도 작업 트리(커밋하지 않음)에 `units/linear_ineq/`를 복사해 `unit_id`·`name_ko`·문항 ID 접두만 바꾼 가짜 다섯째 단원을 두고 `tests/golden` 전체를 돌렸다(`GOLDEN_FAKE_LLM=1`). 봉인 단원과 무관한 탐침이다 — 무엇이 오든 「폴더 하나 더」가 어디를 깨는지만 본다.
- 결과: 2,571건 중 **실패 2건**(DB 역할이 없어 난 연결 실패 116건은 로컬 Postgres를 CI와 같은 trust로 맞춘 뒤 다시 돌려 전부 통과). ①`test_sim_nightly_workflow.py::test_three_units_120_each_total_360` — 워크플로 단원 목록 ≠ 로더 단원 목록 → **G3 갭**(위 ①②) ②`test_s47_unit_confusion.py::test_foreign_terms_are_the_other_units_words` — 탐침이 부등식 용어집을 그대로 복사해 낱말이 겹친 탓이라 **갭이 아니다**(CONTRACT 2-4 「단원을 가르는 낱말을 고른다」가 이미 데이터 규칙이고, 이 검사가 그것을 지킨다).
- 즉 1회차 S73의 테스트 61줄 중 지금 남은 단원 고정은 야간 스모크 한 곳뿐이다. 혼합 세션(③)은 테스트를 깨지 않고 새 단원을 조용히 빼므로 탐침에 안 잡혔다 — 「실패 0 ≠ 따라옴」이라 표에 함께 적었다.

### 6-4. 다음 단원이 오면 이 줄이 바뀌는가 · 남는 코어 갭 후보

| 고치는 곳 | 다음 단원(무엇이든)이 오면 | 그래도 코드가 바뀌는 경우(남는 후보) |
| --- | --- | --- |
| G1 연산 8개 + 답 유형별 풀기·쓰기 | 안 바뀐다 — 표의 `op` 값(데이터)만 쓴다 | ①8개 밖의 새 종류 변환(연산 +1 · 약 20줄) — 그 행을 빈 단계로 두면 0줄이지만 주입이 빠지고, S73R 보고 「주입 가능 오개념 n/N」에 드러난다 ②문항에 식 칸이 없는 답(본문만 있는 `number` — 일차함수 꼴)은 개념 연산 `op01`~`op08` 밖이라 주입 0 |
| G2 표기 표 + 문자 이름을 식 칸에서 셈 | 안 바뀐다 — 표기는 전부 받고 문자는 문항이 정한다 | ①안전 파서가 거부하는 표기(함수 꼴 `sin`·`log`, 절댓값 `|x|` — 중2 텍스트 답 밖) ②답 유형 5종째(비교기 · CONTRACT 4절 첫 줄 · 조사표가 4종으로 닫았으므로 범위 밖) |
| G3 단원 목록 잡 + matrix · `mixed` = 폴더 전부 | 안 바뀐다 — 폴더가 늘면 matrix 줄·혼합 구성원이 는다 | 단원별로 스모크 인자(세션 수 · 페르소나)가 달라야 하는 단원 2개가 생기면(지금 넷 다 120 · P1·P2·P5·P7 → 상수) |
| G4 문자 없는 안내 상수 | 안 바뀐다 — 안내는 답 유형으로만 고른다 | 같은 답 유형인데 단원마다 안내가 달라야 하는 단원 2개가 생기면(공통 규칙 5) — 그때만 `GET /golden/units`가 안내를 내리고 그 칸이 Contract 필드 후보가 된다 |

- **이 설계로 바뀌지 않는 것:** `unit.yaml` 필드(2개 그대로) · 파일 다섯 · 문항 칸(단, 다항식 단원 30문항이 이미 가진 식 칸 `expression`이 CONTRACT 2-1과 이 문서 2절 문항 칸 줄에 없다 — G1이 그 칸을 읽으므로 S62R이 **선택 칸으로 두 문서에 함께 적는다**(문서 누락 정정 · 필드 아님 · `test_contract_doc.py`가 두 문서와 코드 상수를 대조) · 비교기 4종 · 3절 상수.
- **G5(AI 회귀 원인 · diff 갭 아님)는 이 설계 밖이다** — S65R이 Kiki 머신의 원 기록으로 원인을 확인한다. 다만 원인이 「채점기 표기」(M3)·「렌더 표기」(M5)면 G2의 표기 표가 받을 자리이고, 「기울기·절편 혼동」이면 튜터 프롬프트 쪽(`golden/tutor_prompt.md` · 1절 끝 줄)이다.
- **순서(직선 · 같은 `core/` 파일):** S62R(G1 · `errors.py`) → S63R(G2 · `grade.py` — G1의 풀기·쓰기가 G2의 문자 목록을 쓴다) → S64R(G3·G4 — G4의 순서 문구가 G2의 순서 규칙과 같아야 한다) → S65R(G5) → S66R(4단원 회귀 · 관문 ②R).
