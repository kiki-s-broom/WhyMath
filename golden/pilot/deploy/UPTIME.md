# 외부 가용성 체크 설정 기록 (S78)

> VM이 자기 자신을 감시하면 VM이 죽을 때 같이 죽는다 — 체크는 **VM 밖** 무료 서비스 하나가 한다.
> 기존 `whymath_backend/ops/uptime_probe.py`(Kiki PC 작업 스케줄러)는 보조로 둔다(Kiki PC가 꺼지면 같이 꺼진다).

| 칸 | 값 |
| --- | --- |
| 서비스 | UptimeRobot 무료 플랜(추천안 · `golden/DECISIONS_AUTO.md` S78 줄) — 대안 healthchecks.io는 "서버가 핑을 보내는" 방식이라 VM이 죽었을 때 알리긴 하지만 HTTPS·DB 상태를 밖에서 보지 못한다 |
| 모니터 종류 | HTTP(s) |
| 대상 URL | `https://<도메인>/golden/health` (DB가 죽으면 503 · 서버가 죽으면 연결 실패 — 둘 다 다운) |
| 간격 | 5분 |
| 알림 조건 | 연속 실패 2회(= 10분) 뒤 알림 |
| 알림 채널 | UptimeRobot 휴대폰 앱 푸시(Kiki 휴대폰) |
| 설정한 날 | 2026-12-18 (Kiki · Google 계정으로 가입 · 모니터 이름·간격은 기본값 — 간격 5분 · 연속 실패 횟수 칸은 무료 화면에 없어 기본값) |
| 다운 주입 확인 | 2026-12-18 KST — `docker stop whymath-pilot-app` 23:03 → 휴대폰 Down 알림 23:10경 → `docker start` 23:12 · `HEALTH_HTTP=200` → Up 알림 23:15. 감지 약 7분 · 복구 감지 약 3분(Kiki 기록) |
