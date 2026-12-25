#!/usr/bin/env bash
# S84 리허설 도우미 — VM에서 Kiki가 부른다(golden/reports_phase4/S84/런북.md).
#
#   mail            메일 설정을 앱에 연결한다. 07:00 리포트가 쓰는 메일 설정 파일(report.env)의 값을
#                   compose .env로 옮기고 앱 컨테이너만 다시 만든다. 비밀번호를 다시 묻지 않는다.
#   invite [1|2]    코호트 rehearsal로 동의 메일을 보낸다. 번호가 없으면 테스트 주소 2개 모두.
#   status          학생별 진행 표(개인정보 없음)와 REHEARSAL_DONE=n/2 · REHEARSAL_PASS
#   weekly          주간 리포트를 지금 보낸다(금 18:00 대신). 두 학생이 준비됐을 때만.
#
# 쓰는 명령(mail·invite·weekly)은 조건이 안 맞으면 `…_REFUSED=True — 이유`를 내고 exit 1.
# 이메일 주소·비밀번호·토큰·참여 코드는 화면에 내지 않는다(참여 코드는 메일로만 간다).
# 설정(테스트용 덮어쓰기): PILOT_ROOT · REPORT_ENV_FILE · DOCKER_BIN · CURL_BIN · HEALTH_TRIES
set -uo pipefail

ROOT="${PILOT_ROOT:-/opt/whymath}"
DEPLOY="$ROOT/golden/pilot/deploy"
ENV_FILE="$DEPLOY/.env"
REPORT_ENV="${REPORT_ENV_FILE:-/etc/whymath-pilot/report.env}"
DOCKER="${DOCKER_BIN:-docker}"
CURL="${CURL_BIN:-curl}"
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

case "${1:-}" in
  mail) cmd_mail ;;
  invite) cmd_invite "${2:-}" ;;
  status) cmd_status ;;
  weekly) cmd_weekly ;;
  *) echo "쓰는 법: rehearsal.sh mail | invite [1|2] | status | weekly" >&2; exit 2 ;;
esac
