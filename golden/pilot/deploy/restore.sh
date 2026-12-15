#!/usr/bin/env bash
# 파일럿 VM 백업 복원(S78) — 리허설과 실제 복원(RUNBOOK 3절)이 같은 스크립트를 쓴다.
#
# 리허설(기본): 운영 DB는 건드리지 않고 같은 컨테이너 안 **빈 DB**(기본 whymath_rehearsal)를 새로 만들어
#   복원한 뒤, 골든 표의 행 수를 운영 DB와 나란히 출력하고 select 1로 연결을 확인한다.
# 실제 복원(--into whymath --i-know): 앱을 멈춘 상태에서 운영 DB를 비우고 복원한다(RUNBOOK 3절 순서대로만).
#
# 사용:
#   bash golden/pilot/deploy/restore.sh --file /var/backups/whymath-pilot/whymath-pilot-<시각>.dump.age \
#        --identity /root/age_identity.txt
#   bash ... --into whymath --i-know      # 실제 복원(운영 DB 덮어쓰기 · 되돌릴 수 없다)
# 개인키(identity)는 VM에 상주시키지 않는다 — 복원 때만 올리고 끝나면 지운다(RUNBOOK 3절).
# 종료 코드: 0 성공 · 1 실패 · 2 인자 오류
set -euo pipefail

FILE=""; IDENTITY=""; INTO="whymath_rehearsal"; I_KNOW=0
DB_CONTAINER="${BACKUP_DB_CONTAINER:-whymath-pilot-db}"
AGE_BIN="${AGE_BIN:-age}"; DOCKER_BIN="${DOCKER_BIN:-docker}"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --file) FILE="${2:-}"; shift 2 ;;
    --identity) IDENTITY="${2:-}"; shift 2 ;;
    --into) INTO="${2:-}"; shift 2 ;;
    --i-know) I_KNOW=1; shift ;;
    *) echo "FAIL 모르는 인자: $1" >&2; exit 2 ;;
  esac
done
[[ -f "$FILE" ]] || { echo "FAIL --file 없음: $FILE" >&2; exit 2; }
[[ -f "$IDENTITY" ]] || { echo "FAIL --identity 없음: $IDENTITY" >&2; exit 2; }
[[ "$INTO" =~ ^[a-z_][a-z0-9_]*$ ]] || { echo "FAIL DB 이름 형식: $INTO" >&2; exit 2; }
if [[ "$INTO" == "whymath" && "$I_KNOW" -ne 1 ]]; then
  echo "FAIL 운영 DB(whymath) 덮어쓰기는 --i-know가 있어야 한다(RUNBOOK 3절)" >&2; exit 2
fi

PLAIN="$(mktemp -p /tmp whymath-restore-XXXXXX.dump)"
cleanup() { rm -f "$PLAIN"; "$DOCKER_BIN" exec "$DB_CONTAINER" rm -f /tmp/restore.dump >/dev/null 2>&1 || true; }
trap cleanup EXIT

"$AGE_BIN" -d -i "$IDENTITY" -o "$PLAIN" "$FILE" || { echo "FAIL 복호화 실패" >&2; exit 1; }
[[ "$(head -c 5 "$PLAIN")" == "PGDMP" ]] || { echo "FAIL 복호화 결과가 pg_dump 파일이 아니다" >&2; exit 1; }
"$DOCKER_BIN" cp "$PLAIN" "${DB_CONTAINER}:/tmp/restore.dump"

# scram 인증 — 컨테이너 자신의 POSTGRES_PASSWORD로 접속한다(값이 호스트에 나오지 않는다)
pgx() { "$DOCKER_BIN" exec "$DB_CONTAINER" sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" exec "$@"' sh "$@"; }
psql() { pgx psql -U whymath -v ON_ERROR_STOP=1 -At "$@"; }
psql -d postgres -c "DROP DATABASE IF EXISTS ${INTO} WITH (FORCE)" >/dev/null
psql -d postgres -c "CREATE DATABASE ${INTO} OWNER whymath" >/dev/null
pgx pg_restore -U whymath -d "$INTO" --no-owner --exit-on-error /tmp/restore.dump \
  || { echo "FAIL pg_restore 실패" >&2; exit 1; }

# 확인 — 연결(select 1)과 골든 표 행 수
[[ "$(psql -d "$INTO" -c 'select 1')" == "1" ]] || { echo "FAIL 복원 DB select 1 실패" >&2; exit 1; }
tables="$(psql -d "$INTO" -c "select table_name from information_schema.tables where table_schema='golden' order by 1")"
[[ -n "$tables" ]] || { echo "FAIL 복원 DB에 golden 표가 없다" >&2; exit 1; }
echo "표 | 복원(${INTO}) | 운영(whymath)"
for t in $tables; do
  r="$(psql -d "$INTO" -c "select count(*) from golden.\"$t\"")"
  if [[ "$INTO" != "whymath" ]]; then
    o="$(psql -d whymath -c "select count(*) from golden.\"$t\"" 2>/dev/null || echo '-')"
  else
    o="(같음)"
  fi
  echo "$t | $r | $o"
done
echo "RESTORE_OK ${INTO}"
