# Subject Contract (S70 · 2026-12-09 · 정식 문서 · 기준 main `64d93e76` · 인용 F-Q3 · F-Q1)

> 단원 하나 = 폴더 하나(`src/backend/golden/units/<unit_id>/`) = 파일 다섯 · 코드 0개.
> 설계 정본은 `core/DESIGN.md`(S61)이고 이 문서는 그 2절·3절·5절을 단원을 더하는 사람이 읽는 모양으로 옮긴 것이다. 필드를 더하지 않는다.
> 검사 정본은 코드다 — `core/contract.py`(`UNIT_FIELDS`·`REQUIRED_FILES`·`PROBLEM_REQUIRED`·`FORMULA_FIELDS`·`ANSWER_TYPES`) · `core/loader.py` · `core/sim/errors.py`(규칙 표) · `core/tutor.py`(용어). 문서와 코드·DESIGN이 같은지는 `tests/golden/test_contract_doc.py`가 본다.
> 2단계·3단계 분기 장부(옛 `golden/CONTRACT.md`)는 `core/HISTORY.md`로 옮겼다(S70 · 내용 불변).

## 1. `unit.yaml` 필드

필드는 **두 단원 이상이 서로 다른 값을 가질 때만** 둔다(공통 규칙 5). 세 단원이 같은 값은 필드가 아니라 core 상수다(2절 끝).

| 필드 | 의미 | 허용값 | 다른 값을 가진 단원 2개(DESIGN 2절 인용) |
| --- | --- | --- | --- |
| `unit_id` | 단원 열쇠. 폴더 이름과 같아야 한다(로더 검사) | 비지 않은 문자열 = 폴더 이름. 폴더 이름이 점·밑줄로 시작하면 로더가 단원으로 읽지 않는다 | `linear_fn`, `sys_eq` |
| `name_ko` | 화면·튜터 용어 줄에 쓰는 단원 이름 | 비지 않은 문자열 | 일차함수, 연립일차방정식 |

- 이 두 키 밖의 키가 있으면 위반이다(`contract.UNIT_FIELDS` · `UnitSpec.validate()`).
- 초안에서 빠진 필드 다섯(DESIGN 2절): `answer_type`(문항 칸 `answer_kind`로 — 한 단원이 두 값을 가진다) · `grade` · `max_turns` · `bkt` · `mastery_key`(셋 다 같은 값 → core 상수).
- `UnitSpec`은 `(unit_id, name_ko, root)`에 로더가 셈한 `answer_types`(그 단원 문항의 `answer_kind` 집합 · 저장하지 않는다)를 더한 것이다. `GET /golden/units`는 `[{"unit_id","name_ko","answer_types"}]`를 낸다.

**세 단원이 같아서 필드가 아닌 것(core 상수 · DESIGN 3절):** BKT 네 값(`p_init` 0.2 · `p_transit` 0.3 · `p_guess` 0.2 · `p_slip` 0.1 — `core/mastery.py`) · 숙련도 키(닉네임, 단원) · 되묻기 상한 3(`core/tutor.py`) · 학년 중2(문서만) · 혼합 세션 참여 규칙. 이 값이 단원마다 갈리면 4절 「단원 갭」이다.

## 2. 파일 다섯

| 파일 | 담는 것 | 장부 | 읽는 코드 | 스키마 |
| --- | --- | --- | --- | --- |
| `unit.yaml` | 필드 두 개 | B3(이름) | `core/contract.read_unit_yaml` | 1절 |
| `problems.json` | 문항 목록 | B1 | `core/contract.read_problems` | 2-1 |
| `misconceptions.json` | 오개념 목록 | B4 | `golden/eval/misconception.description_table` | 2-2 |
| `error_rules.yaml` | 틀린 답 규칙 표(데이터) | B5 | `core/sim/errors.rules` | 2-3 |
| `glossary.md` | 튜터 용어 낱말 | B3(낱말) | `core/tutor.terms` | 2-4 |

- 다섯 중 하나라도 없으면 위반 1건이다(`contract.REQUIRED_FILES`). 폴더 안에 `.py`는 없다.
- Contract 파일이 아닌 것: `problems_provenance.json`(문항 파이프라인이 문항 옆에 두는 출처 사이드카 · 공통 규칙 14 · 로더는 읽지 않는다) · 오개념 매칭용 표(파일이 아니라 문항 × 규칙 표로 로드 때 셈한다 · `core/sim/errors.answer_rows`).

### 2-1. `problems.json`

JSON 배열이고 비면 위반이다. 원소 하나 = 문항 객체 하나.

| 칸 | 구분 | 뜻 · 허용값 |
| --- | --- | --- |
| `id` | 필수 | 문항 ID. 단원 안에서 겹치면 위반. 접두(`LF-`·`SE-`·`LI-`)는 칸이 정하지 필드가 정하지 않는다 |
| `stem` | 필수 | 문제 본문 |
| `answer` | 필수 | 정답 글(답 유형의 비교기가 읽는 표기) |
| `answer_kind` | 필수 | 답 유형 4종 `number` · `pair` · `range` · `expression` 중 하나. 4종 밖이면 위반 |
| `hint1` | 필수 | 첫 힌트(튜터 프롬프트 「참고 힌트」 자리) |
| `concept` | 필수 | 성취기준 코드(예: `[9수02-14]`) |
| `source` | 필수 | 출처(`pipeline:<모델>:<후보 ID>` · `corpus:…` 등) |
| `equations` | `pair`면 필수 | 식 두 개의 목록(`=0` 꼴 좌변). 주입기 연립 연산이 읽는다 |
| `inequality` | `range`면 필수 | 부등식 하나. 주입기 부등식 연산이 읽는다 |
| `difficulty` | 선택 | 난이도(파이프라인 값 1·2·3) |
| `misconception_ids` | 선택 | 연계 오개념 ID 목록. 「개념 오개념」 = 이 목록 중 규칙 표에 있는 첫 ID(`core/sim/errors.topic_misconception`) |
| `cand_id` | 선택 | 파이프라인 후보 ID |

- 필수 칸 일곱은 `contract.PROBLEM_REQUIRED`, 답 유형별 식 칸은 `contract.FORMULA_FIELDS`와 같다. `number`·`expression` 문항은 식 칸이 없고 주입기가 본문의 일차식을 읽는다.
- **`unit` 칸은 Contract 칸이 아니다**(DESIGN 2절 · 단원 = 폴더). core 로더·검사는 읽지 않는다. 다만 문항 파이프라인(`golden/content/generate.py`)이 후보에 단원 이름을 붙여 두 단원의 확정 문항에 `unit` 값(= 폴더 이름)이 남아 있고, 옛 모양 층 `golden/problems.py`의 `unit_of`가 그 값으로 단원 폴더를 찾는다(칸이 없으면 API 호환 기본 단원). 이 칸을 지우는 일은 S70 범위 밖이다(코드 변경 · `golden/LATER.md` S68 줄의 정식화 후보와 같은 층).

### 2-2. `misconceptions.json`

JSON 객체. 오개념 행은 `misconceptions` 목록에 있다(비면 멈춘다).

| 자리 | 칸 | 뜻 · 읽는 곳 |
| --- | --- | --- |
| 머리 | `schema` · `made_by` · `fields_added` · `selection` · `license_notice` · `count` · (`note`) | 출처·선별 기록. 코드는 읽지 않는다. `count`는 행 수와 같게 적는다 |
| 행 | `mis_id` | 오개념 ID(`M0000` 꼴 · 오개념 DB의 ID 그대로) |
| 행 | `prompt_description` | 튜터 프롬프트 한 줄 설명. 비면 멈춘다(`description_table`) |
| 행 | `keywords` | 튜터 말에서 오개념을 찾는 낱말 목록(T2 요약 `golden/sim/t2_summary.keyword_table` · 비면 멈춘다) |
| 행 | `statement` · `student_wrong_thinking` · `distractor_rule` · `standard_code` · `source` | 오개념 DB 원문 그대로(저작권 메모는 머리 `license_notice`) |
| 행 | `op_code` | 1단계 주입기 OP 코드 기록. core 주입은 이 칸이 아니라 `error_rules.yaml`을 읽는다 |
| 행 | `subunit` · `wrong_answer_rule` | (일차함수에는 없음) DB 소단원 · 틀린 답을 만드는 규칙 한 줄 — 규칙 표를 쓰는 사람이 읽는 설명이고 코드는 읽지 않는다 |

- 규칙 표(2-3)의 오개념 행 ID 집합 = 이 파일의 `mis_id` 집합이다(OP 코드 행은 빼고 센다). 지금 세 단원 모두 같다.

### 2-3. `error_rules.yaml` — 규칙 언어(데이터만)

```yaml
schema: golden.error_rules.v1
rules:
- id: M0021              # 오개념 ID 또는 OP 코드(단원 안 중복 금지)
  steps:                 # 앞 단계부터 해 본다 · 빈 목록 = 어떤 문항에서도 틀린 답 없음
  - op: se_transpose_sign  # 연산 모음의 이름(아래 목록 밖이면 읽기에서 멈춘다)
    variant: null          # op01은 mul_neg·sub_neg·sub_neg_neg·flip 중 하나, pm_first_only는 mul·div 중 하나, 나머지는 null
    op_code: OP_00         # OP_ + 두 자리
```

- 단계는 정확히 세 칸(`op` · `variant` · `op_code`)이다. 조건문·반복·식·문항 ID는 표에 쓰지 않는다 — 표는 「이 오개념이면 이 연산을 이 순서로」만 말한다.
- 행 ID가 그 행 단계의 `op_code`와 같으면 OP 코드로 부른 행이라 틀린 답에 오개념 ID를 남기지 않는다.
- 행 순서 = 러너가 넣어 보는 입력 순서(`inputs_for`) = 매칭용 표의 행 순서.
- 다른 단원 표에만 있는 ID가 들어오면 「이 문항엔 안 맞는다」(None), 어느 표에도 없으면 오타로 보고 멈춘다.
- 연산 모음(`core/sim/errors.OPERATIONS`)은 단원이 아니라 **문항의 식 구조**로 나뉜다. 단원이 쓸 수 있는 이름은 이것뿐이다:
  - 본문 일차식(`number`·`expression` 문항): `op01`~`op08`
  - `equations` 두 식(`pair` 문항): `se_lhs_only` · `se_one_equation` · `se_transpose_sign` · `se_partial_multiply` · `se_distribute_first_only` · `se_negative_distribute` · `se_not_applicable`
  - `inequality` 한 식(`range` 문항): `li_keep_direction` · `li_transpose_flips` · `li_transpose_sign` · `li_partial_multiply` · `li_not_applicable`
  - `expression` 칸의 (단항식)×(다항식)·(다항식)÷(단항식) 식(`expression` 문항 · S73 코어 갭으로 더함): `pm_first_only`(변형 `mul`·`div`) · `pm_negative` · `pm_exponent_product`
- 같은 오개념 ID가 단원마다 다른 연산을 가리킬 수 있다(예: `M0021` — 연립은 `se_transpose_sign`, 부등식은 `li_transpose_sign`).

### 2-4. `glossary.md`

- 파일 전체 **10줄 이내**.
- 낱말 = `- `로 시작하는 줄 하나에 하나. 한 개 이상 있어야 하고 빈 낱말이 있으면 멈춘다(`core/tutor.terms`). 다른 줄(머리 주석·빈 줄)은 읽지 않는다.
- 단원 이름은 쓰지 않는다 — 이름은 `unit.yaml`의 `name_ko`가 낸다. 튜터 프롬프트 줄은 `단원 용어: <name_ko> — <낱말>, <낱말>, …`이다(`core/tutor.glossary`).
- 시뮬레이터 단원 혼동 지표는 다른 단원의 낱말을 센다(`golden/sim/metrics.foreign_terms`). 두 단원에 똑같이 있는 낱말은 세지 않으므로 단원을 가르는 낱말을 고른다.

## 3. 단원 추가 절차 — 여섯 걸음(코드 0줄)

1. `src/backend/golden/units/<unit_id>/` 폴더를 만든다(폴더 이름 = `unit_id` · 점·밑줄로 시작하지 않는다).
2. 2단계 문항 파이프라인(`python -m golden.content.pipeline --spec …`)으로 `problems.json` 30문항을 만든다. 손으로 쓴 문항은 넣지 않는다. 출처 사이드카 `problems_provenance.json`이 함께 생긴다.
3. 오개념 DB에서 그 단원 해당분을 `misconceptions.json`으로 옮기고(2-2), 틀린 답 규칙을 `error_rules.yaml`에 적는다(2-3 · 연산 모음의 이름만).
4. `glossary.md`를 쓴다(10줄 이내 · 2-4).
5. `unit.yaml`을 쓴다 — `unit_id`·`name_ko` 두 필드뿐이다. 답 유형은 문항 `answer_kind`(4종 중 하나)가, BKT·되묻기 상한은 core 상수가 정하므로 적지 않는다.
6. 확인한다 — `src/backend`에서 `python -m golden.core.loader`(단원 폴더 전부 검사 · 위반 0이면 exit 0), 저장소 루트에서 `python src/backend/golden/check.py`(tests/golden 포함 · exit 0).

여섯 걸음에 `.py`도 `.dart`도 없다. 있으면 Contract가 덜 된 것이고, 그 줄은 4절 둘 중 하나로 분류한다.

## 4. 코드 변경이 필요한 경우

아래는 폴더만으로 되지 않는 경우다. 생기면 단원 PR이 아니라 core PR이며, 이 문서와 DESIGN에 줄을 더한다(DESIGN 5절).

| 경우 | 바뀌는 곳 | 분류 |
| --- | --- | --- |
| **비교기 5종째** — 정답 형태가 `number`·`pair`·`range`·`expression` 밖 | `core/contract.ANSWER_TYPES` · `core/grade.COMPARATORS`(+특성화 케이스) · 앱 입력 안내 상수 · `core/ANSWER_TYPES.md` 조사표 | 코어 갭 |
| **전처리 보강** — 답이 4종 안이어도 그 표기를 `core/grade.clean`·`normalize`(전처리)나 유출 정규화(`golden/eval/leak_guard.py`)가 받지 못함 | `core/grade.py` · `golden/eval/leak_guard.py` | 코어 갭 |
| 문항의 식 구조가 넷(본문 일차식 · `equations` · `inequality` · 다항식 `expression` — 넷째는 S73) 밖이라 주입기 연산이 없음 | `core/sim/errors.OPERATIONS` | 코어 갭 |
| 앱 입력 안내 문구가 한 단원의 표기(문자 `x` 등)를 적음 — 답 유형이 4종 안이어도 다른 단원에서 틀린 안내가 됨(S73 실측) | `src/mobile/lib/golden/golden_api.dart` 안내 상수 | 코어 갭 |
| 테스트·CI가 단원 수나 단원 이름 목록을 고정함(S73 실측 — e2e 목록 · 「단원 3개」 단언 · 스냅숏 비교 · 야간 스모크 스텝) | `tests/golden/` · `.github/workflows/golden-sim-nightly.yml` | 코어 갭 |
| 1절 끝의 상수(BKT · 되묻기 상한 · 혼합 참여)를 단원이 다른 값으로 요구함 | 그 상수를 `unit.yaml` 필드로 되돌린다(`contract.UNIT_FIELDS` · 이 문서 1절 표 · DESIGN 2절 표에 「다른 값을 가진 단원 2개」를 적을 수 있을 때만) | 단원 갭 |
