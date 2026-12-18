#!/usr/bin/env bash
# AI 운영 보조 결과 받는 곳(S82) — Kiki 머신의 올리기 전용 SSH 키가 강제 명령(authorized_keys
# `restrict,command=`)으로 **이 스크립트만** 부른다. 표준 입력의 JSON 한 덩이를 검사해
# `$ASSIST_DIR/assist_<날짜>.json`으로 둔다. 모양이 틀리면 버리고 exit 1(리포트는 "입력 없음"으로 간다).
#
# 받는 모양: {"day": "YYYY-MM-DD", "lines": [문자열 3개]} — 세 줄에는 유형·세션 ID·건수뿐(발화 원문 없음).
# 크기 상한 64KB. 설정: ASSIST_DIR(기본 /var/lib/whymath-pilot/assist).
set -euo pipefail

INBOX="${ASSIST_DIR:-/var/lib/whymath-pilot/assist}"
mkdir -p "$INBOX"
tmp="$(mktemp "$INBOX/.incoming.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
head -c 65536 > "$tmp"

if ! day="$(python3 - "$tmp" <<'PY'
import json
import re
import sys

# 날짜 모양과 세 줄 모양만 본다(다른 키는 무시)
with open(sys.argv[1], encoding="utf-8") as fh:
    data = json.load(fh)
day = str(data.get("day"))
lines = data.get("lines")
if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
    sys.exit(1)
if not (isinstance(lines, list) and len(lines) == 3 and all(isinstance(x, str) for x in lines)):
    sys.exit(1)
print(day)
PY
)"; then
  echo "INBOX_REJECTED 모양이 틀린 입력(날짜·세 줄)"
  exit 1
fi

mv "$tmp" "$INBOX/assist_${day}.json"
trap - EXIT
echo "INBOX_OK assist_${day}.json"
