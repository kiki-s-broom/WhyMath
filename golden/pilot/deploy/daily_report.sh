#!/usr/bin/env bash
# 파일럿 VM 07:00 일일 리포트(S82) — cron이 부르는 래퍼. 앱 컨테이너 안에서 리포트 1통을 보낸다.
#
# 하는 일: ①리포트 날짜 = 서울 어제 ②Kiki 머신 야간 배치가 올린 AI 운영 보조 결과
#   (`$ASSIST_DIR/assist_<날짜>.json`)가 있으면 표준 입력으로 넘기고, 없으면 빈 입력(리포트에 "입력 없음")
#   ③`docker exec --env-file`로 메일 설정(SMTP·수신 주소)을 그 실행에만 넘긴다(앱 컨테이너 환경에 두지 않는다).
# 설정(환경변수 · 없으면 기본값):
#   REPORT_ENV_FILE  메일 설정 파일(기본 /etc/whymath-pilot/report.env · 600 권한 · 저장소 밖)
#   ASSIST_DIR       운영 보조 결과 폴더(기본 /var/lib/whymath-pilot/assist)
#   APP_CONTAINER    앱 컨테이너 이름(기본 whymath-pilot-app)
#   DOCKER_BIN       docker 경로 덮어쓰기(테스트용)
# cron(07:00 KST · VM 시계는 S78 런북이 Asia/Seoul로 맞춘다):
#   0 7 * * * bash /opt/whymath/golden/pilot/deploy/daily_report.sh >> $HOME/whymath-pilot-daily.log 2>&1
# 종료 코드: 리포트 CLI의 코드 그대로(0 보냄 · 1 발송 실패 · 2 수신 주소 미설정) · 2 = env 파일 없음.
set -uo pipefail

ENV_FILE="${REPORT_ENV_FILE:-/etc/whymath-pilot/report.env}"
ASSIST_DIR="${ASSIST_DIR:-/var/lib/whymath-pilot/assist}"
CONTAINER="${APP_CONTAINER:-whymath-pilot-app}"
DOCKER="${DOCKER_BIN:-docker}"

DAY="$(TZ=Asia/Seoul date -d yesterday +%F)"
if [[ ! -r "$ENV_FILE" ]]; then
  echo "$(date '+%F %T') FAIL 메일 설정 파일 없음: $ENV_FILE"
  exit 2
fi
ASSIST="$ASSIST_DIR/assist_${DAY}.json"
INPUT=/dev/null
SOURCE=none
if [[ -s "$ASSIST" ]]; then INPUT="$ASSIST"; SOURCE=file; fi

"$DOCKER" exec -i --env-file "$ENV_FILE" "$CONTAINER" \
  python -m golden.pilot.ops.daily_report report --date "$DAY" --assist-file - < "$INPUT"
rc=$?
echo "$(date '+%F %T') DAILY_REPORT_EXIT=$rc day=$DAY assist=$SOURCE"
exit $rc
