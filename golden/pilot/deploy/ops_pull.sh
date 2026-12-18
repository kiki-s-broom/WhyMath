#!/usr/bin/env bash
# 운영 읽기 전용 창구(S82) — Kiki 머신의 받기 전용 SSH 키가 강제 명령(authorized_keys
# `restrict,command=`)으로 **이 스크립트만** 부른다. 키 주인이 적은 원격 명령은
# `SSH_ORIGINAL_COMMAND`로만 들어오고, 아래 허용 목록(두 개)에 정확히 같을 때만 실행한다.
#
#   dropoffs    → 어제 끊긴 세션의 마지막 튜터 발화(마스킹) JSON — AI 운영 보조 입력
#   utterances  → 어제 튜터 되묻기 턴의 학생 글(마스킹) JSON — Laya 섀도 배치 입력
#
# 둘 다 DB를 읽기만 하고, 원문은 컨테이너 안에서 `mask.mask`를 거친 뒤에만 나간다.
# 그 밖의 명령(빈 명령 포함)은 실행하지 않고 exit 1. 설정: APP_CONTAINER · DOCKER_BIN(테스트용).
set -uo pipefail

CONTAINER="${APP_CONTAINER:-whymath-pilot-app}"
DOCKER="${DOCKER_BIN:-docker}"
REQUEST="${SSH_ORIGINAL_COMMAND:-}"

case "$REQUEST" in
  dropoffs|utterances)
    exec "$DOCKER" exec "$CONTAINER" python -m golden.pilot.ops.daily_report "$REQUEST"
    ;;
  *)
    echo "OPS_PULL_REFUSED 허용 목록 밖 명령(dropoffs·utterances만)" >&2
    exit 1
    ;;
esac
