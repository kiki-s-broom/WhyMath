#!/usr/bin/env bash
# S85 AI 코호트 도우미 — VM에서 돈다. 보통은 Kiki PC의 kiki_ai_cohort.ps1이 ssh로 부른다.
#
#   invite                 S84 판정이 go이고 리허설이 통과했을 때만, 테스트 보호자 주소 20개
#                          (메일 보내는 주소의 +s85-01 ~ +s85-20 별칭)로 코호트 `ai` 초대를 보낸다.
#                          다시 돌리면 모자란 번호부터 이어서 보낸다(20건이면 아무것도 안 보낸다).
#   key check              튜터 AI 키를 넣어야 하는지 한 줄(TUTOR_KEY_NEEDED). S84가 go가 아니면 거부.
#   key                    표준 입력의 키로 튜터를 한 번 불러 보고, 통할 때만 .env에 넣는다(이미 있으면 건너뛴다).
#                          앱에는 바로 이어지는 invite가 앱을 다시 띄울 때 함께 들어간다(재기동 한 번).
#   codes                  등록 드라이버가 읽을 참여 코드 JSON. 터미널에는 내지 않는다(파일로만).
#   status                 건수 한 줄(개인정보 없음).
#   verify <본인 초대로 잰 차단 수>   예약 전 마지막 확인. 확인용 초대(코호트 `s85-probe` · 메일 없음)로 동의 전 등록이
#                          막히는지 재고, 등록·시작 평가·동의 순서를 DB에서 다시 본다. 다 맞을 때만 VERIFY_OK=True.
#   report <차단 수> <드라이버 종료 코드> [이름=값 …]   건수와 튜터 상태를 운영자 메일 1통으로 보낸다(세션이 읽는다).
#
# 조건이 안 맞으면 `…_REFUSED=True — 이유`를 내고 exit 1. 주소·코드·비밀번호·토큰·키는 화면에 내지 않는다.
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
KEY_NAME=WHYMATH_OPENROUTER_API_KEY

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

# 관문: 보고의 판정 줄(줄 머리)과 DB의 리허설 표를 둘 다 본다 — 본문 속 글자는 세지 않는다
# 아직 고르지 않은 「판정: go / no-go」 줄은 go가 아니다. $1 = 거부 줄의 이름
gate() {
  grep -E '^(> *)?(\*\*)?판정: *go([^-[:alnum:]]|$)' "$S84_REPORT" 2>/dev/null | grep -vEq 'go */ *no-go' \
    || refuse "$1" "S84 보고에 「판정: go」 줄이 없다 (S84가 끝난 뒤에)"
  bash "$DEPLOY/rehearsal.sh" status | grep -q '^REHEARSAL_PASS=True$' \
    || refuse "$1" "리허설 표가 통과가 아니다 (REHEARSAL_PASS=True 필요)"
}

# .env의 한 줄($2=$3)만 바꾼 새 파일을 만들고, 나머지 줄이 그대로인지 본 뒤에 바꿔 끼운다. $1 = 거부 줄의 이름
write_env() {
  local tmp
  # 읽지 못하면 아래 비교의 양쪽이 모두 비어 "같다"가 된다 — 그 전에 멈춘다
  [[ -r "$ENV_FILE" && -s "$ENV_FILE" ]] || refuse "$1" "환경 파일을 읽을 수 없다 (바꾸지 않았다)"
  tmp="$(umask 077; mktemp "$DEPLOY/.env.s85.XXXXXX")" || refuse "$1" "임시 파일을 만들 수 없다"
  { grep -v "^$2=" "$ENV_FILE"; printf '%s=%s\n' "$2" "$3"; } > "$tmp"
  if ! cmp -s <(grep -v "^$2=" "$ENV_FILE") <(grep -v "^$2=" "$tmp"); then
    rm -f "$tmp"; refuse "$1" "다른 설정 줄이 달라져서 바꾸지 않았다"
  fi
  mv "$tmp" "$ENV_FILE" || refuse "$1" "환경 파일을 바꾸지 못했다"
}

# 튜터를 실제로 부른다(정해 둔 글 · 학생 글 아님). 대체 문장이 아닌 답이 오면 성공. 세 번까지 해 본다.
# docker 선택지를 그대로 받는다: `-e 이름`이면 그 환경변수를 컨테이너에 넘긴다(값은 명령 인자에 없다)
tutor_live() {
  "$DOCKER" exec -i "$@" "$APP" python - <<'PY'
import asyncio, inspect, os, sys

from golden import api, problems, tutor
from golden.pilot import mask

if os.environ.get("GOLDEN_FAKE_LLM") == "1":
    sys.exit("TUTOR_CHECK=가짜 모드라 확인할 수 없다")
# 키가 들어가면 학생 글이 클라우드로 간다 — 이 이미지가 정말 가린 사본만 보내는지 먼저 본다
if "010-1234-5678" in mask.mask("010-1234-5678") or "mask.mask(body.text)" not in inspect.getsource(api):
    sys.exit("TUTOR_CHECK=이 앱에는 개인정보 가리기가 없다")
item = problems.load_problems("linear_fn")[0]
for _ in range(3):
    # 실패하면 튜터가 오류 종류만 기록하고 대체 문장(degraded)을 준다
    if not asyncio.run(tutor.ask(item, [], "잘 모르겠어요")).degraded:
        sys.exit(0)
sys.exit(1)
PY
}

cmd_key() {
  local key needed=True
  gate KEY
  [[ -r "$ENV_FILE" && -s "$ENV_FILE" ]] || refuse KEY "환경 파일을 읽을 수 없다"
  if [[ -n "$(value "$ENV_FILE" "$KEY_NAME")" ]]; then needed=False; fi
  if [[ "${1:-}" == check ]]; then echo "TUTOR_KEY_NEEDED=$needed"; return; fi
  if [[ "$needed" == False ]]; then echo "TUTOR_KEY_OK=True (이미 들어 있다)"; return; fi
  IFS= read -r key || true
  # Windows에서 온 줄 끝(CR)과 앞머리 표시(BOM)를 뗀다
  key="${key%$'\r'}"; key="${key#$'\xef\xbb\xbf'}"
  [[ "$key" =~ ^[A-Za-z0-9_-]{20,200}$ ]] || refuse KEY "키 모양이 아니다 (비었거나 다른 글자가 섞였다)"
  WHYMATH_OPENROUTER_API_KEY="$key" tutor_live -e "$KEY_NAME" >&2 \
    || refuse KEY "이 키로 튜터가 답하지 않는다 (키가 틀렸거나 잔액이 없거나 연결이 안 된다 · 저장하지 않았다)"
  write_env KEY "$KEY_NAME" "$key"
  echo "TUTOR_KEY_OK=True (시험 호출 성공 · 저장했다)"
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
  if [[ "$new" != "$allow" ]]; then write_env INVITE PILOT_MAIL_ALLOWLIST "$new"; fi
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
  gate INVITE
  FROM="$(value "$ENV_FILE" PILOT_MAIL_FROM)"
  [[ "$FROM" == *@*.* ]] || refuse INVITE "메일 보내는 주소가 비어 있다 (S84 런북 1단계 먼저)"
  have="$(counts | cut -f1)"
  [[ "$have" =~ ^[0-9]+$ ]] || refuse INVITE "진행 건수를 읽지 못했다 (DB 컨테이너 확인)"
  [[ "$have" -le "$SIZE" ]] || refuse INVITE "코호트 ai의 초대가 $have건이다 ($SIZE건보다 많다 · 세션에)"
  allow="$(value "$ENV_FILE" PILOT_MAIL_ALLOWLIST)"
  if [[ "$have" -gt 0 && ",$allow," != *",$(alias_of 1),"* ]]; then
    refuse INVITE "이 스크립트가 보내지 않은 ai 초대가 $have건 있다 (번호가 어긋난다 · 세션에)"
  fi
  # 초대가 다 나갔어도 부른다 — 뒤늦게 넣은 튜터 키가 앱에 들어가게(바뀐 것이 없으면 compose가 그냥 둔다)
  allow_aliases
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

# 등록이 동의보다 빨라 한 명의 차단을 본인 초대로 재지 못했을 때(2026-12-26 sim-P4-5) 같은 조건의 초대로 잰다.
# 주소는 허용 목록 밖의 example.com이라 메일이 나가지 않는다 → 아무도 동의할 수 없어 누르는 시각과 경쟁하지 않는다
# 거부 이유의 이름($1 · 영문)은 결과 메일에 실린다 — 화면을 옮겨 적지 않아도 세션이 원인을 안다
refuse_verify() { echo "VERIFY_WHY=$1"; refuse VERIFY "$2"; }
cmd_verify() {
  local own="${1:-}" before after registered under14 leaked pre first probes held
  [[ "$own" =~ ^[0-5]$ ]] || refuse_verify USAGE "쓰는 법: verify <본인 초대로 잰 차단 수 0~5>"
  before="$(counts)" || refuse_verify DB "DB를 읽지 못했다 (DB 컨테이너 확인)"
  line <<< "$before"
  IFS=$'\t' read -r _ registered under14 leaked pre _ <<< "$before"
  [[ "$registered/$pre" == "$SIZE/$SIZE" ]] || refuse_verify COUNTS "등록과 시작 평가가 $SIZE명이 아니다"
  [[ "$under14/$leaked" == 5/0 ]] || refuse_verify UNDER14 "만 14세 미만 5명이 모두 동의하고 등록한 상태가 아니다"
  # 확인용 초대 하나는 한 명 몫이다 — 두 명 이상을 재지 못했으면 이것으로 메우지 않는다
  [[ "$own" -ge 4 ]] || refuse_verify OWN_BLOCKS "본인 초대로 잰 차단이 $own명이다 (4명 이상이어야 한다)"
  "$DOCKER" exec -i "$APP" python - >&2 <<'PY' || refuse_verify PROBE "동의 전 등록이 막히는지 재지 못했다"
import json, os, sys, urllib.error, urllib.request

if not os.environ.get("PILOT_MAIL_ALLOWLIST", "").strip():
    sys.exit("PROBE_BLOCKED=False 메일 허용 목록이 비어 있다")

def post(path, body):
    head = {"content-type": "application/json", "X-Pilot-Admin-Token": os.environ.get("PILOT_ADMIN_TOKEN", "")}
    url = os.environ.get("APP_URL", "http://127.0.0.1:8000") + path
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=head, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)

try:
    status, sent = post("/pilot/invite", {"guardian_email": "s85-probe@example.com", "cohort": "s85-probe"})
    if status != 200 or sent["mail_sent"] is not False:
        sys.exit(f"PROBE_BLOCKED=False 초대 HTTP {status}")
    # 생년월은 재지 못한 학생(코호트 정의 19번)과 같다
    status, body = post("/pilot/onboard", {
        "student_code": sent["student_code"], "nickname": "s85-probe", "birth_ym": "2013-11", "agree_terms": True})
except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
    sys.exit(f"PROBE_BLOCKED=False {type(exc).__name__}")
if status != 403 or "보호자 동의" not in str(body.get("detail")):
    sys.exit(f"PROBE_BLOCKED=False 등록 HTTP {status}")
PY
  after="$(counts)" || refuse_verify DB "DB를 읽지 못했다 (DB 컨테이너 확인)"
  [[ "$after" == "$before" ]] || refuse_verify CHANGED "확인하는 동안 ai 건수가 바뀌었다"
  IFS=$'\t' read -r first probes held < <(sql < "$ROOT/golden/pilot/analysis/ai_consent_order.sql")
  [[ "$first" == 5 ]] || refuse_verify ORDER "동의가 등록보다 먼저인 만 14세 미만이 ${first:-?}/5명이다"
  [[ "$probes" -ge 1 && "$held" == "$probes" ]] || refuse_verify PROBE_ROWS "확인용 초대가 동의 전·미등록 상태가 아니다"
  tutor_live >&2 || refuse_verify TUTOR "튜터가 답하지 않는다"
  echo "VERIFY_OK=True BLOCKED_OWN_INVITE=$own/5 PROBE_BLOCKED=1/1 CONSENT_BEFORE_REGISTER=$first/5"
}

cmd_report() {
  local blocked="${1:-}" code="${2:-}" out tutor=False more
  [[ "$blocked" =~ ^[0-9]+$ && "$code" =~ ^[0-9]+$ ]] || refuse REPORT "쓰는 법: report <차단 수> <종료 코드> [이름=값 …]"
  for more in "${@:3}"; do
    [[ "$more" =~ ^[A-Z0-9_]+=[A-Za-z0-9_/:-]+$ ]] || refuse REPORT "쓰는 법: report <차단 수> <종료 코드> [이름=값 …]"
  done
  [[ -r "$REPORT_ENV" ]] || refuse REPORT "메일 설정 파일 없음: $REPORT_ENV"
  out="$(cmd_status)" || exit 1
  # 돌고 있는 앱이 가진 키로 확인한다(.env에만 있고 앱에 안 들어간 경우를 가른다)
  if [[ -n "$(value "$ENV_FILE" "$KEY_NAME")" ]]; then out="$out TUTOR_KEY_SET=True"; else out="$out TUTOR_KEY_SET=False"; fi
  if tutor_live >&2; then tutor=True; fi
  out="$out TUTOR_LIVE=$tutor"
  echo "TUTOR_LIVE=$tutor"  # 메일이 실패해도 튜터 결과는 남긴다
  out="$out BLOCKED_BEFORE_CONSENT=$blocked/5 DRIVER_EXIT=$code"
  for more in "${@:3}"; do out="$out $more"; done
  COHORT_BODY="$out" \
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
  key) cmd_key "${2:-}" ;;
  codes) cmd_codes ;;
  status) cmd_status ;;
  verify) cmd_verify "${2:-}" ;;
  report) cmd_report "${@:2}" ;;
  *) echo "쓰는 법: ai_cohort.sh key [check] | invite | codes | status | verify <차단 수> | report <차단 수> <종료 코드>" >&2; exit 2 ;;
esac
