#!/usr/bin/env bash
# S86 AI 코호트 건수 메일 — VM의 07:00 cron(daily_report.sh)이 화·목·토에 이어서 부른다. 새 예약은 없다.
#
#   cohort_mail.sh <날짜 YYYY-MM-DD>    그 날짜가 든 주의 `ai` 코호트 건수를 운영자 메일 1통으로 보낸다
#
# 싣는 것: 등록 깔때기(ai_cohort.sql) · 이번 주 활성·세션·완료율·단원별 정답률(ai_week.sql) · 리텐션(retention.sql).
# 다른 코호트(rehearsal · S81-test)는 세지 않는다. 닉네임·주소·참여 코드·학생 글은 없다.
# 등록한 AI 학생이 0명이면 보내지 않는다. 건수를 하나라도 못 읽으면 반쪽 메일을 보내지 않고 이유를 낸다.
# 받는 주소·메일 설정·틀은 07:00 리포트와 같고 제목만 「AI 코호트 건수」로 다르다. 앱 이미지를 다시 만들지 않는다.
# 종료 코드: 0 = 보냄 또는 등록 0명 · 1 = 실패(부르는 쪽 daily_report.sh는 이 코드를 쓰지 않는다)
# 설정(테스트용 덮어쓰기): PILOT_ROOT · REPORT_ENV_FILE · APP_CONTAINER · DOCKER_BIN
set -uo pipefail

ROOT="${PILOT_ROOT:-/opt/whymath}"
SQL_DIR="$ROOT/golden/pilot/analysis"
REPORT_ENV="${REPORT_ENV_FILE:-/etc/whymath-pilot/report.env}"
DOCKER="${DOCKER_BIN:-docker}"
APP="${APP_CONTAINER:-whymath-pilot-app}"
DB=whymath-pilot-db
DAY="${1:-}"

fail() { echo "COHORT_MAIL_OK=False — $1"; exit 1; }
# 표준 입력의 SQL을 DB 컨테이너에서 돌린다(비밀번호는 컨테이너 자신의 것 · 탭 구분 · 머리글 없음)
sql() {
  "$DOCKER" exec -i "$DB" sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -U whymath -d whymath -v ON_ERROR_STOP=1 -v "day=$1" -qAt -F "$(printf "\t")"' \
    sh "$DAY"
}
# 분자/분모 (백분율) — 분모가 0이면 지어내지 않는다
rate() {
  if [[ "$2" -eq 0 ]]; then echo "측정 안 됨(0건)"; else awk -v a="$1" -v b="$2" 'BEGIN { printf "%d/%d (%.1f%%)\n", a, b, 100 * a / b }'; fi
}

[[ "$DAY" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || fail "쓰는 법: cohort_mail.sh <날짜 YYYY-MM-DD>"
[[ -r "$REPORT_ENV" ]] || fail "메일 설정 파일 없음"

funnel="$(sql < "$SQL_DIR/ai_cohort.sql")" || fail "깔때기 건수를 읽지 못했다"
IFS=$'\t' read -r invited registered under14 leaked pre post failed <<< "$funnel"
[[ "$registered" =~ ^[0-9]+$ && "$failed" =~ ^[0-9]+$ ]] || fail "깔때기 건수의 모양이 다르다"
if [[ "$registered" -eq 0 ]]; then echo "COHORT_MAIL_SKIPPED=True — 등록한 AI 학생이 0명이다"; exit 0; fi
week="$(sql < "$SQL_DIR/ai_week.sql")" || fail "이번 주 건수를 읽지 못했다"
[[ "$week" == 전체$'\t'* ]] || fail "이번 주 건수의 모양이 다르다"
retention="$(sql < "$SQL_DIR/retention.sql")" || fail "리텐션 건수를 읽지 못했다"

# 그 주의 월요일(요일 1~7)
monday="$(date -d "$DAY -$(( $(date -d "$DAY" +%u) - 1 )) days" +%F)" || fail "날짜를 읽지 못했다"

body="$(
  echo "AI 코호트 건수(가상 학생 · 실제 학생 아님 · 설계값) — $DAY 다음 날 아침 기준"
  echo
  echo "[등록 깔때기 · 누적]"
  echo "초대: $invited"
  echo "보호자 동의를 받고 등록한 만 14세 미만: $((under14 - leaked)) (동의 없이 등록: $leaked · 0이어야 한다)"
  echo "등록: $registered"
  echo "시작 평가를 마침: $pre"
  echo "마지막 평가를 마침: $post"
  echo "메일 실패: $failed"
  echo
  echo "[이번 주 · $monday(월)부터]"
  while IFS=$'\t' read -r unit active sessions attempted graded correct; do
    if [[ "$unit" == 전체 ]]; then
      echo "활성 AI 학생: $active"
      echo "세션 수: $sessions"
      echo "완료율(판정까지 간 문항 ÷ 답을 낸 문항): $(rate "$graded" "$attempted")"
      echo "정답률 전체: $(rate "$correct" "$graded")"
    else
      echo "정답률 $unit: $(rate "$correct" "$graded")"
    fi
  done <<< "$week"
  echo
  echo "[리텐션 · 1주차 = 등록한 주 · 게이트에 쓰지 않음]"
  rows=0
  while IFS=$'\t' read -r start cohort n total kept _; do
    [[ "$cohort" == ai ]] || continue
    rows=$((rows + 1))
    from="$(date -d "$start +$(( (n - 1) * 7 )) days" +%F)"
    friday="$(date -d "$from +4 days" +%F)"
    # 쿼리는 오지 않은 주도 0으로 낸다 — 0%로 읽히지 않게 가른다
    if [[ "$DAY" < "$from" ]]; then value="아직 아님"
    elif [[ "$DAY" < "$friday" ]]; then value="$(rate "$kept" "$total") · 진행 중"
    else value="$(rate "$kept" "$total")"; fi
    echo "등록한 주 $start · ${n}주차($from~$friday): $value"
  done <<< "$retention"
  if [[ "$rows" -eq 0 ]]; then echo "측정 안 됨(시작 평가를 마친 AI 학생 0명)"; fi
)" || fail "본문을 만들지 못했다"

COHORT_BODY="$body" COHORT_DAY="$DAY" \
  "$DOCKER" exec -i --env-file "$REPORT_ENV" -e COHORT_BODY -e COHORT_DAY "$APP" python - <<'PY' || fail "메일을 보내지 못했다"
import asyncio, os, sys

from golden.pilot import mail

# 건수뿐이다. 07:00 리포트와 같은 틀·같은 받는 주소를 쓴다
to = os.environ.get("PILOT_REPORT_MAIL_TO", "").strip()
values = {"day": "AI 코호트 건수 " + os.environ["COHORT_DAY"], "body": os.environ["COHORT_BODY"] + "\n"}
sent = bool(to) and asyncio.run(mail.send(to, "daily_report", values, kind="cohort"))
sys.exit(0 if sent else 1)
PY
echo "COHORT_MAIL_OK=True day=$DAY"
