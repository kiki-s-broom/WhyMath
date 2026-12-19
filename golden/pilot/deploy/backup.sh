#!/usr/bin/env bash
# 파일럿 VM 03:00 백업(S78) — scripts/backup/backup_whymath_pg.ps1(Windows 전용)과 같은 절차의 bash판.
#
# 순서: ①컨테이너 안 pg_dump(-Fc) → ②컨테이너 안 pg_restore --list 검증(깨진 덤프는 밖으로 안 나간다)
#       → ③호스트로 복사 → ④age 암호화(fail-closed · 평문은 지운다) → ⑤암호문이 PGDMP로 시작하지
#       않는지 자가검증 → ⑥오프사이트 복사(rclone) → ⑦보존 정책(최신 1개는 늘 남김 · 로컬·원격 둘 다).
# 원칙: 미성년자 PII가 든 덤프라 **암호화 없는 파일은 어디에도 남기지 않는다**. 암호화에 필요한 것
#       (age 바이너리·받는 사람 공개키 파일)이 없으면 덤프를 지우고 exit 1.
#
# 설정(환경변수 · 보통 golden/pilot/deploy/.env를 --env-file로 넘긴다):
#   BACKUP_DIR              로컬 보관 폴더(기본 /var/backups/whymath-pilot)
#   BACKUP_AGE_RECIPIENTS   age 공개키 파일(필수 — 한 줄에 하나 · 개인키는 VM에 두지 않는다)
#   BACKUP_RCLONE_REMOTE    rclone 대상(파일럿 VM 실제 값 pilot-s3:whymath-pilot-backups/backups — Lightsail 버킷) — 필수(아래 --no-offsite 예외)
#   BACKUP_RETENTION_DAYS   보존 일수(기본 14)
#   BACKUP_DB_CONTAINER     DB 컨테이너 이름(기본 whymath-pilot-db)
#   AGE_BIN · RCLONE_BIN · DOCKER_BIN  바이너리 경로 덮어쓰기(테스트용)
#
# 사용:
#   bash golden/pilot/deploy/backup.sh --env-file golden/pilot/deploy/.env
#   bash golden/pilot/deploy/backup.sh --env-file ... --no-offsite   # 오프사이트 없이(리허설 전용 · 경고)
# cron(03:00 · RUNBOOK 2절):
#   0 3 * * * cd /opt/whymath && bash golden/pilot/deploy/backup.sh --env-file golden/pilot/deploy/.env >> /var/log/whymath-pilot-backup.log 2>&1
# 종료 코드: 0 성공 · 1 실패(무엇이 실패했는지 FAIL 줄) · 2 인자 오류
set -euo pipefail

ENV_FILE=""
NO_OFFSITE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --env-file) ENV_FILE="${2:-}"; shift 2 ;;
    --no-offsite) NO_OFFSITE=1; shift ;;
    *) echo "FAIL 모르는 인자: $1" >&2; exit 2 ;;
  esac
done

if [[ -n "$ENV_FILE" ]]; then
  if [[ ! -f "$ENV_FILE" ]]; then echo "FAIL env 파일 없음: $ENV_FILE" >&2; exit 2; fi
  # KEY=VALUE 줄만 읽는다(주석·빈 줄 무시 · 이미 설정된 환경변수가 이긴다)
  while IFS='=' read -r key value; do
    [[ -z "$key" || "$key" == \#* ]] && continue
    [[ -z "${!key:-}" ]] && export "$key=$value"
  done < "$ENV_FILE"
fi

BACKUP_DIR="${BACKUP_DIR:-/var/backups/whymath-pilot}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
BACKUP_DB_CONTAINER="${BACKUP_DB_CONTAINER:-whymath-pilot-db}"
AGE_BIN="${AGE_BIN:-age}"
RCLONE_BIN="${RCLONE_BIN:-rclone}"
DOCKER_BIN="${DOCKER_BIN:-docker}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
NAME="whymath-pilot-${STAMP}.dump"
TMP_IN_CONTAINER="/tmp/${NAME}"
PLAIN="${BACKUP_DIR}/${NAME}"
ENC="${PLAIN}.age"

log() { echo "[$(date -u +%H:%M:%SZ)] $*"; }
# DB 컨테이너 안에서 pg 도구를 부른다. scram-sha-256 인증이라 컨테이너 안 소켓 접속도 비밀번호가
# 필요하다(2026-12-15 리허설 실측 — fe_sendauth: no password supplied). 비밀번호는 컨테이너 자신의
# POSTGRES_PASSWORD를 쓴다 — 호스트 명령줄·로그에 값이 나오지 않는다.
pgx() { "$DOCKER_BIN" exec "$BACKUP_DB_CONTAINER" sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" exec "$@"' sh "$@"; }
fail() {
  # 실패 때 평문 덤프가 남지 않게 지운다(호스트·컨테이너 둘 다)
  rm -f "$PLAIN"
  "$DOCKER_BIN" exec "$BACKUP_DB_CONTAINER" rm -f "$TMP_IN_CONTAINER" >/dev/null 2>&1 || true
  echo "FAIL $*" >&2
  exit 1
}

# 0) 선행 조건 — 하나라도 없으면 덤프를 만들기 전에 멈춘다(fail-closed)
[[ "$BACKUP_RETENTION_DAYS" =~ ^[0-9]+$ ]] || fail "BACKUP_RETENTION_DAYS가 정수가 아니다: $BACKUP_RETENTION_DAYS"
[[ -n "${BACKUP_AGE_RECIPIENTS:-}" ]] || fail "BACKUP_AGE_RECIPIENTS 미설정 - 암호화 없는 백업 금지(미성년자 PII)"
[[ -s "$BACKUP_AGE_RECIPIENTS" ]] || fail "age 공개키 파일이 없거나 비었다: $BACKUP_AGE_RECIPIENTS"
command -v "$AGE_BIN" >/dev/null 2>&1 || fail "age 바이너리 없음: $AGE_BIN (apt-get install age)"
if [[ "$NO_OFFSITE" -eq 0 ]]; then
  [[ -n "${BACKUP_RCLONE_REMOTE:-}" ]] || fail "BACKUP_RCLONE_REMOTE 미설정 - 오프사이트 없는 백업은 VM 디스크와 함께 사라진다(리허설이면 --no-offsite)"
  command -v "$RCLONE_BIN" >/dev/null 2>&1 || fail "rclone 바이너리 없음: $RCLONE_BIN"
fi
mkdir -p "$BACKUP_DIR" || fail "보관 폴더를 만들 수 없다: $BACKUP_DIR"
chmod 700 "$BACKUP_DIR" || true

# 1) 컨테이너 안 pg_dump(custom format)
log "pg_dump 시작 ($BACKUP_DB_CONTAINER)"
pgx pg_dump -U whymath -d whymath -Fc -f "$TMP_IN_CONTAINER" \
  || fail "pg_dump 실패(컨테이너 $BACKUP_DB_CONTAINER)"

# 2) 검증 — 잘리거나 깨진 덤프면 pg_restore --list가 0이 아닌 값을 낸다(변별력 있는 검사)
pgx pg_restore --list "$TMP_IN_CONTAINER" >/dev/null \
  || fail "pg_restore --list가 덤프를 거부했다(손상·잘림) - 호스트로 복사하지 않았다"

# 3) 호스트로 복사 후 컨테이너 임시 파일 삭제
umask 077
"$DOCKER_BIN" cp "${BACKUP_DB_CONTAINER}:${TMP_IN_CONTAINER}" "$PLAIN" || fail "docker cp 실패"
"$DOCKER_BIN" exec "$BACKUP_DB_CONTAINER" rm -f "$TMP_IN_CONTAINER" || true
[[ -s "$PLAIN" ]] || fail "복사한 덤프가 비었다: $PLAIN"

# 4) age 암호화 — 실패하면 평문을 지우고 멈춘다
"$AGE_BIN" -R "$BACKUP_AGE_RECIPIENTS" -o "$ENC" "$PLAIN" || { rm -f "$ENC"; fail "age 암호화 실패 - 평문 삭제"; }
[[ -s "$ENC" ]] || { rm -f "$ENC"; fail "age가 빈 파일을 냈다 - 평문 삭제"; }

# 5) 자가검증 — 암호문이 pg_dump 매직(PGDMP)으로 시작하면 암호화가 아니라 복사다
if [[ "$(head -c 5 "$ENC")" == "PGDMP" ]]; then
  rm -f "$ENC"
  fail "'.age' 파일이 PGDMP로 시작한다 - 평문이다. 둘 다 삭제"
fi
rm -f "$PLAIN"
log "OK 암호화 $(basename "$ENC") ($(stat -c %s "$ENC") bytes) · 평문 삭제"

# 6) 오프사이트 복사(암호문만)
if [[ "$NO_OFFSITE" -eq 0 ]]; then
  "$RCLONE_BIN" copy "$ENC" "$BACKUP_RCLONE_REMOTE" || fail "오프사이트 복사 실패 - 로컬 암호문은 남김: $ENC"
  log "OK 오프사이트 $BACKUP_RCLONE_REMOTE"
else
  log "경고 --no-offsite - 오프사이트 복사를 건너뛰었다(리허설 전용)"
fi

# 7) 보존 정책 — 보존 일수를 넘긴 *.dump.age 삭제, 단 최신 1개는 늘 남긴다
mapfile -t all < <(ls -1t "$BACKUP_DIR"/whymath-pilot-*.dump.age 2>/dev/null || true)
deleted=0
for f in "${all[@]:1}"; do
  if [[ -n "$(find "$f" -mtime +"$BACKUP_RETENTION_DAYS" -print 2>/dev/null)" ]]; then
    rm -f "$f"; deleted=$((deleted + 1))
  fi
done
if [[ "$NO_OFFSITE" -eq 0 ]]; then
  # 원격도 같은 일수로 — 오늘 올린 파일은 min-age에 걸리지 않으므로 최신 1개는 남는다
  "$RCLONE_BIN" delete "$BACKUP_RCLONE_REMOTE" --min-age "${BACKUP_RETENTION_DAYS}d" --include "whymath-pilot-*.dump.age" \
    || fail "원격 보존 정책 실패(복사는 끝났다)"
fi
log "OK 보존 ${BACKUP_RETENTION_DAYS}일 · 로컬 삭제 ${deleted}개 · 남은 $(( ${#all[@]} - deleted ))개"
echo "BACKUP_OK $ENC"
