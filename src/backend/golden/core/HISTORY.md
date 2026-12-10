> 2단계 장부 · S70 이동(옛 경로 `golden/CONTRACT.md` → `src/backend/golden/core/HISTORY.md` · 아래 본문은 그대로 · 정식 Contract는 `core/CONTRACT.md`)
# 분기 장부 — 두 단원이 같은 골든 패스 코드로 도는가 (`F-Q1`)

> 2단계(S36~S55 · 하네스 `GOLD-45`)의 질문 1에 답하는 장부다. S36이 머리를 만들었고(2026-11-29), 본문은 S41~S53이 채운다.
> 목적은 분기를 **세는 것**이다. 없애려 애쓰지 않는다. 분기 정리(코드 → 설정 내리기)는 3단계다.

## 규칙

- `unit` 값에 따라 동작이 갈라지는 코드를 한 줄이라도 쓰면 **같은 커밋 안에서** 이 장부에 한 줄을 적는다. 적지 않은 분기는 리뷰에서 PR을 닫는다(지시문 공통 규칙 5).
- 예상 목록 B1~B7에 없는 분기는 B8부터 번호를 붙인다. 번호가 B10을 넘으면 S53을 기다리지 않고 그 자리에서 보고하고 계획서 §7 리스크 표를 본다.
- 종류는 셋이다 — **데이터**(파일만 다름) · **설정**(값만 다름) · **코드**(if문·클래스·함수가 다름). 코드인데 설정으로 내릴 수 있으면 "코드 → 설정으로 바꿀 수 있음"으로 적되, 이 단계에서 내리지 않는다. 최종 분류는 S53이 한다.
- 판정(S53·S54 · `F-Q1`): 코드 분기 0~3 "예" · 4~6 "조건부"(3단계 첫 주를 분기 정리에) · 7 이상 "아니오"(3단계 전에 S41~S43 재설계). 함께 적는 둘 — S41~S43의 `git diff --stat` 골든 **코드** 줄 수(`.py`·`.dart`만) · "세 번째 단원을 지금 추가하면 몇 줄을 고쳐야 하는가" 추정(50줄 아래면 2단계 성공).

## 한 줄 형식

| ID | 위치 | 무엇이 갈라지나 | 종류 | Subject Contract 후보 줄 | 발견 세션 | 커밋 |
| --- | --- | --- | --- | --- | --- | --- |

(형식 예: ID `B8` · 위치 `GP-4` · 무엇이 갈라지나 "3턴 제한이 단원마다 다름" · 종류 "코드 → 설정으로 바꿀 수 있음" · 후보 줄 `max_turns(unit)` · 발견 세션 `S43` · 커밋 해시)

## 예상 분기 B1~B7 (S36 · 종류는 "예상")

| ID | 위치 | 무엇이 갈라지나 | 종류 | Subject Contract 후보 줄 |
| --- | --- | --- | --- | --- |
| B1 | GP-2 문항 로더 | `problems_linear_fn.json` vs `problems_sys_eq.json` | 예상 · 데이터 | `problems_path(unit)` |
| B2 | GP-5 `grade.py` | 답 비교: 수 하나 vs 순서쌍 | 예상 · **코드** | `answer_type ∈ {number, expression, pair}`와 각 비교기 |
| B3 | GP-4 튜터 프롬프트 | 단원 용어 블록(기울기·절편 vs 가감법·대입법) | 예상 · 설정 | `unit_glossary` 문자열 |
| B4 | GP-5 오개념 매칭 | `misconceptions_lf.json` vs `misconceptions_sys_eq.json` | 예상 · 데이터 | `misconceptions_path(unit)` |
| B5 | `sim/errors.py` 주입기 | 오개념별 틀린 답 규칙 | 예상 · **코드** | `inject(problem, misconception)`이 단원별 규칙 테이블을 읽는 구조 |
| B6 | GP-6 BKT 파라미터 | 초기 숙련도·학습률·추측률·실수율 | 예상 · 설정 | `bkt_params(unit)` |
| B7 | `golden.students`/`mastery_shadow` | 숙련도를 단원별로 따로 쌓음 | 예상 · 스키마(데이터) | `(student, unit)` 복합 키 |

- 코드 분기 예상은 B2·B5 둘뿐이다. 나머지는 데이터·설정이어야 정상이다.

## 본문 (실제 분기)

| ID | 위치 | 무엇이 갈라지나 | 종류 | Subject Contract 후보 줄 | 발견 세션 | 커밋 |
| --- | --- | --- | --- | --- | --- | --- |
| B5 | `sim/errors.py` 주입기 | 오개념별 틀린 답 규칙 — 연립 문항은 연립 표(오개념 ID → 순서쌍 규칙 6종 + 적용 대상 아님 3종)를 읽고, 일차함수 문항은 1단계 OP 코드 표를 읽는다(`inject`·`topic_misconception`·`inputs_for`가 `unit_of(problem)`로 갈림 · 러너 `pick_injection`은 `inputs_for`만 부른다 · 실제 분기는 이 세 함수의 `if unit_of(...)`다) · 3단원째(S58): 일차부등식 표 — 부등식 문항은 부등식 표(오개념 ID 6개 → 범위 규칙 4종 + 적용 대상 아님 1종 · M0564·M0028은 같은 규칙 · 파일 `misconceptions_linear_ineq.json`과 ID 집합 대조)를 읽는다. 세 함수에 `if unit_of(problem) == LINEAR_INEQ_UNIT:` 각 1개 + 부등식 전용 함수(`_inject_linear_ineq`·`_li_*`·`_parse_inequality` — 문항 `inequality`를 `_LinearParser`로 분수 그대로 읽는다) · op_code는 연립과 같은 `OP_00` · 부등식 오개념이 일차함수·연립 문항에 오면 None | 코드 | `inject(problem, misconception)`이 단원별 규칙 테이블을 읽는 구조(지금은 세 함수의 if — 표 주도로 내리는 것은 3단계) | S40 · 3단원째 S58 | 커밋 015e9bf2 · S58 같은 커밋 |
| B1 | GP-2 문항 로더(`problems.py`) | 단원 → 문항 파일: `problems_linear_fn.json` vs `problems_sys_eq.json`. 표 `UNIT_PROBLEM_FILES`(딕셔너리)와 서버가 받는 단원 목록 `GOLDEN_UNITS`(환경변수)로 정한다. 세션 표 `golden.sessions.unit` 열에 단원을 두고 `next`·`answer`·`_graded`가 `load_problems(row.unit)`로 그 단원의 문항을 읽는다 — `if unit == …` 분기 없이 값만 넘긴다. 러너는 `--unit`으로 세션을 연다(단원이 기본값이 아니면 실행 메모에 `unit=…` 한 줄) | 데이터(S53 재분류 · 원 기록 설정 — 같은 꼴인 B4와 맞춤) | `problems_path(unit)` · `GOLDEN_UNITS` | S41 | 커밋 111f7c0e |
| B2 | GP-5 `grade.py` | 답 비교: 수 하나 vs 순서쌍 — `is_correct`가 `answer_kind == "pair"`면 `_parse_pair`(괄호·쉼표·`x=…, y=…`·`x=… y=…`·전각 쉼표·`−` · 접두·꼬리는 일차함수와 같은 규칙)와 `_same_pair`(성분마다 `_same_number` · 순서 고정)로 판정한다. 일차함수 경로는 그대로(특성화 32개 + 꼬리 보조 불변) | 코드 | `answer_type ∈ {number, expression, pair}`와 각 비교기 | S42 | 커밋 68b0852f |
| B3 | GP-4 튜터 사용자 프롬프트(`tutor.py` `build_user_prompt`) | 단원 용어 블록 한 줄 — 힌트 다음 줄에 `단원 용어: <단원 이름> — <용어 목록>`을 넣는다. 값은 설정 파일 `golden/tutor_glossary.yaml`(일차함수: 기울기·절편·대입 / 연립: 가감법·대입법·순서쌍·두 식을 모두 만족하는 값)을 `unit_glossary(unit)`이 읽고, 단원은 문항의 `unit` 칸(`problems.unit_of` · 칸이 없는 일차함수 문항은 기본값)이다. `if unit == …` 없이 표에서 값만 찾는다 · 설정에 없는 단원은 ValueError. 시스템 프롬프트 `tutor_prompt.md` 무변경(sha256 고정 테스트). 일차함수 사용자 프롬프트에도 한 줄이 더해졌다(지시문 할 일 1 · DECISIONS_AUTO S43) | 설정 | `unit_glossary(unit)` 문자열 | S43 | 커밋 12deb0c9 |
| B4 | GP-5 오개념 매칭(T2 · `eval/misconception.py`) | 단원 → (오개념 파일, 매칭용 표): `misconceptions_lf.json`·`misconception_answers_lf.json` vs `misconceptions_sys_eq.json`·`misconception_answers_sys_eq.json`(새 파일 · 주입기가 만든 102행 · 오개념 6종). 표 `UNIT_MISCONCEPTION_FILES`와 `misconceptions_path(unit)`·`answers_path(unit)`로 정하고, 매칭기는 문항의 단원으로 표를 고른다(api는 무변경 — 문항이 단원을 가진다). 매칭 규칙은 두 단원이 같은 코드다(`grade.is_correct` — 순서쌍은 B2가 처리) → B8 없음. 표 생성기 `sim/errors.py --answers-json --unit`은 입력 목록을 B5의 `inputs_for`에서 받고 파일 머리만 단원 표(`ANSWERS_MADE_BY`)에서 찾는다. 오개념 DB 전체는 읽지 않는다 | 데이터 | `misconceptions_path(unit)` · `answers_path(unit)` | S43 | 커밋 12deb0c9 |
| B9 | 앱 문제 화면(`problem_screen.dart`·`golden_api.dart`) | 순서쌍 문항 입력 안내 — 서버 `next` 응답의 `answer_kind`가 `pair`면 입력창 위에 「x, y 순서로 쉼표로 구분해 입력」 한 줄(판정 없음 · 필드가 없으면 `number`). 단원이 아니라 서버가 준 답 유형 값을 읽는다. 앱에 조건 하나(`answerKind == kAnswerKindPair`)가 있으나 기준이 서버 데이터라 지시문 제안대로 데이터로 적는다 — 문구를 서버가 내려주면 조건도 사라진다(S53 재분류 대상) | 코드 → 설정으로 바꿀 수 있음(S53 재분류 · 원 기록 데이터) | `answer_type`별 입력 안내 문구 | S43 | 커밋 12deb0c9 |
| B7 | GP-6 숙련도 저장(`store.py` `golden.student_units`·`golden.mastery_shadow.unit` · `api.py` `_graded`) | 숙련도를 단원별로 따로 쌓음 — 새 표 `golden.student_units`(복합 키 nickname+unit · `students`와 같은 열)에 단원마다 1행. `_graded`가 문항의 단원(`problems.unit_of(problem)`)을 키로 `get_mastery`·`set_mastery`·섀도(`get_shadow_mastery`·`record_mastery_shadow`)에 넘기고 응답 `mastery`는 그 단원 값이다. 세션 시작 응답 `mastery`는 첫 문항(cursor 0)의 단원 값. `if unit == …` 없이 값을 키로만 쓴다. 옛 값은 시작 시 1회 멱등 마이그레이션 `migrate_mastery_to_units`가 `students` → `unit='linear_fn'` 행으로 복사(ON CONFLICT DO NOTHING)하고, 섀도에는 `unit` 열을 ALTER로 더한 뒤 문항 ID로 단원을 다시 적는다(단원 → 문항 ID는 문항 파일 표 `UNIT_PROBLEM_FILES`를 그대로 돈다). `students`는 닉네임 대장으로 남고 그 `mastery` 열은 더 갱신하지 않는다 | 데이터(스키마) | `(student, unit)` 복합 키 · `mastery(student, unit)` | S46 | 커밋 227098dc |
| B8 | GP-2 문항 선택(`problems.py` `SESSION_MIXES`·`session_units`·`pick`·`find_problem` · `api.py` `start_session`·`next`·`answer`·`_graded`) | 세션 단원 값 → 내는 단원 목록: 표 `SESSION_MIXES`(`mixed` → `linear_fn`·`sys_eq`)에 있으면 그 단원들을 cursor 홀짝으로 번갈아(단원마다 cursor // 2로 따로 순환), 없으면 그 단원 하나(S41까지와 같다 · cursor % 문항 수). 세션이 받는 값은 `known_session_units()`(구성 단원이 모두 `GOLDEN_UNITS` 안일 때만 `mixed`). `next` 응답 `unit`은 이 문항의 단원이다. 표 조회(`.get`)라 `if unit == "mixed"`는 없다. 적응형 선택 없음(번갈아만 · 지시문 「하지 말 것」) | 설정 | `session_units(unit)` · 혼합 표 | S46 | 커밋 227098dc |
| B6 | GP-6 BKT 파라미터(`mastery/bkt.py` `bkt_params`·`update` · `mastery/__init__.py` `bkt_initial` · `api.py` `_shadow_mastery`) | 초기 숙련도·학습률·추측률·실수율(`p_init`·`p_transit`·`p_guess`·`p_slip` — 1단계 이름) — 단원 → 네 값을 설정 파일 `golden/mastery_params.yaml`에서 `bkt_params(unit)`이 읽는다(처음 한 번 · S43 `unit_glossary` 선례 · 틀린 설정 7종·모르는 단원은 ValueError). 단원은 판정한 문항의 단원(`problems.unit_of` · B7과 같은 값)이고 `_shadow_mastery`가 시작값(`bkt_initial(unit)`)과 갱신(`update(prior, correct, unit)`)에 값으로만 넘긴다. `if unit == …` 없음(숙련도 코드에 단원 이름 문자열·`unit ==` 비교가 없음을 테스트가 막는다). 일차함수 값은 1단계 상수 `GOLDEN_BKT_PARAMETERS`(0.2·0.3·0.2·0.1)를 글자까지 옮겼고(상수는 지움 · 특성화 불변), 연립 값은 제안값(일차함수 값 그대로 · S44·S49 정답률로 Kiki 확인 대기 · DECISIONS_AUTO S51) | 설정 | `bkt_params(unit)` | S51 | 커밋 afd7b359 |

- 분기 9개(B5 · 코드 · B1 · 데이터 · B2 · 코드 · B3 · 설정 · B4 · 데이터 · B9 · 코드 · B7 · 데이터(스키마) · B8 · 설정 · B6 · 설정). 코드 분기 수 3(S53 확정 · 종전 2 — B9를 코드로 다시 셈 · 아래 「최종」 절).
- **S51 판단:** B6은 예상대로 설정이다 — 단원별로 갈라지는 것은 설정 파일의 값뿐이고, 숙련도 코드는 단원을 표의 키로만 쓴다. 새 코드 분기 없음(B10 이후 번호 안 씀 · 코드 분기 수 2 그대로). 세 번째 단원은 `mastery_params.yaml`의 `units` 아래에 네 줄짜리 한 항목을 더하면 된다(코드 수정 없음 · 단원 집합이 문항 로더 표와 같아야 한다는 테스트가 빠뜨림을 막는다). 섀도 표·단원별 숙련도 표는 S46(B7) 그대로다.
- **S46 판단:** B7은 지시문 할 일 3대로 데이터다 — 숙련도 갱신은 단원 값을 키로만 쓴다. 혼합 세션의 문항 선택(B8)은 예상 목록에 없던 갈림이라 새 번호를 붙였다 — 세션 단원 값(`mixed`)에 따라 내는 단원이 달라지지만 표 조회라 설정이다. B8 번호는 S43이 「매칭 규칙 분기」 후보로 검토하고 "없음"으로 비워 둔 번호라 빈 번호 중 가장 작은 것으로 썼다(S43 줄의 「B8 없음」은 매칭 규칙 이야기다). 앱 결과 화면의 단원 표시는 서버 `unit` 값을 그대로 보일 뿐(`if (unit.isNotEmpty)`는 값의 유무 검사)이라 분기가 아니다. 러너 `--unit mixed`는 S46이 만들지 않았다(`load_problems("mixed")`가 ValueError — S47/S49 몫 · 보고 「다음 작업」).
- **S47 판단 — 새 분기 없음(분기 수·코드 분기 수 그대로):** ①러너 `--unit mixed`는 받는 값을 표(`UNIT_PROBLEM_FILES` + `SESSION_MIXES`)에서 읽고, 문항 은행을 `session_units(unit)`의 단원들로 합칠 뿐이다 — 내는 순서는 서버 `pick`(B8)이 정한다. `if unit == …`가 없고 B8의 표를 그대로 쓴다. ②단원 혼동 지표(`sim/metrics.py` `unit_confusion`)는 문항의 단원(`unit_of`)으로 B3의 설정 파일(`tutor_glossary.yaml`)을 찾아 "다른 단원 낱말"을 센다 — 모든 단원에 같은 규칙(자기 단원 낱말 제외 · 더 긴 설정 낱말 가리기)이고 단원 이름으로 갈라지는 줄이 없다. 골든 패스 밖의 측정 코드이며 기록만 한다(차단 아님). ③야간 워크플로 240(단원마다 스텝 하나)은 CI 설정이다 — 골든 패스 동작이 아니다. 세 번째 단원은 두 표와 설정 파일에 한 항목씩 더하면 러너·지표 코드를 고치지 않는다.
- **S43 판단:** 러너 `--unit`(S41)은 세션 생성 때 단원을 넘기기만 한다(실행 메모 한 줄은 B1 줄에 이미 적었다) — 새 분기 아님. 매칭 규칙이 단원별로 갈라지지 않아 B8은 없다. 야간 워크플로 스텝은 공통 규칙 3(워크플로는 S47만 고친다)에 따라 S47로 넘겼다.
- **B1(데이터)의 첫 흔적(정식 줄은 S41):** S40이 `problems.py`의 `load_problems`에 환경변수 `GOLDEN_PROBLEMS_PATH` 덮어쓰기 한 줄을 넣었다(단원 스위치 전에 연립 720세션을 돌리려는 임시 장치 · 단원 값으로 갈라지지 않고 경로만 바꾼다). S41이 `unit`으로 대체하며 지운다 — 그때 B1 줄을 적는다. **(S41: 지웠고 위 B1 줄을 적었다.)**

## 세션별 변경 줄 수 (골든 코드만 · `.py`·`.dart` · 데이터·설정 파일 제외)

| 세션 | 명령 | 더한 줄 | 뺀 줄 | 파일 |
| --- | --- | --- | --- | --- |
| S41 | `git diff --numstat origin/main -- src/backend/golden src/mobile/lib/golden`(`.py`·`.dart`만 · 기준 main `a0477512`) | 99 | 26 | `api.py` +19/−6 · `problems.py` +36/−7 · `sim/run.py` +20/−6 · `store.py` +24/−7 |
| S42 | `git diff --numstat <S41 커밋 4d7d0026> -- src/backend/golden src/mobile/lib/golden`(`.py`·`.dart`만) | 41 | 0 | `grade.py` +41/−0 |
| S43 | `git diff --numstat a1d20c2c -- src/backend/golden src/mobile/lib/golden`(`.py`·`.dart`만 · 기준 main `a1d20c2c`) | 169 | 34 | `eval/misconception.py` +58/−24 · `tutor.py` +45/−2 · `sim/errors.py` +27/−7 · `problems.py` +10/−0 · `eval/__init__.py` +2/−1 · `golden_api.dart` +14/−0 · `problem_screen.dart` +13/−0 |
| S41~S43 합계 | 위 세 줄의 합 | 309 | 60 | 파이썬 9개(`api.py`·`problems.py`·`sim/run.py`·`store.py`·`grade.py`·`eval/misconception.py`·`eval/__init__.py`·`tutor.py`·`sim/errors.py`) + Dart 2개 — 데이터·설정(`tutor_glossary.yaml`·`misconception_answers_sys_eq.json`)과 테스트는 세지 않는다 |
| S46 | `git diff --numstat a99e0c13 -- src/backend/golden src/mobile/lib/golden`(`.py`·`.dart`만 · 기준 main `a99e0c13`) | 198 | 40 | `store.py` +108/−22 · `problems.py` +47/−0 · `api.py` +27/−18 · `golden_api.dart` +6/−0 · `result_screen.dart` +10/−0 |
| S51 | `git diff --numstat 04a0a181 -- src/backend/golden src/mobile/lib/golden`(`.py`·`.dart`만 · 기준 main `04a0a181`) | 71 | 14 | `mastery/bkt.py` +54/−7 · `mastery/__init__.py` +12/−5 · `api.py` +5/−2 — 설정 파일 `golden/mastery_params.yaml`과 테스트는 세지 않는다 |

- **S41~S43 줄 수 확정(S45 · 관문 ②):** `git diff --numstat a0477512 8bb7b282 -- src/backend/golden src/mobile/lib/golden`(S40 머지 #2039 → S43 머지 #2042 · `.py`·`.dart`만) → **+309 / −60 · 11파일**. 위 세 세션 합계와 같다(그 사이 #2041은 골든 코드를 바꾸지 않았다).
- **S45 분기 집계(잠정 분류 · 세기만 · 정리하지 않음):** 본문 6줄 — 코드 2(B5 주입기 · B2 판정 pair) · 설정 2(B1 문항 로더 · B3 튜터 용어) · 데이터 2(B4 오개념 매칭 · B9 앱 입력 안내 — S53 재분류 대상). 예상 B6·B7(BKT 파라미터·숙련도 저장 — S51 단계)은 아직 본문에 없고, B8은 S43이 「없음」으로 판단했다. `F-Q1` 잠정 판정 칸: 코드 2 → 0~3 「예」 구간(확정은 S53·S54).

## 최종 (S53 · 2026-12-03 · 판정 기준 main `e0a1b45f`)

> 코드를 다시 읽어 종류를 확정했다(분기를 정리하지 않았다 — 3단계). 「코드 → 설정으로 바꿀 수 있음」은 코드로 센다.

### 1. 분기별 확정 분류

| ID | 확정 종류 | 다시 읽은 근거(파일 · 무엇이 단원마다 다른가) |
| --- | --- | --- |
| B1 | 데이터 | `problems.py` `UNIT_PROBLEM_FILES` 표 조회 + `problems_path`의 "모르는 단원" 검사뿐 — 단원마다 다른 것은 문항 **파일**. S41은 설정으로 적었으나 같은 꼴(단원 → 파일 이름 표)인 B4가 데이터라 맞췄다(분류만 바뀜 · 코드 분기 수 영향 없음) |
| B2 | 코드 | `grade.py` `is_correct`의 `if problem["answer_kind"] == "pair":` + 순서쌍 전용 함수 `_parse_pair`·`_same_pair`. 답 유형마다 비교 **함수**가 다르다 |
| B3 | 설정 | `tutor.py` `unit_glossary(unit)` — `golden/tutor_glossary.yaml`의 값을 표에서 찾을 뿐 `if unit` 없음 |
| B4 | 데이터 | `eval/misconception.py` `UNIT_MISCONCEPTION_FILES` 표 → 단원별 오개념·답 표 **파일**. 매칭 규칙은 두 단원 같은 코드(`grade.is_correct`) |
| B5 | 코드 | `sim/errors.py` `inject`·`inputs_for`·`topic_misconception` 세 함수의 `if unit_of(problem) == SYS_EQ_UNIT:`와 연립 전용 규칙 함수(`_inject_sys_eq`·`_se_*`) · 3단원째(S58): 일차부등식 표 — 같은 세 함수의 `if unit_of(problem) == LINEAR_INEQ_UNIT:`와 부등식 전용 규칙 함수(`_inject_linear_ineq`·`_li_*`) · 종류는 코드 그대로(B5 한 줄에 더함 · 새 번호 없음) |
| B6 | 설정 | `mastery/bkt.py` `bkt_params(unit)` — `golden/mastery_params.yaml` 값만 다름 · `unit ==` 비교 없음(테스트가 막음) |
| B7 | 데이터 | `store.py` `golden.student_units`(nickname+unit 복합 키) · `mastery_shadow.unit` — 단원은 **키 값**으로만 쓰인다 |
| B8 | 설정 | `problems.py` `SESSION_MIXES`(`mixed` → 두 단원) 표 조회 · `pick`은 cursor 홀짝 공식 하나 |
| B9 | 코드 | `problem_screen.dart`의 `if (problem != null && problem.answerKind == kAnswerKindPair)` — 앱 코드에 **if문**이 있고, 새 답 유형마다 이 조건과 상수(`golden_api.dart` `kAnswerKindPair`)를 더해야 한다. 기준이 서버 데이터라는 S43 근거는 "설정으로 바꿀 수 있음"의 근거다(안내 문구를 서버가 내려주면 사라짐) — 규칙대로 코드로 센다 |

- **집계: 분기 9개 = 코드 3(B2·B5·B9) · 설정 3(B3·B6·B8) · 데이터 3(B1·B4·B7).** 번호 B10 이상 없음.
- 코드 분기 3개 중 둘(B2·B9)은 단원이 아니라 **답 유형**(`answer_kind`)으로 갈린다 — 같은 답 유형을 쓰는 단원을 더하면 둘 다 그대로다. 단원 이름으로 직접 갈리는 코드는 B5(시뮬레이터 주입기) 하나다.
- 민감도: B9를 S43 기록(데이터)대로 두면 코드 2. 어느 쪽이든 0~3 구간이다.

### 2. 다시 읽으며 본 「분기 아님」 (번호를 붙이지 않은 이유)

- `eval/leak_guard.py`(GP-4 누출 막기)의 수 정답/그 밖 갈림 — 1단계부터 있던 **답 모양** 갈림이고 순서쌍 전용 줄이 없다(순서쌍은 일반 글자 경로를 탄다 · `git log`상 2단계 단원 작업이 이 파일을 바꾸지 않았다).
- `golden/content/`(문항 파이프라인 S37~S39 · 2,936줄) — `if unit`이 없고 **연립방정식 하나에 고정**돼 있다(스펙 경로 `spec_sys_eq.yaml` · `equations` 2개 · 답 `(a, b)` · 계수 유사도 키 · V2 연립 재검산). 단원에 따라 갈라지는 코드가 아니라 단원 하나짜리 코드라 장부 줄이 아니다. 세 번째 단원에는 영향이 크다(아래 3절 ③).
- `sim/student_compare.py` `demo_wrong_answer`(1단계 비교 도구 · 수/식만) · `store.py` `LEGACY_MASTERY_UNIT`(시작 시 1회 옮김) — 골든 패스 동작이 아니거나 단원으로 갈라지지 않는다.

### 3. 세 번째 단원 추가 시 수정 줄 수 추정 (예: 중2 일차부등식 · 답 `x < 3` 꼴 · 골든 코드 `.py`·`.dart`만)

가정: 단원 ID 하나·문항 30개·오개념 파일은 파이프라인이 만든다. 답이 부등식이라 **새 답 유형**(`answer_kind = inequality`)이 생긴다. 줄 수 근거는 2단계 실측(S42 · S43 · S40).

| 분기 | 이 분기에서 고칠 줄 | 근거 |
| --- | --- | --- |
| B1 | 1 | `UNIT_PROBLEM_FILES`에 한 항목(`GOLDEN_UNITS` 기본값은 표 전부라 손댈 것 없음) |
| B8 | 0 | 혼합 표는 두 단원 그대로 둬도 된다(세 단원 혼합을 원하면 +1) |
| B3 | 0 | `tutor_glossary.yaml` 한 항목(설정 파일 · 세지 않음) |
| B6 | 0 | `mastery_params.yaml` 한 항목(설정 파일 · 세지 않음 · 단원 집합 테스트가 빠뜨림을 막음) |
| B4 | 2 | `UNIT_MISCONCEPTION_FILES` 한 항목 + 표 생성기 머리 표 `ANSWERS_MADE_BY` 한 항목 |
| B7 | 0 | 단원은 키 값 — 스키마 그대로 |
| B2 | 40 | 부등식 읽기·비교 함수와 `if` 한 줄 — 순서쌍(S42 · `grade.py` +41/−0) 실측과 같은 규모로 잡음 |
| B9 | 11 | 앱 상수 1 + 입력 안내 위젯 약 10 — 순서쌍 안내(S43 · `problem_screen.dart` +13) 실측 기준(모델 필드 `answerKind`는 이미 있어 `golden_api.dart` +14는 다시 들지 않음) |
| B5 | 8 | 세 함수의 `if`에 새 단원 갈래 각 2~3줄 + 단원 상수 1 |
| **합계(분기 배선 + 답 유형)** | **62** | B2 40 + B9 11 + B5 8 + B4 2 + B1 1 |

- **판정 축 「50줄 아래면 2단계 성공」: 일차부등식 기준 62줄로 넘는다.** 넘는 원인은 새 답 유형 비교기(B2 40 · B9 11)다. 같은 답 유형(수·식·순서쌍)을 쓰는 단원이면 B2·B9가 0이라 **11줄**(B1 1 + B4 2 + B5 8)로 50 아래다. 추정 범위는 일차부등식 약 55~70줄(B2를 S42 실측 ±15줄로 잡은 폭).
- **합계에 넣지 않은 단원 고유 코드(따로 적는다):** ①주입기 규칙 표 — 연립 실측 S40 `sim/errors.py` +285(오개념별 틀린 답 계산 · 단원의 내용이라 배선이 아니다) ②문항 파이프라인 `golden/content/` — 연립에 고정된 V1 모양 검사·V2 재검산·V3 계수 유사도·확정 검사(`review.validate_problems`)를 부등식용으로 다시 써야 한다. 줄 수는 추정하지 않았다(미확인 — 2,936줄 중 단원 고유 부분을 가르지 않았다). 이 둘을 넣으면 수백 줄 규모다.
- 비교 기준: 두 번째 단원을 흐르게 한 S41~S43 골든 코드는 **+309/−60 · 11파일**(S45 확정 · S53 재확인). 같은 일을 세 번째 단원에 하면 배선은 62줄로 약 1/5이다.

### 4. `git diff --stat` 재확인 (완료 기준 ④)

- `git diff --stat a0477512 8bb7b282 -- 'src/backend/golden/*.py' 'src/mobile/lib/golden/*.dart'` → `11 files changed, 309 insertions(+), 60 deletions(-)`. `--numstat` 파일별 합(`api.py` +19/−6 · `eval/__init__.py` +2/−1 · `eval/misconception.py` +58/−24 · `grade.py` +41/−0 · `problems.py` +46/−7 · `sim/errors.py` +27/−7 · `sim/run.py` +20/−6 · `store.py` +24/−7 · `tutor.py` +45/−2 · `golden_api.dart` +14/−0 · `problem_screen.dart` +13/−0)도 같다. S45 확정값과 일치한다(위 「세션별 변경 줄 수」 표의 S41 줄은 `problems.py` +36/−7, S43 줄은 +10/−0 — 합 +46/−7로 맞는다).

### 5. `F-Q1` 잠정 판정 (S53 · 확정은 S54)

- **잠정: 「예」(코드 분기 3 · 0~3 구간의 위 끝).** 골든 패스가 단원을 거의 모른다 — 단원 이름으로 직접 갈리는 코드는 시뮬레이터 주입기 B5 하나이고, B2·B9는 답 유형으로 갈린다.
- **함께 적는 둘:** S41~S43 골든 코드 +309/−60 · 세 번째 단원 추정 62줄(일차부등식 · 새 답 유형) — 50줄 기준을 넘는다. 같은 답 유형 단원이면 11줄.
- 3단계에 넘길 것(정리는 하지 않음): ①답 유형 비교기를 등록표 하나로(B2) ②입력 안내 문구를 서버가 내려주기(B9) ③주입기 단원 갈림을 표 조회로(B5) ④문항 파이프라인의 단원 고정 풀기(`golden/content/`). ①②가 되면 새 답 유형 단원도 배선 줄이 50 아래로 내려갈 것으로 본다(추정 · 미검증).

## 3단원째 — 옛 방식 연결 (S59 · 2026-12-04 · 시작 커밋 main `c97397cf` · 인용 F-Q2)

> 세 번째 단원(중2 일차부등식 `linear_ineq` · 답 유형 `range`)을 2단계와 같은 옛 방식으로 넣었다. 분기를 정리하지 않았다(정리는 S62~S69). 각 줄은 이 장부와 같은 커밋에 있다.

| ID | 위치 | 무엇이 갈라지나(3단원째) | 종류 | Subject Contract 후보 줄 | 발견 세션 | 커밋 |
| --- | --- | --- | --- | --- | --- | --- |
| B1 | GP-2 문항 로더(`problems.py`) | `UNIT_PROBLEM_FILES`에 `linear_ineq` → `problems_linear_ineq.json` 한 항목. `GOLDEN_UNITS` 기본값은 표 전부라 손대지 않았다 | 데이터(그대로) | `problems_path(unit)` | S59 | 이 장부와 같은 커밋 |
| B8 | GP-2 혼합 세션(`problems.py` `SESSION_MIXES`) | `mixed`가 세 단원을 순환(커서 % 3) — 표의 값만 바꿈 · `pick` 공식은 그대로 | 설정(그대로) | 혼합 구성 표 | S59 | 이 장부와 같은 커밋 |
| B2 | GP-5 `grade.py` | 답 비교 셋째 갈래 — `is_correct`에 `if problem["answer_kind"] == "range":` + 범위 전용 `_parse_range`(부등호 표기 통일 · 방향 뒤집기 · 한쪽 `x`·다른 쪽 수만) → SymPy `solveset` 구간 동치 | 코드(그대로 · 3단원째) | `answer_type ∈ {number, pair, range, expression}`와 각 비교기 | S59 | 이 장부와 같은 커밋 |
| B3 | GP-4 튜터 용어(`golden/tutor_glossary.yaml`) | `linear_ineq` 한 항목(일차부등식 · 부등호·부등호의 방향·해의 범위·양변에 음수를 곱하거나 나눌 때 · 숫자 없음) | 설정(그대로) | `unit_glossary` | S59 | 이 장부와 같은 커밋 |
| B4 | GP-5 오개념 매칭(`eval/misconception.py`) | `UNIT_MISCONCEPTION_FILES`에 `linear_ineq` → (`misconceptions_linear_ineq.json`(S56), `misconception_answers_linear_ineq.json`(S59 새 파일 · 주입기 81행)) 한 항목 + 표 생성기 머리 `ANSWERS_MADE_BY` 한 항목 | 데이터(그대로) | `misconceptions_path(unit)` | S59 | 이 장부와 같은 커밋 |
| B6 | GP-6 BKT(`golden/mastery_params.yaml`) | `linear_ineq` 네 값(제안값 · 일차함수 값에서 시작) | 설정(그대로) | `bkt_params(unit)` | S59 | 이 장부와 같은 커밋 |
| B9 | 앱 문제 화면(`problem_screen.dart`·`golden_api.dart`) | 범위 문항 입력 안내 — `if (problem != null && problem.answerKind == kAnswerKindRange)` 조건 하나를 순서쌍 조건 옆에 그대로 더함 + 상수 2개(`kAnswerKindRange`·`kRangeInputGuide` · 숫자 없는 문구) | 코드(그대로 · 3단원째) | 입력 안내를 서버가 내려주기 | S59 | 이 장부와 같은 커밋 |
| B5 | `sim/errors.py` 주입기 | (S58이 이미 3단원째를 넣었다 — 위 「최종」 표 B5 줄) · S59는 표 생성기 머리 한 줄만(B4 줄에 셈) | 코드(그대로) | 단원별 규칙 테이블 | S58 | #2066·#2068 |

- **새 번호 없음(B10 이상 안 씀).** B7(단원별 숙련도 저장)은 단원이 키 값이라 고칠 것이 없었다.
- **분기 아님으로 본 것 둘(번호 없음):** ①M1 정규화(`sim/metrics.py` `_normalize`) — 부등호 표기(`≤`·`≥`·`\le`·`\leq`·`\ge`…)를 ASCII로 바꾼 뒤 LaTeX 명령을 지운다. 단원·답 유형으로 갈라지지 않고 모든 문장에 같은 코드가 돈다. 없으면 `$x \le -5$`가 `x-5`가 되어 정답 `x <= -5`의 유출을 M1·누출 막기(`eval/leak_guard.py`가 같은 함수를 부른다)가 놓친다(S59 실측 · 테스트가 막는다). ②야간 스모크(`.github/workflows/golden-sim-nightly.yml`)에 셋째 단원 스텝 — 3단계 공통 규칙 12(단원 수 × 120)를 따른 CI 설정이다.
- **집계(3단원째):** 코드 분기 수 3 그대로(B2·B5·B9 — 셋 모두 갈래가 하나씩 늘었다) · 설정 3 · 데이터 3.

### 세 번째 단원 코드 줄 수 (S59 · 할 일 ⑨)

| 무엇 | 명령 | 더한 줄 | 뺀 줄 | 파일 |
| --- | --- | --- | --- | --- |
| S59 세 번째 단원 코드 줄 수 | `git diff --numstat c97397cf -- 'src/backend/golden/*.py' 'src/mobile/lib/golden/*.dart'`(커밋 전 작업 트리 · 테스트·데이터·설정 제외) | **107** | 4 | `grade.py` +57 · `sim/metrics.py` +19/−1 · `problems.py` +6/−3 · `eval/misconception.py` +2 · `sim/errors.py` +1 · `problem_screen.dart` +14 · `golden_api.dart` +8 |
| 2단계 S53 추정 | 위 「최종」 3절 | 62 | — | B2 40 · B9 11 · B5 8 · B4 2 · B1 1 |
| 같은 범위로 맞춘 추정 | S53 추정에서 S58이 먼저 쓴 B5 8줄을 뺌 | 54 | — | — |

- **비교:** 실측 107줄은 S53 추정 62줄의 1.7배, S59가 할 일만 맞춘 추정 54줄의 약 2.0배다. 추정과 가장 다른 곳은 ①B2 `grade.py` +57(추정 40 — 표기 통일 표·방향 뒤집기·한쪽 `x` 검사·주석이 순서쌍보다 많았다) ②추정에 없던 M1 정규화 +19(새 답 유형이 유출 검사의 정규화를 건드렸다 — 분기는 아니지만 새 답 유형의 비용이다).
- 주석·빈 줄을 뺀 줄은 약 79줄이다(문서 문자열 포함 · 참고). 판정은 2단계와 같은 방법(`--numstat` 더한 줄)으로 한다.
- 같은 답 유형 단원이면 이번 줄 중 B2·B9·M1 정규화(+98)가 없어 약 9줄이다(B1 2 · B4 3 · 표 생성기 1 · 그 밖 설정 파일).

### 리스크 표 1행 (할 일 ⑨ — 2배(100줄) 초과)

| 리스크 | 숫자 | 영향 | 대응 |
| --- | --- | --- | --- |
| 새 답 유형 하나가 골든 코드 100줄을 넘게 든다 | 실측 107줄 > 100줄(S53 추정 62의 2배 기준) | 3단계 Contract(S61~)가 답 유형 비교기 4종을 core로 옮길 때 B2·B9뿐 아니라 **유출 검사 정규화**도 답 유형의 몫으로 함께 옮겨야 한다 — S53 「3단계에 넘길 것」 목록에 없던 항목 | 지시문대로 **S60을 한 세션 더 써서 2단계 분기를 다시 센다**(보고 권고) · S60·S61 설계 메모에 「답 유형 = 비교기 + 입력 안내 + 유출 정규화」 세 짝을 적는다 |

## 장부 완성 — 세 단원의 값과 3/3·2/3·1/3 (S60 · 2026-12-05 · 판정 기준 main `e029b57d` · 인용 F-Q1)

> 분기 줄마다 세 단원(일차함수 `linear_fn` · 연립일차방정식 `sys_eq` · 일차부등식 `linear_ineq`)의 **실제 값**을 코드·설정·데이터에서 읽어 적었다. 라벨은 "세 값 중 서로 다른 값의 수"다 — **3/3** 셋 다 다름 · **2/3** 둘이 같고 하나가 다름 · **1/3** 셋 다 같음(상수). 3/3·2/3이 Contract 필드 또는 단원 폴더 파일 후보이고, 1/3은 상수 후보다. 설계하지 않았고(S61) 분기를 고치지 않았다(코드 변경 0).

### 1. 분기 B1~B9 — 세 값

| ID | 무엇이 갈라지나 | `linear_fn` | `sys_eq` | `linear_ineq` | 라벨 | 읽은 곳 |
| --- | --- | --- | --- | --- | --- | --- |
| B1 | 문항 파일 | `problems_linear_fn.json`(30) | `problems_sys_eq.json`(30) | `problems_linear_ineq.json`(30) | **3/3** | `problems.py` `UNIT_PROBLEM_FILES` |
| B2 | 답 유형 → 비교 함수 | `number` 24 · `expression` 6 (**두 가지**) | `pair` 30 | `range` 30 | **3/3** | 문항 파일 `answer_kind` 칸 집계 · `grade.py` `is_correct` 228·235·243행 |
| B3 | 튜터 용어 블록 | 일차함수 · 낱말 3개 | 연립일차방정식 · 낱말 4개 | 일차부등식 · 낱말 4개 | **3/3** | `golden/tutor_glossary.yaml` |
| B4 | 오개념 파일 · 매칭용 표 | 11개 · 표 70행 | 9개 · 표 102행 | 6개 · 표 81행 | **3/3** | `eval/misconception.py` `UNIT_MISCONCEPTION_FILES` · 각 파일 `misconceptions`·`count` |
| B5 | 주입기 규칙 표 | 오개념 11 + OP 코드 8 = 입력 19 (OP 코드 표 `_RULES`) | 입력 9 (규칙 6 + 적용 대상 아님 3 · `_se_*`) | 입력 6 (규칙 4 + 적용 대상 아님 1 · `_li_*` · M0564·M0028은 같은 규칙) | **3/3** | `sim/errors.py` `MISCONCEPTION_RULES`·`OP_RULES`·`SYS_EQ_RULES`·`LINEAR_INEQ_RULES`·`*_INPUTS` |
| B6 | BKT 네 값 | 0.2 · 0.3 · 0.2 · 0.1 | 0.2 · 0.3 · 0.2 · 0.1 | 0.2 · 0.3 · 0.2 · 0.1 | **1/3** | `golden/mastery_params.yaml` |
| B7 | 숙련도 저장 키 | (닉네임, 단원) | (닉네임, 단원) | (닉네임, 단원) | **1/3** | `store.py` `golden.student_units` 복합 키 |
| B8 | 혼합 세션 참여 | `mixed`에 들어감 | `mixed`에 들어감 | `mixed`에 들어감 | **1/3** | `problems.py` `SESSION_MIXES` |
| B9 | 앱 입력 안내 | 없음(`number`·`expression`) | 순서쌍 안내 `kPairInputGuide` | 부등호 안내 `kRangeInputGuide` | **3/3** | `problem_screen.dart` 89·103행 · `golden_api.dart` |

- **B2의 사실 하나(설계 전 기록):** 일차함수는 한 단원 안에 답 유형이 두 가지다(`number` 24 · `expression` 6). 답 유형은 지금 **문항마다** 붙어 있다(`answer_kind` 칸 · 단원 칸이 아니다). 연립·부등식은 30문항이 한 유형이다. 공유 계약 `unit.yaml` 초안의 `answer_type` 한 값은 일차함수를 그대로 담지 못한다 — 어떻게 담을지는 S61이 정한다(여기서는 적기만 한다).
- **B5의 사실 하나:** 같은 오개념 ID가 단원마다 **다른 규칙**이다 — `M0021`은 연립에서 `_se_transpose_sign`, 부등식에서 `_li_transpose_sign` · `M0022`·`M0023`도 같다. 규칙은 오개념 ID가 아니라 (단원, 오개념 ID)에 붙는다. 오개념 파일 두 개(연립·부등식)가 `M0021`~`M0023` 세 ID를 함께 갖는다.
- **B6이 1/3인 까닭:** 연립·부등식 값은 측정이 아니라 **제안값**(일차함수 값을 그대로 옮김 · S51·S59 · `DECISIONS_AUTO.md`)이다. 셋 다 같은 것은 단원 사이의 사실이 아니라 아직 보정하지 않았다는 뜻이다. 상수 후보로 적되 근거를 함께 적는다.

### 2. 분기 번호는 없지만 Contract가 알아야 할 단원별 값 (같은 방법으로 읽음)

| 항목 | `linear_fn` | `sys_eq` | `linear_ineq` | 라벨 | 읽은 곳 |
| --- | --- | --- | --- | --- | --- |
| 단원 이름(`name_ko`) | 일차함수 | 연립일차방정식 | 일차부등식 | **3/3** | `tutor_glossary.yaml` `name_ko` |
| 학년 | 중2 | 중2 | 중2 | **1/3** | 단원 스펙 `grade`(연립·부등식) · 1단계 공유 계약(일차함수) |
| 성취기준 코드(문항 `concept`) | `[9수02-14]`·`[9수02-15]`·`[9수02-16]` | `[9수02-13]` | `[9수02-12]` | **3/3** | 문항 파일 `concept` 칸 |
| 문항 ID 접두 | `LF-` | `SE-` | `LI-` | **3/3** | 문항 파일 `id` |
| 문항의 식 칸(주입기·재검산이 읽음) | 없음(본문에서 읽음) | `equations`(식 2개) | `inequality`(식 1개) | **3/3** | 문항 파일 키 집합 |
| 문항의 `unit` 칸 | **없음**(기본값 `DEFAULT_UNIT`으로 채움) | `sys_eq` | `linear_ineq` | **2/3** | `problems.py` `unit_of` · `store.py` `server_default 'linear_fn'` |
| 문항의 `difficulty`·`misconception_ids`·`cand_id` 칸 | 없음 | 있음(난이도 8·14·8) | 있음(난이도 8·14·8) | **2/3** | 문항 파일 키 집합 |
| 문항 출처 | 저작(`authored:S3`)·코퍼스 | 파이프라인 | 파이프라인 | **2/3** | 문항 파일 `source` |
| 문항 스펙 파일 | 없음 | `golden/content/spec_sys_eq.yaml` | `golden/content/spec_linear_ineq.yaml` | **2/3** | `golden/content/` |
| 주입기 `op_code` | `OP_01`~`OP_08` | `OP_00` | `OP_00` | **2/3** | `sim/errors.py` |
| 개념 오개념(P3 페르소나가 먼저 씀) | 문항 종류로 정함(기울기 문항 → `M0568`) | 문항 `misconception_ids` 중 연립 표의 첫 ID | 문항 `misconception_ids` 중 부등식 표의 첫 ID | **2/3** | `sim/errors.py` `topic_misconception` |
| 되묻기 상한 | 3 | 3 | 3 | **1/3** | `tutor.py` `MAX_TUTOR_TURNS` |

- 2/3인 줄 여섯 개(문항 `unit` 칸 · 문항의 난이도·오개념·후보 칸 · 출처 · 스펙 파일 · `op_code` · 개념 오개념)는 모두 **일차함수가 혼자 다르다.** 일차함수만 1단계에 손으로(또는 코퍼스에서) 만들었고 나머지 둘은 2단계 파이프라인으로 만들었기 때문이다. 단원의 성질이 아니라 **만든 시기의 차이**다 — 필드로 둘지, 일차함수 데이터를 맞춰 상수로 만들지는 S61이 정한다.

### 3. S53 분류(데이터·설정·코드) 세 단원 기준 재확인 (할 일 ③)

| ID | S53 분류 | 세 단원 기준 | 근거 |
| --- | --- | --- | --- |
| B1 | 데이터 | 데이터 — 그대로 | 셋째 단원도 표에 파일 한 항목(S59) · `if unit` 없음 |
| B2 | 코드 | 코드 — 그대로 | `if problem["answer_kind"] == …` 갈래 3개(`pair`·`range`·`expression`) + 전용 함수. 단원이 아니라 답 유형으로 갈림 |
| B3 | 설정 | 설정 — 그대로 | 설정 파일 한 항목 · 표 조회 |
| B4 | 데이터 | 데이터 — 그대로 | 표에 파일 짝 한 항목 |
| B5 | 코드 | 코드 — 그대로 | 세 함수에 `if unit_of(problem) == …` 각 2개(연립·부등식) = 6줄 · 단원 이름으로 직접 갈리는 유일한 곳 |
| B6 | 설정 | 설정 — 그대로(값은 1/3) | 설정 파일 한 항목 · `unit ==` 없음 |
| B7 | 데이터(스키마) | 데이터 — 그대로(1/3) | 단원은 키 값 · 셋째 단원에서 고친 줄 0 |
| B8 | 설정 | 설정 — 그대로(1/3) | 표의 값만 바뀜(두 단원 → 세 단원) |
| B9 | 코드 | 코드 — 그대로 | 앱 `if (… answerKind == …)` 2개 · 답 유형으로 갈림 |

- **집계(세 단원): 분기 9개 = 코드 3(B2·B5·B9) · 설정 3(B3·B6·B8) · 데이터 3(B1·B4·B7).** S53과 같다.

### 4. 2단계 분기 다시 세기 (할 일 ④ · S59 107줄이 추정의 약 2배)

S59 실측 107줄은 S53 추정 62줄의 1.7배, 같은 범위로 맞춘 추정 54줄의 약 2.0배였다(위 S59 절). 지시문 ④대로 2단계 분기를 장부 기록이 아니라 **코드에서 다시 셌다.**

- 방법: `src/backend/golden`(`content/`·`driver/`·`rescue/` 제외)의 `.py`에서 단원·답 유형으로 갈리는 줄을 정규식으로 전부 찾고(`unit_of(…) ==` · `unit ==` · `if unit` · `answer_kind == ` · `… not in <단원 표>`), Dart는 `src/mobile/lib/golden`에서 `answerKind ==`와 단원 이름 문자열을 찾았다. 찾은 줄마다 장부 줄에 대응시켰다.
- **단원 이름으로 갈리는 줄:** `sim/errors.py` 621·624·1218·1220·1244·1247행 — 6줄 모두 B5. 다른 파일에는 없다.
- **답 유형으로 갈리는 줄:** `grade.py` 228·235·243행(B2) · `problem_screen.dart` 89·103행(B9). 그 밖에 1단계부터 있던 수/식 갈림(`sim/errors.py` 235·290행 · `sim/seed_extract.py` 410행 · `sim/student_compare.py` 70행 · `eval/leak_guard.py`의 수 정답 정규식)은 일차함수 안의 답 모양 갈림이라 S53이 「분기 아님」으로 본 그대로다. 다만 Contract가 답 유형을 core로 옮길 때 **이 넷도 답 유형의 몫**이다(S59 리스크 표의 「비교기 + 입력 안내 + 유출 정규화」에 시뮬레이터 쪽 넷이 더해진다).
- **단원 표 조회:** `problems.py` 95행(B1) · `eval/misconception.py` 62행(B4) · `tutor.py` 108행(B3) · `mastery/bkt.py` 116행(B6) · `sim/metrics.py` 459·519·522행(단원 혼동 지표 · S47 「분기 아님」) · `store.py` 249·409행(B7 키 비교).
- **장부에 없는 갈림: 0개.** 2단계 분기 수는 9개 그대로이고 B10 이상 번호를 쓰지 않는다. 107줄이 추정을 넘은 까닭은 분기를 덜 센 것이 아니라 **분기 하나(B2 · 새 답 유형)의 몸집**을 작게 잡은 것이다(S59 절 「비교」).
- **골든 패스 밖에서 답 유형으로 갈리는 곳(장부 대상 아님 · S57 판단 그대로):** 문항 파이프라인 `content/`의 `answer_type == "pair"`/`"range"` 갈림 — `verify.py` 147·149·235·323·421·513·960행 · `review.py` 212·250·258행. S53 때는 연립 하나에 고정돼 있었고 S57이 답 유형 갈림으로 바꿨다. 골든 패스 동작이 아니라 장부 줄은 아니지만, Contract가 `answer_type`을 정할 때 이 파이프라인도 같은 값을 읽는다.

### 5. 요약 — 필드 후보와 상수 후보 (할 일 ⑤)

**필드 후보(3/3·2/3)**

| 후보 | 라벨 | 다른 값을 가진 단원(예) | 지금 사는 곳 |
| --- | --- | --- | --- |
| 문항 파일 | 3/3 | 셋 다 | 표 `UNIT_PROBLEM_FILES` → 단원 폴더 `problems.json`(이름 고정이면 필드 아님) |
| 답 유형 | 3/3 | `sys_eq` `pair` · `linear_ineq` `range` (일차함수는 문항마다 `number`/`expression`) | 문항 `answer_kind` 칸 |
| 튜터 용어 | 3/3 | 셋 다 | `tutor_glossary.yaml` → `glossary.md` |
| 오개념 파일 · 매칭용 표 | 3/3 | 셋 다 | 표 `UNIT_MISCONCEPTION_FILES` → `misconceptions.json` |
| 주입기 규칙 표 | 3/3 | 셋 다(같은 ID도 단원마다 다른 규칙) | `sim/errors.py` 코드 → `error_rules.yaml` |
| 앱 입력 안내 | 3/3 | `sys_eq` 순서쌍 · `linear_ineq` 부등호 · `linear_fn` 없음 | 앱 상수 — 답 유형에 딸림 |
| 단원 이름 | 3/3 | 셋 다 | `tutor_glossary.yaml` `name_ko` |
| 성취기준 코드 | 3/3 | 셋 다 | 문항 `concept` 칸 |
| 문항 ID 접두 | 3/3 | 셋 다 | 문항 `id` |
| 문항의 식 칸 | 3/3 | `sys_eq` `equations` · `linear_ineq` `inequality` · `linear_fn` 없음 | 문항 칸 |
| 문항 `unit` 칸 | 2/3 | `linear_fn`만 없음 | 문항 칸 · 기본값 |
| 난이도·연계 오개념·후보 칸 | 2/3 | `linear_fn`만 없음 | 문항 칸 |
| 문항 출처 | 2/3 | `linear_fn`만 손·코퍼스 | 문항 `source` |
| 문항 스펙 파일 | 2/3 | `linear_fn`만 없음 | `golden/content/spec_*.yaml` |
| 주입기 `op_code` | 2/3 | `linear_fn`만 `OP_01`~`OP_08` | `sim/errors.py` |
| 개념 오개념 고르기 | 2/3 | `linear_fn`만 문항 종류로 | `sim/errors.py` `topic_misconception` |

**상수 후보(1/3)**

| 후보 | 세 단원의 값 | 주의 |
| --- | --- | --- |
| BKT 네 값(B6) | 0.2 · 0.3 · 0.2 · 0.1 | 연립·부등식은 제안값(측정 아님) — 보정하면 달라질 수 있다 |
| 숙련도 저장 키(B7) | (닉네임, 단원) | — |
| 혼합 세션 참여(B8) | 셋 다 `mixed` | 단원의 성질이 아니라 세션 표 |
| 되묻기 상한 | 3 | `tutor.py` 상수 한 곳(공유 계약 GP-4) |
| 학년 | 중2 | 범위 고정(공통 규칙 4) |

- **세기:** 필드 후보 16줄(3/3 10 · 2/3 6) · 상수 후보 5줄 — 위 1·2절 표의 21줄과 같다(1절 9 + 2절 12). 2/3 여섯 줄은 모두 일차함수가 혼자 다른 줄이라, 일차함수 데이터를 맞추는지에 따라 필드가 될 수도 상수가 될 수도 있다.
- **넘길 것(설계 아님 · S61이 볼 사실):** ①답 유형이 단원이 아니라 문항에 붙어 있다(일차함수 두 가지) ②규칙은 (단원, 오개념 ID)에 붙는다 ③BKT 1/3은 보정 전 값이다 ④2/3 여섯 줄은 만든 시기의 차이다 ⑤답 유형의 몫에는 비교기·입력 안내·유출 정규화 말고도 시뮬레이터 쪽 수/식 갈림 넷이 있다.

## S68 옛 분기 삭제 — 남은 단원 분기 grep (2026-12-07)

검사 명령(지시문 S68 1단계와 같다): `grep -rn "unit ==\|unit_id ==\|if unit" src/backend/golden/ --include=*.py`
기록: `golden/reports_phase3/S68/grep_before.txt`(25줄) → `grep_after.txt`(14줄). 지운 11줄은 `tutor.py`(용어 표 1) ·
`sim/errors.py`(단원별 주입 분기·주석 8) · `problems.py`(옛 경로 표 1) · `mastery/bkt.py`(단원별 BKT 1)다.
남은 14줄은 core에 같은 것이 없거나 단원 분기가 아니라서 남겼다 — 0줄이 아니므로 「grep 0」 기준으로는 **일부 완료**다.
grep을 피하려고 변수 이름을 바꾸지 않았다(S65가 `sim/run.py`에 둔 회피용 도우미 `_unit_spec`는 S68에서 지웠다).

| 줄 | 남긴 이유 |
| --- | --- |
| `rescue/ledger.py:146·148·170·176` (4) | `unit`이 단원이 아니라 **단위 테스트 실행 집합**이다(커버리지 장부의 섬/잔해 판정) — grep이 이름만 같아 잡은 것 |
| `content/generate.py:894·900` (2) | 콘텐츠 파이프라인 재생성 폴더 — 2단계 단원(연립)만 옛 경로 `REGEN_DIR`을 쓴다. core에 생성기가 없다 · `golden/LATER.md` S68 줄 |
| `sim/metrics.py:607·667·670` (3) | 지표 단원 혼동 — 단원별 용어 표(`golden/tutor_glossary.yaml`)에 단원이 있는지 · 문항 단원을 모름(None) · 단원별 칸 만들기. 단원마다 다른 동작이 아니라 표 조회다 · core로 옮기는 것은 지표 정의 변경 · LATER S68 줄 |
| `api.py:163` (1) | `GET /golden/units`가 `GOLDEN_UNITS`로 뺀 단원을 내지 않는 걸러내기(S69 결정 · `DECISIONS_AUTO.md`) — 단원별 동작 아님 |
| `eval/misconception.py:84·132` (2) | T2 매칭용 표 — 표에 그 단원이 있는지(옛 62줄과 같은 검사 · 표가 오개념 파일 칸을 잃어 이름만 `UNIT_ANSWER_FILES`로) · 문항 단원으로 표 고르기. core에 매칭용 표가 없다 · LATER S68 줄 |
| `store.py:251·411` (2) | SQL 조회 조건(숙련도 키 (닉네임, 단원)) — 분기가 아니라 데이터 키다 · LATER S68 줄 |

`core/` 코드(`*.py`·`*.yaml`)에는 `linear_fn`·`sys_eq`·`linear_ineq` 문자열이 없다(지시문 S68 4단계 · 0줄). 설계 기록
`core/DESIGN.md`에는 예시·이력 문장으로 6줄이 있다(S61~S64 작성 · S68 전부터 있었다 · 코드가 읽지 않는다) — 기록이라 고치지 않았다.

### S68R1 — 표 세 개를 단원 폴더·core로 옮긴 뒤 (2026-12-08)

같은 검사 명령 · 기록 `golden/reports_phase3/S68/grep_after_r1.txt`(**11줄** · 14 → 11). 특성화 테스트
`tests/golden/test_s68r1_characterization.py`(스냅숏 `tests/golden/characterization/*_legacy.json`)가 옮기기 전 출력을 동결한다.

| 줄 | S68R1 처리 |
| --- | --- |
| `content/generate.py:894·900` (2) | **지웠다** — 재생성 폴더·단원 문항 경로가 한 규칙이 됐다(`golden/content/<단원>/regen/r<N>` · `units/<단원>/problems.json`). 옛 `golden/content/regen/`은 `golden/content/sys_eq/regen/`으로 옮겼다 |
| `eval/misconception.py:84` (1) | **지웠다** — T2 매칭표는 `golden/data/misconception_answers_*.json` 대신 core `answer_rows(단원 명세, 단원 문항)`로 그때그때 만든다(`T2_MATCHER_VERSION` 그대로 · 표 내용 동일 = 특성화) |
| `eval/misconception.py:110` (옛 132) | 남김 — `unit` 인자가 없을 때만 문항 칸으로 단원을 정하는 기본값이다(단원마다 다른 동작이 아님 · `problems.unit_of`는 LATER S68 줄) |
| `sim/metrics.py:595·655·658` (옛 607·667·670) | 남김 — 표 조회 가드 · 단원 모름(None) 세기 · 칸 만들기. 표는 이제 단원 폴더 `glossary.md`(`core.tutor.terms`)에서 읽는다. `golden/tutor_glossary.yaml`은 지웠다 |
| `rescue/ledger.py` 4 · `api.py:163` 1 · `store.py` 2 | 손대지 않음(위 표의 이유 그대로) |

남은 11줄 중 단원마다 다른 동작을 고르는 분기는 없다 — 0줄이 아니므로 「grep 0」 기준으로는 여전히 **일부 완료**다. grep을 피하려고 이름·문법을 바꾸지 않았다.


### S68R2 — 완료 기준 ① 교체 뒤 (2026-12-08 · Kiki 결정)

옛 기준(위 grep 0줄)은 단원을 열쇠로 쓰는 줄과 단원 분기를 가리지 못해, Kiki 결정으로 기계 검사 3종으로 바꿨다(`golden/DECISIONS_AUTO.md` S68R2 줄).

| 검사 | 결과 |
| --- | --- |
| 단원 변수와 문자열 상수의 비교(AST · `tests/golden/test_unit_literal_guard.py`) | **0줄** |
| `core/` 단원 ID·이름(`tests/golden/test_core_no_unit_strings.py`) | **0줄** |
| `units/` 밖 단원 ID 문자열 = 허용 목록(`golden/unit_literal_allowlist.json`) | **16 = 16** · 그중 임시 2개(`content/review.py` 단원 표 · S70 완료 시 만료) |

위 grep(11줄)은 기록으로 남긴다 — 이제 판정에 쓰지 않는다.
