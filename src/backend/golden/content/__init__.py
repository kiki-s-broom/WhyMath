"""2단계 문항 파이프라인(S37~S39·S48 · 인용 F-Q2).

- `spec`     : 스펙 yaml 로더(`golden/content/spec_sys_eq.yaml`) · 스펙 해시 · 난이도 배분
- `generate` : 생성기 — 모델 좌석 하나가 후보 N개를 낸다(`candidates.jsonl`에 한 줄씩 즉시 기록)

문항은 이 파이프라인으로만 만든다(손으로 쓰지 않는다 · 지시문 공통 규칙 6).
"""
