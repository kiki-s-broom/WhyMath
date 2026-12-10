# 3단계 초안 — 세 번째 단원 · Subject Contract (S55 · 2026-12-03 · 기준 main `dec4e759`)

> 2단계 최종 판정(`golden/VALIDATION_FINAL.md` · S54)에서 나온 초안이다. 3단계 지시서 원본은 이미 `golden/prompts_src/spec_phase3.md`(S56~S75)·`golden/prompts_phase3/`에 있다 — 이 문서는 그 지시서와 2단계 숫자를 잇는 입구다. 세 번째 단원을 이 세션에서 시작하지 않는다.

## 1. 3단계로 가는 근거 (§7 판정)

- 질문 1(`F-Q1`) **예** — 코드 분기 3(B2·B5·B9) → 3단계 진행. S41~S43 재설계 불필요.
- 질문 2(`F-Q2`) **아니오(AI 대체 기준)** — 수율 31.9% · 검토 33분 밖 → 문항 파이프라인 **부분 재설계**(검토기 조합 · 불일치율 79.4%). 손으로 문항을 쓰지 않는다.
- 진실 트랙 **미실시(Kiki 결정 2026-11-17 · AI 대체)** — 판정에 쓰지 않는다. 3단계를 막지 않는다.

## 2. 세 번째 단원 후보

| 순위 | 후보 | 근거(CONTRACT.md 「최종」 3절) |
| --- | --- | --- |
| 1 | **중2 일차부등식**(`linear_ineq` · 답 `range`) — 3단계 지시서가 이미 고른 단원 | 새 답 유형이라 추정 **62줄**(B2 40 · B9 11 · B5 8 · B4 2 · B1 1) — 50줄 기준을 넘는다. 그래서 Subject Contract(답 유형 등록표)를 **먼저** 만들고 단원을 얹으면 그 효과를 숫자로 잴 수 있다 |
| 2 | 같은 답 유형(수·식·순서쌍)을 쓰는 중2 단원(예: 일차함수와 일차방정식의 관계) | 추정 **11줄**(B1 1 · B4 2 · B5 8) — 분기 0개라는 가짜 신호 위험이 있어 1순위의 대조군으로만 쓴다 |

## 3. Subject Contract로 뽑을 줄 (CONTRACT.md 본문 「Subject Contract 후보 줄」 열)

| 분기 | 종류 | 후보 줄 |
| --- | --- | --- |
| B2 | 코드 | `answer_type ∈ {number, expression, pair}`와 각 비교기 → 등록표 |
| B9 | 코드 | `answer_type`별 입력 안내 문구 → 서버가 내려줌 |
| B5 | 코드 | `inject(problem, misconception)`이 단원별 규칙 테이블을 읽는 구조 |
| B1 | 데이터 | `problems_path(unit)` · `GOLDEN_UNITS` |
| B3 | 설정 | `unit_glossary(unit)` |
| B4 | 데이터 | `misconceptions_path(unit)` · `answers_path(unit)` |
| B6 | 설정 | `bkt_params(unit)` |
| B7 | 데이터 | `(student, unit)` 복합 키 · `mastery(student, unit)` |
| B8 | 설정 | `session_units(unit)` · 혼합 표 |

- 추상화 범위: 코드 분기 셋(B2·B9·B5)을 표 조회로 내리는 것까지. 문항 파이프라인 `golden/content/`의 연립 고정 풀기(LATER S53)는 세 번째 단원 스펙 전 선행 조건.

## 4. 첫 세션

- 세션 번호는 **S56부터**다(S56~S75 · 3단계 지시서).
- 첫 세션 S56(사전 등록·조사 — 코드 없음)이 인용할 F 번호: **`F-Q1`**(분기 수 — 세 번째 단원이 같은 코드로 도는가의 연장) · `F-Q2`(파이프라인 재설계) — S56이 `F-Q3`(네 번째 단원 추가가 0줄인가)를 새로 등재한다.
