#!/usr/bin/env bash
# S84 리허설 도우미 — VM에서 Kiki가 부른다(golden/reports_phase4/S84/런북.md).
#
#   mail            메일 설정을 앱에 연결한다. 07:00 리포트가 쓰는 메일 설정 파일(report.env)의 값을
#                   compose .env로 옮기고 앱 컨테이너만 다시 만든다. 비밀번호를 다시 묻지 않는다.
#   invite [1|2]    코호트 rehearsal로 동의 메일을 보낸다. 번호가 없으면 테스트 주소 2개 모두.
#   status          학생별 진행 표(개인정보 없음)와 REHEARSAL_DONE=n/2 · REHEARSAL_PASS
#   weekly          주간 리포트를 지금 보낸다(금 18:00 대신). 두 학생이 준비됐을 때만.
#   finish          나머지를 혼자 끝낸다(창을 닫아도 돈다): 두 학생이 준비될 때까지 기다림 → weekly →
#                   REHEARSAL_PASS 판정 → 금 18:00 예약 → 결과를 07:00 리포트를 받는 주소로 메일.
#                   이미 된 단계는 건너뛴다. 다시 부르면 이어서 하고, 돌고 있으면 하나 더 띄우지 않는다.
#
# 쓰는 명령(mail·invite·weekly)은 조건이 안 맞으면 `…_REFUSED=True — 이유`를 내고 exit 1.
# 이메일 주소·비밀번호·토큰·참여 코드는 화면에 내지 않는다(참여 코드는 메일로만 간다).
# 설정(테스트용 덮어쓰기): PILOT_ROOT · REPORT_ENV_FILE · DOCKER_BIN · CURL_BIN · HEALTH_TRIES ·
#   CRONTAB_BIN · FINISH_DIR · FINISH_POLL_S · FINISH_MAX_S(기본 3일) · FINISH_MAIL_WAIT_S
set -uo pipefail

ROOT="${PILOT_ROOT:-/opt/whymath}"
DEPLOY="$ROOT/golden/pilot/deploy"
ENV_FILE="$DEPLOY/.env"
REPORT_ENV="${REPORT_ENV_FILE:-/etc/whymath-pilot/report.env}"
DOCKER="${DOCKER_BIN:-docker}"
CURL="${CURL_BIN:-curl}"
CRONTAB="${CRONTAB_BIN:-crontab}"
FINISH_DIR="${FINISH_DIR:-$HOME}"
FINISH_LOG="$FINISH_DIR/whymath-rehearsal-finish.log"
FINISH_LOCK="$FINISH_DIR/.whymath-rehearsal-finish.lock"
APP=whymath-pilot-app
DB=whymath-pilot-db

refuse() { echo "$1_REFUSED=True — $2"; exit 1; }
# KEY=VALUE 파일에서 값 하나(마지막 줄이 이긴다 · 값 안의 '='은 그대로)
value() { grep "^$2=" "$1" 2>/dev/null | tail -n 1 | cut -d= -f2-; }
# 진행 표를 탭 구분으로(머리글 없음). 비밀번호는 DB 컨테이너 자신의 것을 쓴다(backup.sh와 같다)
rows() {
  "$DOCKER" exec -i "$DB" sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -U whymath -d whymath -v ON_ERROR_STOP=1 -qAt -F "$(printf "\t")"' \
    < "$ROOT/golden/pilot/analysis/rehearsal.sql"
}
# 앱 컨테이너에 설정이 들어 있는지 이름만 본다(값은 내지 않는다)
app_has() { "$DOCKER" exec "$APP" sh -c 'for k; do eval "v=\${$k:-}"; [ -n "$v" ] || exit 1; done' sh "$@"; }

cmd_mail() {
  [[ -f "$ENV_FILE" ]] || refuse MAIL "환경 파일 없음: $ENV_FILE (여기가 VM이 맞는지 확인)"
  [[ -r "$REPORT_ENV" ]] || refuse MAIL "메일 설정 파일 없음: $REPORT_ENV (S82 런북 블록 D 먼저)"
  local url from second a1 a2 tmp key sent allow list
  url="$(value "$REPORT_ENV" PILOT_SMTP_URL)"; from="$(value "$REPORT_ENV" PILOT_MAIL_FROM)"
  [[ -n "$url" && "$from" == *@*.* ]] || refuse MAIL "$REPORT_ENV에 SMTP 주소나 보내는 주소가 비어 있다"
  for key in PILOT_ADMIN_TOKEN PILOT_BASE_URL PILOT_GUARDIAN_EMAIL_KEY; do
    [[ -n "$(value "$ENV_FILE" "$key")" ]] || refuse MAIL "$key가 비어 있다 (S81 런북 V1 먼저)"
  done
  sent="$(rows)" || refuse MAIL "진행 표를 읽지 못했다 (DB 컨테이너 확인)"
  allow="$(value "$ENV_FILE" PILOT_MAIL_ALLOWLIST)"
  IFS=, read -r -a list <<< "$allow"
  # 테스트 주소 1 = 보내는 주소의 + 별칭. 주소 2 = 입력한 Kiki 소유 주소, 비우면 역시 + 별칭
  a1="${from%@*}+s84-1@${from#*@}"
  if [[ -n "$sent" ]]; then
    # 초대가 나간 뒤 주소를 바꾸면 그 학생의 참여 코드 메일이 막힌다 — 처음 주소를 그대로 쓴다
    [[ "${#list[@]}" -eq 3 ]] || refuse MAIL "초대는 있는데 처음 주소 목록이 없다 (이 줄을 세션에)"
    a1="${list[1]}"; second="${list[2]}"
    echo "ADDRESSES_KEPT=True (이미 초대가 나가서 처음 주소를 그대로 쓴다)"
  else
    read -r -p "두 번째 테스트 메일 주소(본인 소유 · 없으면 그냥 Enter): " second || second=""
    second="$(printf '%s' "$second" | tr -d '\r ')"
  fi
  a2="${second:-${from%@*}+s84-2@${from#*@}}"
  [[ "$a2" =~ ^[^@,[:space:]]+@[^@,[:space:]]+\.[^@,[:space:]]+$ && "$a2" != "$a1" ]] \
    || refuse MAIL "두 번째 주소가 이메일 모양이 아니다 (바꾼 것 없음 · 이 블록 다시)"
  # 세 줄만 바꾼 새 파일을 만들고, 나머지 줄이 그대로인지 본 뒤에 바꿔 끼운다
  tmp="$(umask 077; mktemp "$DEPLOY/.env.s84.XXXXXX")" || refuse MAIL "임시 파일을 만들 수 없다"
  local names='^PILOT_\(SMTP_URL\|MAIL_FROM\|MAIL_ALLOWLIST\)='
  {
    grep -v "$names" "$ENV_FILE"
    printf 'PILOT_SMTP_URL=%s\nPILOT_MAIL_FROM=%s\nPILOT_MAIL_ALLOWLIST=%s\n' "$url" "$from" "$from,$a1,$a2"
  } > "$tmp"
  if ! cmp -s <(grep -v "$names" "$ENV_FILE") <(grep -v "$names" "$tmp"); then
    rm -f "$tmp"; refuse MAIL "다른 설정 줄이 달라져서 바꾸지 않았다"
  fi
  mv "$tmp" "$ENV_FILE" || refuse MAIL "환경 파일을 바꾸지 못했다"
  "$DOCKER" compose --env-file "$ENV_FILE" -f "$DEPLOY/docker-compose.vm.yml" up -d --no-build app \
    || { echo "MAIL_ENV_OK=False — 설정은 바꿨지만 앱을 다시 띄우지 못했다 (위 오류 마지막 10줄을 세션에)"; exit 1; }
  local domain code=000 i
  domain="$(value "$ENV_FILE" PILOT_DOMAIN)"
  for ((i = 0; i < ${HEALTH_TRIES:-30}; i++)); do
    code="$("$CURL" -s -o /dev/null -w '%{http_code}' --max-time 5 "https://$domain/golden/health")"
    [[ "$code" == 200 ]] && break
    sleep 3
  done
  echo "HEALTH_HTTP=$code"
  if [[ "$code" == 200 ]] && app_has PILOT_SMTP_URL PILOT_MAIL_FROM PILOT_MAIL_ALLOWLIST PILOT_ADMIN_TOKEN; then
    echo "MAIL_ENV_OK=True"
  else
    echo "MAIL_ENV_OK=False — 이 두 줄을 세션에"; exit 1
  fi
  # 튜터 키는 있어도 없어도 리허설이 된다(없으면 대체 문장) — 결과를 읽을 때 필요해서 적어 둔다
  if app_has WHYMATH_OPENROUTER_API_KEY; then echo "TUTOR_KEY_SET=True"; else echo "TUTOR_KEY_SET=False (튜터는 대체 문장)"; fi
}

cmd_invite() {
  local only="${1:-}" allow list sent
  [[ "$only" =~ ^[12]?$ ]] || refuse INVITE "번호는 1 또는 2"
  allow="$(value "$ENV_FILE" PILOT_MAIL_ALLOWLIST)"
  IFS=, read -r -a list <<< "$allow"
  [[ "${#list[@]}" -eq 3 ]] || refuse INVITE "테스트 주소 2개가 준비되지 않았다 (mail 먼저 · MAIL_ENV_OK=True)"
  sent="$(rows)" || refuse INVITE "진행 표를 읽지 못했다 (DB 컨테이너 확인)"
  if [[ -z "$only" && -n "$sent" ]]; then
    refuse INVITE "리허설 초대가 이미 $(grep -c . <<< "$sent")건 있다 (status로 확인 · 한 명만 다시면 invite 1 또는 invite 2)"
  fi
  local n bad=0
  for n in ${only:-1 2}; do
    # 관리 토큰은 컨테이너 환경에서 읽고, 참여 코드는 출력하지 않는다(메일로 받는 것까지가 리허설)
    REHEARSAL_TO="${list[$n]}" "$DOCKER" exec -i -e REHEARSAL_TO "$APP" python - "$n" <<'PY' || bad=1
import json, os, sys, urllib.error, urllib.request

n = sys.argv[1]
body = json.dumps({"guardian_email": os.environ["REHEARSAL_TO"], "cohort": "rehearsal"}).encode()
head = {"content-type": "application/json", "X-Pilot-Admin-Token": os.environ.get("PILOT_ADMIN_TOKEN", "")}
req = urllib.request.Request(os.environ.get("APP_URL", "http://127.0.0.1:8000") + "/pilot/invite", data=body, headers=head, method="POST")
try:
    sent = json.load(urllib.request.urlopen(req, timeout=60)).get("mail_sent")
    print(f"INVITE_{n}_OK={sent is True} mail_sent={sent}")
    sys.exit(0 if sent is True else 1)
except (urllib.error.URLError, OSError) as exc:
    # 응답 본문에는 주소가 섞일 수 있어 종류와 상태 코드만 낸다
    print(f"INVITE_{n}_OK=False {type(exc).__name__} {getattr(exc, 'code', '')}")
    sys.exit(1)
PY
  done
  if [[ "$bad" -eq 0 ]]; then echo "INVITE_OK=True"; else echo "INVITE_OK=False — status의 mail_errors를 세션에"; exit 1; fi
}

cmd_status() {
  local out
  out="$(rows)" || { echo "STATUS_OK=False — DB를 읽지 못했다"; exit 1; }
  # 표의 열 순서는 rehearsal.sql의 select 순서다
  awk -F'\t' '
    NF { n++; if ($9 == "t") { d++; if ($4 == "true") young++; if ($4 == "false") old++ }
      printf "학생 %s: 동의=%s 등록=%s 14세미만=%s 사전평가=%s 판정문항=%s 리포트=%s 끝=%s 메일오류=%s\n  세션=%s\n", $1,$2,$3,$4,$5,$6,$7,$9,$10,$11 }
    END { printf "REHEARSAL_INVITES=%d REHEARSAL_DONE=%d/2 끝난_14세미만=%d 끝난_14세이상=%d\n", n, d, young, old
      # 두 명이 끝났고 나이 갈래 둘을 모두 밟았을 때만 통과(한쪽 나이만이면 동의 필수 경로를 못 본 것)
      printf "REHEARSAL_PASS=%s\n", (d >= 2 && young >= 1 && old >= 1) ? "True" : "False" }' <<< "$out"
}

cmd_weekly() {
  local out ready done_n rc
  out="$(rows)" || refuse WEEKLY "진행 표를 읽지 못했다"
  ready="$(awk -F'\t' '$8 == "t" { r++ } END { print r + 0 }' <<< "$out")"
  [[ "$ready" -ge 2 ]] || refuse WEEKLY "준비된 학생 $ready/2 (동의·등록·사전 평가·판정 5문항까지 — status로 확인)"
  done_n="$(awk -F'\t' '$9 == "t" { r++ } END { print r + 0 }' <<< "$out")"
  [[ "$done_n" -lt 2 ]] || refuse WEEKLY "이미 $done_n명에게 보냈다 (다시 보내지 않는다 · status로 확인)"
  "$DOCKER" exec "$APP" python -m golden.pilot.weekly_report; rc=$?
  # targets에는 S81 시험 학생도 들어간다 — 리허설 판정은 아래 표로 한다
  echo "WEEKLY_EXIT=$rc"
  cmd_status
}

cmd_finish() {
  # 기다린 뒤에 막힐 조건은 지금 먼저 본다
  [[ "$(date +%z)" == "+0900" ]] || refuse FINISH "서버 시간대가 서울이 아니다($(date +%z)) — 금 18:00 예약을 걸 수 없다"
  [[ -n "$(value "$REPORT_ENV" PILOT_REPORT_MAIL_TO)" ]] || refuse FINISH "결과를 받을 주소가 $REPORT_ENV에 없다"
  "$CRONTAB" -l 2>/dev/null | grep -q daily_report.sh || refuse FINISH "07:00 리포트 예약이 안 보인다 (예약표를 읽지 못했을 수 있어 건드리지 않는다)"
  local out n
  out="$(rows)" || refuse FINISH "진행 표를 읽지 못했다 (DB 컨테이너 확인)"
  n="$(grep -c . <<< "$out")"
  [[ "$n" -ge 2 ]] || refuse FINISH "리허설 초대가 $n건뿐이다 (invite 먼저)"
  local rc=0
  flock -n "$FINISH_LOCK" true || rc=$?
  # 1 = 다른 쪽이 잡고 있음. 그 밖은 잠금 자체를 못 쓴 것이라 「돌고 있다」가 아니다
  if [[ "$rc" -eq 1 ]]; then echo "FINISH_STARTED=True (이미 돌고 있다 · 새로 띄우지 않았다)"; return; fi
  [[ "$rc" -eq 0 ]] || refuse FINISH "잠금 파일을 쓸 수 없다 (flock 종료 코드 $rc · $FINISH_LOCK)"
  setsid nohup bash "$0" finish-run >> "$FINISH_LOG" 2>&1 < /dev/null &
  local pid=$!
  sleep 2
  # 살아서 기다리는 중이거나, 그사이 끝까지 간 경우(exit 0)만 시작된 것으로 본다
  if kill -0 "$pid" 2>/dev/null || wait "$pid"; then
    echo "FINISH_STARTED=True (창을 닫아도 된다 · 기록 $FINISH_LOG)"
  else
    echo "FINISH_STARTED=False — 기록 마지막 줄: $(tail -n 1 "$FINISH_LOG")"; exit 1
  fi
}

# 준비된 학생 수와 그중 만 14세 미만·이상 수(빈칸 구분)
ready_counts() { awk -F'\t' '$8 == "t" { r++; if ($4 == "true") y++; if ($4 == "false") o++ } END { print r + 0, y + 0, o + 0 }' <<< "$1"; }

# 결과 메일 — 받는 주소와 SMTP 값은 report.env를 그 실행에만 넘긴다(daily_report.sh와 같다)
finish_mail() {
  local try
  for try in 1 2 3; do
    FINISH_BODY="$2" "$DOCKER" exec -i --env-file "$REPORT_ENV" -e FINISH_BODY "$APP" python - "$1" <<'PY' && return 0
import os, sys
from golden.pilot import mail

try:
    mail._send_blocking(os.environ["PILOT_REPORT_MAIL_TO"], mail.Rendered(sys.argv[1], os.environ["FINISH_BODY"]))
except Exception as exc:  # 오류 문장에는 주소가 섞일 수 있어 종류만 낸다
    print(f"FINISH_MAIL_ERROR={type(exc).__name__}")
    sys.exit(1)
PY
    [[ "$try" -lt 3 ]] && sleep "${FINISH_MAIL_WAIT_S:-60}"
  done
  return 1
}

# 리허설이 통과했을 때만 금 18:00 예약을 건다. 원래 있던 줄은 그대로 둔다
finish_cron() {
  local old line
  old="$("$CRONTAB" -l 2>/dev/null)"
  if ! grep -q daily_report.sh <<< "$old"; then
    echo "CRON_REFUSED=True — 07:00 리포트 예약이 안 보인다 (예약표를 건드리지 않았다)"; return 1
  fi
  if ! grep -q golden.pilot.weekly_report <<< "$old"; then
    line="0 18 * * 5 docker exec $APP python -m golden.pilot.weekly_report >> $HOME/whymath-pilot-weekly.log 2>&1"
    printf '%s\n%s\n' "$old" "$line" | "$CRONTAB" - || { echo "CRON_REFUSED=True — 예약을 저장하지 못했다"; return 1; }
  fi
  old="$("$CRONTAB" -l 2>/dev/null)"
  local w d
  w="$(grep -c golden.pilot.weekly_report <<< "$old")"; d="$(grep -c daily_report.sh <<< "$old")"
  echo "CRON_WEEKLY=$w CRON_DAILY=$d"
  [[ "$w" -eq 1 && "$d" -eq 1 ]]
}

cmd_finish_run() {
  exec 9> "$FINISH_LOCK" || { echo "FINISH_LOCK_OK=False"; exit 1; }
  flock -n 9 || { echo "FINISH_LOCK_OK=False (다른 쪽이 돌고 있거나 잠금 실패)"; exit 1; }
  local end=$((SECONDS + ${FINISH_MAX_S:-259200})) out="" ready=0 young=0 old=0 why="" table="" weekly="" cron="" goal=미달
  echo "$(date '+%F %T') FINISH_WAITING=True"
  while :; do
    # DB를 한 번 못 읽은 것은 다음 차례에 다시 본다(앱 재기동과 겹칠 수 있다)
    if out="$(rows)"; then why=""; read -r ready young old <<< "$(ready_counts "$out")"; else why="진행 표를 읽지 못했다"; ready=0; fi
    [[ "$ready" -ge 2 ]] && break
    if ((SECONDS >= end)); then why="${why:-기다리는 시간이 끝났다} · 준비된 학생 $ready/2"; break; fi
    sleep "${FINISH_POLL_S:-60}" 9>&-  # 잠금은 이 셸만 쥔다
  done
  if [[ -z "$why" && ( "$young" -lt 1 || "$old" -lt 1 ) ]]; then
    why="만 14세 미만과 이상이 한 명씩이 아니다 (생년월을 잘못 넣음) · 리포트를 보내지 않았다"
  fi
  local sent
  sent="$(awk -F'\t' '$9 == "t" { d++ } END { print d + 0 }' <<< "$out")"
  if [[ -z "$why" && "$sent" -eq 1 ]]; then
    # 발송은 활성 학생 전원에게 가므로 다시 부르면 이미 받은 사람이 한 통 더 받는다
    why="리포트가 한 명에게만 나가 있다 · 이미 받은 사람에게 또 보내지 않으려고 멈췄다 (메일오류 칸을 보고 정한다)"
  fi
  if [[ -z "$why" ]]; then
    # 이미 두 명에게 보냈으면 weekly가 스스로 거부한다 — 그때도 아래 표로 판정한다
    weekly="$(cmd_weekly | grep -E '^WEEKLY_(EXIT|REFUSED)=')"
  fi
  table="$(cmd_status)"
  if [[ -z "$why" ]] && grep -q '^REHEARSAL_PASS=True' <<< "$table"; then
    if cron="$(finish_cron)"; then goal=달성; else why="금 18:00 예약이 안 됐다"; fi
  elif ! grep -q '^REHEARSAL_PASS=' <<< "$table"; then
    why="${why:-발송 뒤 진행 표를 읽지 못해 판정하지 못했다 (발송됐을 수 있다)}"
  elif [[ -z "$why" ]]; then
    why="주간 리포트가 두 명 모두에게 나가지 않았다 (메일오류 칸)"
  fi
  local body tutor=TUTOR_KEY_SET=False
  app_has WHYMATH_OPENROUTER_API_KEY && tutor=TUTOR_KEY_SET=True
  body="$(printf '%s\n' "S84 리허설 서버 쪽 결과: $goal" "이유: ${why:-없음}" "$weekly" "$cron" "$tutor" "" "$table" "" \
    "주간 리포트 2통이 메일함에 실제로 왔는지는 이 메일과 따로 확인한다. 이 메일은 세션이 읽는다.")"
  echo "$(date '+%F %T') FINISH_RESULT=$goal"; echo "$body"
  if finish_mail "[WhyMath] S84 리허설 서버 결과 — $goal" "$body"; then echo "FINISH_MAIL_SENT=True"; else echo "FINISH_MAIL_SENT=False"; exit 1; fi
}

case "${1:-}" in
  mail) cmd_mail ;;
  invite) cmd_invite "${2:-}" ;;
  status) cmd_status ;;
  weekly) cmd_weekly ;;
  finish) cmd_finish ;;
  finish-run) cmd_finish_run ;;
  *) echo "쓰는 법: rehearsal.sh mail | invite [1|2] | status | weekly | finish" >&2; exit 2 ;;
esac
