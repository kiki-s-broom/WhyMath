# 전환 절차 — Kiki PC 로컬 → 클라우드 VM (S78)

> 학생 데이터가 없는 지금(2026-12) 파일럿 DB는 **빈 상태에서 시작한다**. prod DB(`whymath-pg`)는 옮기지 않는다.
> 아래 1~2절은 나중에 데이터가 있는 상태에서 서버를 옮겨야 할 때(VM 교체·제공사 변경)의 절차다.

## 0. 첫 개통(지금)

1. VM 준비 · 도메인 A 레코드 → VM 공인 IP(런북 A)
2. 클론 · `.env` · `docker compose up -d --build`(런북 B~D) — 빈 DB에 앱이 `golden` 스키마를 스스로 만든다(`store.ensure_schema`)
3. `/golden/health` 200을 LTE에서 확인(런북 E)
4. 03:00 백업 cron · 복원 리허설(런북 F·G) · 외부 체크(런북 H)
5. 앱 빌드의 `API_URL`을 `https://<도메인>`으로 바꾼 빌드는 S81이 만든다

## 1. 서버 옮기기(데이터가 있을 때)

| 시점 | 할 일 | 확인 |
| --- | --- | --- |
| 하루 전 | 새 VM에 0절 1~2를 하고, 옛 VM의 최신 `.dump.age`로 `restore.sh`(리허설 모드)를 돌린다 | `RESTORE_OK whymath_rehearsal` · 표별 행 수가 옛 DB와 같은 자릿수 |
| 하루 전 | 새 VM의 health를 IP로 확인(`curl --resolve <도메인>:443:<새 IP> https://<도메인>/golden/health`) | 200 |
| 당일 | 옛 VM `PILOT_MAINTENANCE=1`(RUNBOOK 4절) → 옛 VM에서 `backup.sh` 1회 | `BACKUP_OK` |
| 당일 | 그 파일로 새 VM에 `restore.sh --into whymath --i-know` | `RESTORE_OK whymath` |
| 당일 | DNS A 레코드를 새 IP로(TTL을 하루 전 300초로 낮춰 둔다) → 새 VM health | LTE에서 200 · 외부 체크 초록 |
| 당일 | 옛 VM 정지(삭제는 1주 뒤) | — |

## 2. 앱 `API_URL`

앱은 빌드 때 `--dart-define=API_URL=https://<도메인>`을 받는다. 도메인이 같으면 서버를 옮겨도 앱을 다시 빌드할 필요가 없다 — 그래서 IP가 아니라 도메인을 쓴다. 첫 전환(로컬 → VM) 때만 S81이 새 빌드를 낸다.
