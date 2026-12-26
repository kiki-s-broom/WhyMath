#!/usr/bin/env bash
# S85 AI 코호트 도우미 — VM에서 돈다. 보통은 Kiki PC의 kiki_ai_cohort.ps1이 ssh로 부른다.
#
#   invite                 S84 판정이 go이고 리허설이 통과했을 때만, 테스트 보호자 주소 20개
#                          (메일 보내는 주소의 +s85-01 ~ +s85-20 별칭)로 코호트 `ai` 초대를 보낸다.
#                          다시 돌리면 모자란 번호부터 이어서 보낸다(20건이면 아무것도 안 보낸다).
#   codes                  등록 드라이버가 읽을 참여 코드 JSON. 터미널에는 내지 않는다(파일로만).
#   status                 건수 한 줄(개인정보 없음).
#   report <차단 수> <드라이버 종료 코드>   건수를 운영자 메일 1통으로 보낸다(세션이 메일함에서 읽는다).
#
# 조건이 안 맞으면 `…_REFUSED=True — 이유`를 내고 exit 1. 주소·코드·비밀번호·토큰은 화면에 내지 않는다.
# 초대 순서(만든 시각) n번째 = golden/pilot/recruitment/ai_cohort.json의 no n.
# 설정(테스트용 덮어쓰기): PILOT_ROOT · REPORT_ENV_FILE · DOCKER_BIN · CURL_BIN · HEALTH_TRIES
set -uo pipefail

ROOT="${PILOT_ROOT:-/opt/whymath}"
DEPLOY="$ROOT/golden/pilot/deploy"
ENV_FILE="$DEPLOY/.env"
REPORT_ENV="${REPORT_ENV_FILE:-/etc/whymath-pilot/report.env}"
S84_REPORT="$ROOT/golden/reports_phase4/S84/보고.md"
DOCKER="${DOCKER_BIN:-docker}"
CURL="${CURL_BIN:-curl}"
APP=whymath-pilot-app
DB=whymath-pilot-db
SIZE=20

# 이유는 표준 오류로 낸다 — codes의 표준 출력은 파일로 가서 곧 지워지기 때문
refuse() { echo "$1_REFUSED=True — $2" >&2; exit 1; }
# KEY=VALUE 파일에서 값 하나(마지막 줄이 이긴다 · 값 안의 '='은 그대로)
value() { grep "^$2=" "$1" 2>/dev/null | tail -n 1 | cut -d= -f2-; }
# 표준 입력의 SQL을 DB 컨테이너에서 돌린다(비밀번호는 컨테이너 자신의 것 · 탭 구분 · 머리글 없음)
sql() {
  "$DOCKER" exec -i "$DB" sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -U whymath -d whymath -v ON_ERROR_STOP=1 -v "base=$1" -qAt -F "$(printf "\t")"' \
    sh "${1:-}"
}
counts() { sql < "$ROOT/golden/pilot/analysis/ai_cohort.sql"; }
# n번째 보호자 주소 — 메일을 보내는 주소의 + 별칭(한 수신함으로 모인다)
alias_of() { printf '%s+s85-%02d@%s' "${FROM%@*}" "$1" "${FROM#*@}"; }

line() {
  local invited registered under14 leaked pre post failed
  IFS=$'\t' read -r invited registered under14 leaked pre post failed
  echo "COHORT_INVITED=$invited/$SIZE REGISTERED=$registered/$SIZE PRE_DONE=$pre/$SIZE UNDER14_REGISTERED=$under14 UNDER14_NO_CONSENT=$leaked POST_DONE=$post/$SIZE MAIL_FAILED=$failed"
}

cmd_status() {
  local out
  out="$(counts)" || refuse STATUS "DB를 읽지 못했다 (DB 컨테이너 확인)"
  line <<< "$out"
}

# 한 줄만 바꾼 새 파일을 만들고, 나머지 줄이 그대로인지 본 뒤에 바꿔 끼운다
write_allow() {
  local tmp
  tmp="$(umask 077; mktemp "$DEPLOY/.env.s85.XXXXXX")" || refuse INVITE "임시 파일을 만들 수 없다"
  { grep -v '^PILOT_MAIL_ALLOWLIST=' "$ENV_FILE"; printf 'PILOT_MAIL_ALLOWLIST=%s\n' "$1"; } > "$tmp"
  if ! cmp -s <(grep -v '^PILOT_MAIL_ALLOWLIST=' "$ENV_FILE") <(grep -v '^PILOT_MAIL_ALLOWLIST=' "$tmp"); then
    rm -f "$tmp"; refuse INVITE "다른 설정 줄이 달라져서 바꾸지 않았다"
  fi
  mv "$tmp" "$ENV_FILE" || refuse INVITE "환경 파일을 바꾸지 못했다"
}

# 허용 목록에 별칭 20개를 더한다(있던 주소는 그대로). 앱 띄우기는 늘 부른다 — 앞 실행이 파일만 바꾸고
# 끊겼으면 앱은 아직 옛 목록이다(그대로 초대하면 메일 없이 번호만 쓴다). 바뀐 것이 없으면 compose가 그냥 둔다
allow_aliases() {
  local allow new n addr domain code=000 i
  allow="$(value "$ENV_FILE" PILOT_MAIL_ALLOWLIST)"
  [[ -n "$allow" ]] || refuse INVITE "메일 허용 목록이 비어 있다 (S84 런북 1단계 먼저)"
  new="$allow"
  for ((n = 1; n <= SIZE; n++)); do
    addr="$(alias_of "$n")"
    [[ ",$new," == *",$addr,"* ]] || new="$new,$addr"
  done
  if [[ "$new" != "$allow" ]]; then write_allow "$new"; fi
  "$DOCKER" compose --env-file "$ENV_FILE" -f "$DEPLOY/docker-compose.vm.yml" up -d --no-build app >&2 \
    || refuse INVITE "앱을 다시 띄우지 못했다 (초대는 보내지 않았다 · 다시 돌리면 여기부터)"
  domain="$(value "$ENV_FILE" PILOT_DOMAIN)"
  for ((i = 0; i < ${HEALTH_TRIES:-30}; i++)); do
    code="$("$CURL" -s -o /dev/null -w '%{http_code}' --max-time 5 "https://$domain/golden/health")"
    [[ "$code" == 200 ]] && return 0
    sleep 3
  done
  refuse INVITE "앱이 다시 뜨지 않았다 (HEALTH_HTTP=$code)"
}

cmd_invite() {
  local have allow n
  # 관문: 보고의 판정 줄(줄 머리)과 DB의 리허설 표를 둘 다 본다 — 본문 속 글자는 세지 않는다
  # 아직 고르지 않은 「판정: go / no-go」 줄은 go가 아니다
  grep -E '^(> *)?(\*\*)?판정: *go([^-[:alnum:]]|$)' "$S84_REPORT" 2>/dev/null | grep -vEq 'go */ *no-go' \
    || refuse INVITE "S84 보고에 「판정: go」 줄이 없다 (S84가 끝난 뒤에)"
  bash "$DEPLOY/rehearsal.sh" status | grep -q '^REHEARSAL_PASS=True$' \
    || refuse INVITE "리허설 표가 통과가 아니다 (REHEARSAL_PASS=True 필요)"
  FROM="$(value "$ENV_FILE" PILOT_MAIL_FROM)"
  [[ "$FROM" == *@*.* ]] || refuse INVITE "메일 보내는 주소가 비어 있다 (S84 런북 1단계 먼저)"
  have="$(counts | cut -f1)"
  [[ "$have" =~ ^[0-9]+$ ]] || refuse INVITE "진행 건수를 읽지 못했다 (DB 컨테이너 확인)"
  [[ "$have" -le "$SIZE" ]] || refuse INVITE "코호트 ai의 초대가 $have건이다 ($SIZE건보다 많다 · 세션에)"
  allow="$(value "$ENV_FILE" PILOT_MAIL_ALLOWLIST)"
  if [[ "$have" -gt 0 && ",$allow," != *",$(alias_of 1),"* ]]; then
    refuse INVITE "이 스크립트가 보내지 않은 ai 초대가 $have건 있다 (번호가 어긋난다 · 세션에)"
  fi
  if [[ "$have" -lt "$SIZE" ]]; then allow_aliases; fi
  for ((n = have + 1; n <= SIZE; n++)); do
    # 관리 토큰은 컨테이너 환경에서 읽는다. 하나라도 실패하면 멈춘다(다시 돌리면 이어서)
    COHORT_TO="$(alias_of "$n")" "$DOCKER" exec -i -e COHORT_TO "$APP" python - "$n" <<'PY' || refuse INVITE "$n번에서 멈췄다 (다시 돌리면 이어서 한다)"
import json, os, sys, urllib.error, urllib.request

body = json.dumps({"guardian_email": os.environ["COHORT_TO"], "cohort": "ai"}).encode()
head = {"content-type": "application/json", "X-Pilot-Admin-Token": os.environ.get("PILOT_ADMIN_TOKEN", "")}
req = urllib.request.Request(os.environ.get("APP_URL", "http://127.0.0.1:8000") + "/pilot/invite", data=body, headers=head, method="POST")
try:
    sent = json.load(urllib.request.urlopen(req, timeout=60)).get("mail_sent")
except (urllib.error.URLError, OSError, ValueError) as exc:
    # 응답 본문에는 주소가 섞일 수 있어 종류와 상태 코드만 낸다
    sys.exit(f"INVITE_{sys.argv[1]}_OK=False {type(exc).__name__} {getattr(exc, 'code', '')}")
if sent is not True:
    sys.exit(f"INVITE_{sys.argv[1]}_OK=False 메일이 나가지 않았다")
PY
  done
  have="$(counts | cut -f1)"
  [[ "$have" == "$SIZE" ]] || refuse INVITE "초대가 $SIZE건이 아니다 ($have건)"
  echo "INVITE_OK=True invited=$have/$SIZE"
}

cmd_codes() {
  local base out
  # 참여 코드는 화면에 남기지 않는다 — 파일이나 파이프로 받을 때만 낸다
  if [[ -t 1 ]]; then refuse CODES "참여 코드는 화면에 내지 않는다 (파일로 받는다)"; fi
  base="$(value "$ENV_FILE" PILOT_BASE_URL)"
  [[ "$base" == https://* ]] || refuse CODES "PILOT_BASE_URL이 https 주소가 아니다"
  out="$(sql "${base%/}" <<'SQL'
with r as (
    select row_number() over (order by created_at, consent_id) as no, student_code, token, consented_at
    from golden.guardian_consent where cohort = 'ai'
)
select json_build_object('base_url', :'base', 'students', json_agg(json_build_object(
    'no', no, 'code', student_code, 'consented', consented_at is not null,
    'consent_link', :'base' || '/pilot/consent/' || token) order by no))
from r having count(*) = 20;
SQL
)" || refuse CODES "DB를 읽지 못했다"
  [[ -n "$out" ]] || refuse CODES "초대가 $SIZE건이 아니다 (invite 먼저)"
  printf '%s\n' "$out"
}

cmd_report() {
  local blocked="${1:-}" code="${2:-}" out
  [[ "$blocked" =~ ^[0-9]+$ && "$code" =~ ^[0-9]+$ ]] || refuse REPORT "쓰는 법: report <차단 수> <종료 코드>"
  [[ -r "$REPORT_ENV" ]] || refuse REPORT "메일 설정 파일 없음: $REPORT_ENV"
  out="$(cmd_status)" || exit 1
  COHORT_BODY="$out BLOCKED_BEFORE_CONSENT=$blocked/5 DRIVER_EXIT=$code" \
    "$DOCKER" exec -i --env-file "$REPORT_ENV" -e COHORT_BODY "$APP" python - <<'PY' || refuse REPORT "결과 메일을 보내지 못했다"
import asyncio, os, sys

from golden.pilot import mail

# 건수뿐이다(가상 학생 · 이메일·참여 코드 없음). 07:00 리포트와 같은 틀·같은 받는 주소를 쓴다
body = "AI 코호트 등록 결과(가상 학생 · 실제 학생 아님)\n\n" + os.environ["COHORT_BODY"].replace(" ", "\n") + "\n"
to = os.environ.get("PILOT_REPORT_MAIL_TO", "").strip()
sent = bool(to) and asyncio.run(mail.send(to, "daily_report", {"day": "AI 코호트 등록", "body": body}, kind="cohort"))
sys.exit(0 if sent else 1)
PY
  echo "REPORT_OK=True"
}

case "${1:-}" in
  invite) cmd_invite ;;
  codes) cmd_codes ;;
  status) cmd_status ;;
  report) cmd_report "${2:-}" "${3:-}" ;;
  *) echo "쓰는 법: ai_cohort.sh invite | codes | status | report <차단 수> <종료 코드>" >&2; exit 2 ;;
esac
