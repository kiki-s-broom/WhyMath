# 파일럿 서버 RUNBOOK — 장애 때 손대는 것은 세 절차뿐

> S78(2026-12-15) 작성. 공통 규칙 14: **Kiki가 없어도 돈다.** 장애 때 하는 일은 아래 1~3절뿐이고,
> 그 밖의 장애면 고치지 말고 4절 "점검 중"을 켠다. 복구 목표 = 근무 시간 2시간 · 야간은 다음 날 09:00.
> 장애 횟수·복구 시간은 전부 `golden/pilot/WEEKLY.md`에 적는다(시작 시각 = 외부 체크 알림 시각).

서버 구성: 클라우드 VM 한 대 · 저장소 클론 `/opt/whymath` · 스택 `golden/pilot/deploy/docker-compose.vm.yml`
(컨테이너 `whymath-pilot-proxy`(Caddy · 80/443) → `whymath-pilot-app`(골든 API) → `whymath-pilot-db`(PostgreSQL 16)).
외부 가용성 체크 = `https://<도메인>/golden/health`(설정 기록 `deploy/UPTIME.md`).

모든 절차는 Kiki PC PowerShell에서 VM에 SSH로 들어가 실행한다(접속 = `golden/reports_phase4/S78/런북.md` A블록이 저장한 `$env:PILOT_VM`).

## 0. 먼저 상태 보기(읽기 전용)

```bash
# 실행 시스템: VM(bash) — SSH로 들어온 뒤
cd /opt/whymath
docker compose --env-file golden/pilot/deploy/.env -f golden/pilot/deploy/docker-compose.vm.yml ps
D=$(grep ^PILOT_DOMAIN= golden/pilot/deploy/.env | cut -d= -f2); curl -s -o /dev/null -w "HEALTH_HTTP=%{http_code}\n" --resolve "$D:443:127.0.0.1" "https://$D/golden/health" --max-time 10
df -h / | tail -1
```

판정: 컨테이너 셋이 `running`(db는 `healthy`)이고 `HEALTH_HTTP=200`이면 서버 쪽은 정상이다(외부 체크가 계속 빨강이면 DNS·인증서 문제 — 4절).

## 1. Docker 재시작(첫 번째로 시도)

```bash
# 실행 시스템: VM(bash)
cd /opt/whymath
docker compose --env-file golden/pilot/deploy/.env -f golden/pilot/deploy/docker-compose.vm.yml restart
sleep 30
docker compose --env-file golden/pilot/deploy/.env -f golden/pilot/deploy/docker-compose.vm.yml ps
```

성공: 2분 안에 외부 체크가 초록으로 돌아온다. 실패면 2절.

## 2. VM 재부팅

```bash
# 실행 시스템: VM(bash) — 재부팅하면 SSH가 끊긴다. 3분 뒤 다시 접속해 0절을 돌린다
sudo reboot
```

컨테이너는 `restart: unless-stopped`이고 Docker 서비스가 부팅 때 켜지므로 손대지 않아도 다시 뜬다.
VM 콘솔에서 SSH가 3분 넘게 안 되면 클라우드 콘솔의 "재부팅" 버튼을 쓴다. 그래도 안 되면 4절.

## 3. 백업 복원(DB가 깨졌을 때만 · 되돌릴 수 없다)

순서: ①앱 정지 ②개인키 임시 업로드 ③복원 ④앱 시작 ⑤개인키 삭제. 복원은 마지막 백업 시점(03:00) 이후 기록을 잃는다 — WEEKLY.md에 잃은 구간을 적는다.

```powershell
# 실행 시스템: Kiki PC PowerShell — 개인키를 VM에 잠시 올린다(복원 끝나면 4번 블록이 지운다)
cd C:\Users\kiki\Desktop\__AI\WhyMath
scp "$HOME\whymath-pilot-age-identity.txt" "${env:PILOT_VM}:/tmp/age_identity.txt"
```

```bash
# 실행 시스템: VM(bash)
cd /opt/whymath
docker compose --env-file golden/pilot/deploy/.env -f golden/pilot/deploy/docker-compose.vm.yml stop app
LATEST=$(ls -1t /var/backups/whymath-pilot/whymath-pilot-*.dump.age | head -1); echo "LATEST=$LATEST"
bash golden/pilot/deploy/restore.sh --file "$LATEST" --identity /tmp/age_identity.txt --into whymath --i-know
docker compose --env-file golden/pilot/deploy/.env -f golden/pilot/deploy/docker-compose.vm.yml start app
shred -u /tmp/age_identity.txt; ls /tmp/age_identity.txt 2>/dev/null || echo "IDENTITY_REMOVED=True"
```

성공: `RESTORE_OK whymath` · `IDENTITY_REMOVED=True` · 0절 `HEALTH_HTTP=200`.
로컬 백업이 없으면(VM 디스크 소실) 오프사이트에서 받는다: `rclone copy <원격>:<폴더>/<파일> /var/backups/whymath-pilot/`.

## 4. "점검 중" 켜기(위 세 절차로 안 될 때 · 그 밖의 장애 전부)

`PILOT_MAINTENANCE=1`이면 `/golden/health`를 뺀 모든 `/golden/*` 요청이 503과 안내 한 줄
(`{"maintenance": true, "detail": "지금은 점검 중이에요. 잠시 뒤에 다시 열어 주세요."}`)을 돌려준다.
앱은 이 응답을 받으면 안내 화면을 보인다(앱 쪽 화면은 S81).

```bash
# 실행 시스템: VM(bash) — 켜기. 끌 때는 같은 블록에서 =1을 =0으로 바꾼 줄을 쓴다
cd /opt/whymath
sed -i 's/^PILOT_MAINTENANCE=.*/PILOT_MAINTENANCE=1/' golden/pilot/deploy/.env
docker compose --env-file golden/pilot/deploy/.env -f golden/pilot/deploy/docker-compose.vm.yml up -d app
sleep 20; docker exec whymath-pilot-app python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/golden/health').read().decode())"
```

성공: health 응답에 `"maintenance":true`. 점검 중에도 health가 200이므로 외부 체크는 초록이다 — 점검 시작·끝 시각은 WEEKLY.md에 손으로 적는다.

## 하지 않는 것

- 운영 DB(`whymath-pg` · Kiki PC)를 VM으로 옮기지 않는다 — 파일럿 DB는 빈 상태에서 시작했다.
- VM 안에서 VM을 감시하지 않는다(외부 체크만이 다운을 판정한다).
- 위 절차 밖의 코드·설정 변경(운영 중 제품 변경 금지 · 공통 규칙 5).
