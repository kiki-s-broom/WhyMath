"""2단계 문항 파이프라인(S37~S39·S48 · 인용 F-Q2).

- `spec`     : 스펙 yaml 로더(`golden/content/spec_sys_eq.yaml`) · 스펙 해시 · 난이도 배분
- `generate` : 생성기 — 모델 좌석 하나가 후보 N개를 낸다(`candidates.jsonl`에 한 줄씩 즉시 기록)
- `verify`   : 검증 V1~V4 — 합의 통과·불일치·탈락(S38)
- `review`   : Kiki 판정 반영·30개 확정(S39) · `--regenerate`로 결함 자리 교체(S48)
- `pipeline` : 한 명령 진입점 — 생성 A·B → 검증을 순서대로(S57 · 산출물은 단원 폴더)
- `range_answer` : 범위 답(`answer_type: range` · 일차부등식) V2 수학 검사(S57)
- `expression_answer` : 식 답(`answer_type: expression`) V2 수학 검사 — 동치·정리된 형태(S72)

답 유형(`pair`·`range`·`expression`)은 스펙의 `answer_type`으로 가른다
— 단원 이름으로 가르지 않는다.

결함 문항은 `generate --regenerate SE-xx`(스펙 부분집합) → `verify` → `review --regenerate SE-xx`로
같은 파이프라인을 다시 탄다(S48 · 회차 폴더 `golden/content/<단원>/regen/r<회차>/` · S68R1).

문항은 이 파이프라인으로만 만든다(손으로 쓰지 않는다 · 지시문 공통 규칙 6).
"""
