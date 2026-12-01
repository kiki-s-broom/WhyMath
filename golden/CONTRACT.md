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
| B2 | GP-5 `grade.py` | 답 비교: 수 하나 vs 순서쌍 — `is_correct`가 `answer_kind == "pair"`면 `_parse_pair`(괄호·쉼표·`x=…, y=…`·`x=… y=…`·전각 쉼표·`−` · 접두·꼬리는 일차함수와 같은 규칙)와 `_same_pair`(성분마다 `_same_number` · 순서 고정)로 판정한다. 일차함수 경로는 그대로(특성화 32개 + 꼬리 보조 불변) | 코드 | `answer_type ∈ {number, expression, pair}`와 각 비교기 | S42 | (이 줄과 같은 커밋 — `S42: 판정 pair B2`) |
| B2 | GP-5 `grade.py` | 답 비교: 수 하나 vs 순서쌍 | 예상 · **코드** | `answer_type ∈ {number, expression, pair}`와 각 비교기 |
| B3 | GP-4 튜터 프롬프트 | 단원 용어 블록(기울기·절편 vs 가감법·대입법) | 예상 · 설정 | `unit_glossary` 문자열 |
| B4 | GP-5 오개념 매칭 | `misconceptions_lf.json` vs `misconceptions_sys_eq.json` | 예상 · 데이터 | `misconceptions_path(unit)` |
| B5 | `sim/errors.py` 주입기 | 오개념별 틀린 답 규칙 | 예상 · **코드** | `inject(problem, misconception)`이 단원별 규칙 테이블을 읽는 구조 |
| B1 | GP-2 문항 로더(`problems.py`) | 단원 → 문항 파일: `problems_linear_fn.json` vs `problems_sys_eq.json`. 표 `UNIT_PROBLEM_FILES`(딕셔너리)와 서버가 받는 단원 목록 `GOLDEN_UNITS`(환경변수)로 정한다. 세션 표 `golden.sessions.unit` 열에 단원을 두고 `next`·`answer`·`_graded`가 `load_problems(row.unit)`로 그 단원의 문항을 읽는다 — `if unit == …` 분기 없이 값만 넘긴다. 러너는 `--unit`으로 세션을 연다(단원이 기본값이 아니면 실행 메모에 `unit=…` 한 줄) | 설정 | `problems_path(unit)` · `GOLDEN_UNITS` | S41 | 커밋 111f7c0e |
| B6 | GP-6 BKT 파라미터 | 초기 숙련도·학습률·추측률·실수율 | 예상 · 설정 | `bkt_params(unit)` |
| B7 | `golden.students`/`mastery_shadow` | 숙련도를 단원별로 따로 쌓음 | 예상 · 스키마(데이터) | `(student, unit)` 복합 키 |

- 코드 분기 예상은 B2·B5 둘뿐이다. 나머지는 데이터·설정이어야 정상이다.

## 본문 (실제 분기)

| ID | 위치 | 무엇이 갈라지나 | 종류 | Subject Contract 후보 줄 | 발견 세션 | 커밋 |
| --- | --- | --- | --- | --- | --- | --- |
| B5 | `sim/errors.py` 주입기 | 오개념별 틀린 답 규칙 — 연립 문항은 연립 표(오개념 ID → 순서쌍 규칙 6종 + 적용 대상 아님 3종)를 읽고, 일차함수 문항은 1단계 OP 코드 표를 읽는다(`inject`·`topic_misconception`·`inputs_for`가 `unit_of(problem)`로 갈림 · 러너 `pick_injection`은 `inputs_for`만 부른다 · 실제 분기는 이 세 함수의 `if unit_of(...)`다) | 코드 | `inject(problem, misconception)`이 단원별 규칙 테이블을 읽는 구조(지금은 세 함수의 if — 표 주도로 내리는 것은 3단계) | S40 | 커밋 015e9bf2 |

- 분기 3개(B5 · 코드 · B1 · 설정 · B2 · 코드). 코드 분기 수 2.
- **B1(데이터)의 첫 흔적(정식 줄은 S41):** S40이 `problems.py`의 `load_problems`에 환경변수 `GOLDEN_PROBLEMS_PATH` 덮어쓰기 한 줄을 넣었다(단원 스위치 전에 연립 720세션을 돌리려는 임시 장치 · 단원 값으로 갈라지지 않고 경로만 바꾼다). S41이 `unit`으로 대체하며 지운다 — 그때 B1 줄을 적는다. **(S41: 지웠고 위 B1 줄을 적었다.)**

## 세션별 변경 줄 수 (골든 코드만 · `.py`·`.dart` · 데이터·설정 파일 제외)

| 세션 | 명령 | 더한 줄 | 뺀 줄 | 파일 |
| --- | --- | --- | --- | --- |
| S41 | `git diff --numstat origin/main -- src/backend/golden src/mobile/lib/golden`(`.py`·`.dart`만 · 기준 main `a0477512`) | 99 | 26 | `api.py` +19/−6 · `problems.py` +36/−7 · `sim/run.py` +20/−6 · `store.py` +24/−7 |
| S42 | `git diff --numstat <S41 커밋 4d7d0026> -- src/backend/golden src/mobile/lib/golden`(`.py`·`.dart`만) | 41 | 0 | `grade.py` +41/−0 |
