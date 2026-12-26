# S85 AI 코호트 실행기 — Kiki 머신(Phaiakes9). 런북 = golden/reports_phase4/S85/런북.md
#
#   -Mode register   (S84 판정 go 뒤 한 번) 튜터 AI 키 넣기(없을 때만) → VM에서 초대 20건 → 참여 코드 받기 → 등록·사전 평가 → 결과 메일
#                    동의 페이지 5개가 브라우저에 열리면 사람이 두 칸을 체크하고 누른다(스크립트가 대신 누르지 않는다).
#                    도중에 멈추면 이유를 내고 끝난다. 다시 돌리면 된 것은 건너뛰고 이어서 한다.
#   -Mode finish     (2026-12-26 한 번) 등록은 됐는데 한 명의 시작 평가와 차단 확인이 빠졌을 때의 마무리:
#                    남은 시작 평가 → VM이 차단·건수를 다시 확인(verify) → 다 맞을 때만 예약 → 결과 메일. 초대·동의는 하지 않는다.
#   -Mode schedule   월·수·금 20:10에 -Mode day를 예약한다(등록이 끝난 뒤 한 번 · 첫 실행은 다가오는 월요일).
#   -Mode day        학생 20명이 5문항씩 푼다(작업 스케줄러가 부른다 · ssh 없음 · 그날 두 번 돌려도 한 번만 푼다).
#   -Mode post       5주차 사후 평가(서버 스위치 PILOT_POST_TEST_OPEN=1을 켠 뒤).
#
# 파이썬 코드는 작업 폴더 WhyMath-ops(main 고정)에서 읽는다 — 공유 작업 사본의 브랜치와 무관.
# 학생 글은 로컬 Ollama가 만들고 시드는 이 PC를 떠나지 않는다. 진행 기록·학생 글은 $HOME\whymath-pilot-cohort에만 둔다.
# 참여 코드 파일은 등록이 끝나거나 멈추면 바로 지운다(창을 닫아 남은 것은 다음 실행이 지운다). 화면·기록·메일에는 건수만 나간다.
# 튜터 AI 키는 표준 입력으로만 VM에 보낸다 — 화면·기록·명령줄에 남기지 않는다. 키가 안 통해도 등록은 계속하고 끝에 실패로 알린다.
# 기록: $HOME\whymath-pilot-cohort\cohort.log
# 종료 코드: 0 = 다 됨 · 1 = 실패가 있다 · 2 = 시작 조건이 안 맞음 · 3 = 동의를 기다리다 멈춤

param([ValidateSet("register", "finish", "schedule", "day", "post")][string]$Mode = "register")

$ErrorActionPreference = "Continue"
$Main = "C:\Users\kiki\Desktop\__AI\WhyMath"
$Ops = "C:\Users\kiki\Desktop\__AI\WhyMath-ops"
$Py = "$Main\src\backend\.venv\Scripts\python.exe"
$Work = Join-Path $HOME "whymath-pilot-cohort"
$Codes = Join-Path $Work "codes.json"
$Log = Join-Path $Work "cohort.log"
$Vm = [Environment]::GetEnvironmentVariable("PILOT_VM", "User")
$Remote = "/opt/whymath/golden/pilot/deploy/ai_cohort.sh"
New-Item -ItemType Directory -Force -Path $Work | Out-Null
# 앞 실행의 창이 도중에 닫혀 남은 참여 코드 파일이 있으면 먼저 지운다
if (Test-Path $Codes) { Remove-Item -Force $Codes }

function Write-CohortLog([string]$Line) {
    $Now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $Log -Value "$Now $Line" -Encoding UTF8
    Write-Host $Line
}
function Stop-Cohort([string]$Reason) {
    Write-CohortLog "COHORT_REFUSED=True mode=$Mode - $Reason"
    exit 2
}

# 이 PC에 있는 튜터 AI 키(없으면 빈 글). 값은 돌려주기만 하고 어디에도 쓰지 않는다
function Get-PcKey {
    foreach ($Name in "WHYMATH_OPENROUTER_API_KEY", "OPENROUTER_API_KEY") {
        foreach ($Scope in "Process", "User") {
            $Value = [Environment]::GetEnvironmentVariable($Name, $Scope)
            if ($Value) { return $Value.Trim() }
        }
    }
    return ""
}

if (-not (Test-Path "$Ops\src\backend\golden\pilot\ai_cohort.py")) { Stop-Cohort "드라이버가 없다(코드 PR 머지 전이거나 WhyMath-ops가 옛 main)" }
if (-not (Test-Path $Py)) { Stop-Cohort "파이썬 환경이 없다: $Py" }

# 파이썬·ssh 한글 출력을 UTF-8로 주고받는다. 이 창에 남은 시험용 값은 끈다(가짜 글을 서버에 넣지 않게)
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Remove-Item Env:GOLDEN_FAKE_LLM, Env:GOLDEN_TEST_MODE, Env:GOLDEN_UNITS, Env:GOLDEN_UNITS_DIR -ErrorAction SilentlyContinue
$env:GOLDEN_SIM_SEED_DIR = "$Main\golden\sim\seed"
$env:GOLDEN_SIM_STUDENT_MODEL = "qwen2.5:7b"
Set-Location "$Ops\src\backend"

# 하루치에 필요한 것(시드 · 로컬 모델)
$SeedOk = Test-Path "$env:GOLDEN_SIM_SEED_DIR\utterances.txt"
$ModelOk = (ollama list 2>$null | Out-String) -match "qwen2\.5:7b"

if ($Mode -eq "schedule") {
    if (-not (Test-Path "$Work\cohort_state.json")) { Stop-Cohort "등록 기록이 없다(-Mode register 먼저)" }
    $Task = Get-ScheduledTask -TaskName "WhyMath-ai-cohort" -ErrorAction SilentlyContinue
    if (-not $Task) {
        $Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Mode day"
        # 첫 실행은 다가오는 월요일 — 운영 1주차가 월·수·금 세 번을 다 갖게 한다. 이미 있는 예약은 다시 만들지 않는다(날짜가 밀린다)
        $Add = (8 - [int](Get-Date).DayOfWeek) % 7
        if ($Add -eq 0 -and (Get-Date).Hour -ge 20) { $Add = 7 }
        $First = (Get-Date).Date.AddDays($Add).AddHours(20).AddMinutes(10)
        $Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Wednesday, Friday -At $First
        Register-ScheduledTask -TaskName "WhyMath-ai-cohort" -Action $Action -Trigger $Trigger | Out-Null
        $Task = Get-ScheduledTask -TaskName "WhyMath-ai-cohort" -ErrorAction SilentlyContinue
        Write-CohortLog "FIRST_RUN=$($First.ToString('yyyy-MM-dd HH:mm'))"
    }
    # 예약이 있어도 시드나 모델이 없으면 매번 거부되므로 성공으로 끝내지 않는다
    $Ready = ($Task.State -eq "Ready") -and $SeedOk -and $ModelOk
    Write-CohortLog "SCHEDULE_OK=$Ready TASK_STATE=$($Task.State) SEED_OK=$SeedOk MODEL_OK=$ModelOk"
    if ($Ready) { exit 0 }
    exit 1
}

if ($Mode -eq "day" -or $Mode -eq "post") {
    if ($Mode -eq "day" -and -not ($SeedOk -and $ModelOk)) { Stop-Cohort "SEED_OK=$SeedOk MODEL_OK=$ModelOk (Ollama 앱이 켜져 있는지 확인)" }
    & $Py -u -m golden.pilot.ai_cohort $Mode --state-dir $Work 2>&1 | ForEach-Object { Write-CohortLog ([string]$_) }
    $Rc = $LASTEXITCODE
    Write-CohortLog "MODE=$Mode EXIT=$Rc"
    exit $Rc
}

if (-not $Vm) { Stop-Cohort "PILOT_VM 사용자 환경변수 없음(S78 런북 A블록)" }

# ---- 마무리 ----
if ($Mode -eq "finish") {
    if (-not (Test-Path "$Work\cohort_state.json")) { Stop-Cohort "등록 기록이 없다" }
    $Base = (Get-Content -Raw -Encoding UTF8 "$Work\cohort_state.json" | ConvertFrom-Json).base_url
    if (-not $Base) { Stop-Cohort "등록 기록에 서버 주소가 없다" }
    # 모델이나 시드가 없으면 예약이 걸려도 매번 거부된다 - 서버를 부르기 전에 멈춘다
    if (-not ($SeedOk -and $ModelOk)) { Stop-Cohort "SEED_OK=$SeedOk MODEL_OK=$ModelOk (Ollama 앱을 켜고 같은 블록을 다시 붙인다)" }
    Write-CohortLog "FINISH_START"
    # ① 남은 시작 평가. 20명이 모두 등록됐으므로 참여 코드는 받지 않는다(초대 없는 파일을 준다 · 등록이 안 된 학생이 있으면 실패로 남는다)
    #    차단 기록이 빠진 학생 때문에 종료 코드는 1이 정상이다 - 됐는지는 ②에서 서버 DB로 본다
    Set-Content -Path $Codes -Encoding UTF8 -Value "{`"base_url`": `"$Base`", `"students`": []}"
    $Blocked = 0
    & $Py -u -m golden.pilot.ai_cohort register --codes $Codes --state-dir $Work 2>&1 | ForEach-Object {
        $Text = [string]$_
        Write-CohortLog $Text
        if ($Text -match "blocked_before_consent=(\d+)/") { $Blocked = [int]$Matches[1] }
    }
    $DriverExit = $LASTEXITCODE
    Remove-Item -Force $Codes
    # ② VM: 최신 main을 받고, 차단·건수·동의 순서를 다시 확인한다
    $Facts = @("VERIFY_OK=False")
    ssh -T -o ConnectTimeout=20 $Vm "cd /opt/whymath && git fetch -q origin main && git checkout -q -B main origin/main && bash $Remote verify $Blocked" 2>&1 | ForEach-Object {
        Write-CohortLog ([string]$_)
        if ([string]$_ -match "^VERIFY_OK=True ") { $Facts = ([string]$_).Trim() -split " " }
        if ([string]$_ -match "^VERIFY_WHY=[A-Z0-9_]+") { $Facts += $Matches[0] }
    }
    $VerifyExit = $LASTEXITCODE
    $Facts += "VERIFY_EXIT=$VerifyExit"
    # ③ 확인이 다 맞을 때만 예약한다
    $Scheduled = $false
    if ($VerifyExit -eq 0 -and $Facts[0] -eq "VERIFY_OK=True") {
        powershell -NoProfile -ExecutionPolicy Bypass -File $PSCommandPath -Mode schedule 2>&1 | ForEach-Object {
            Write-Host ([string]$_)
            if ([string]$_ -match "FIRST_RUN=(\S+)") { $Facts += "FIRST_RUN=$($Matches[1])" }
        }
        $Scheduled = $LASTEXITCODE -eq 0
    }
    else { Write-CohortLog "SCHEDULE_SKIPPED=True - 확인이 맞지 않아 예약하지 않았다" }
    $Facts += "SCHEDULE_OK=$Scheduled"
    # ④ 결과 메일(건수만 · 세션이 읽는다). 확인이 틀렸어도 보낸다
    ssh -T -o ConnectTimeout=20 $Vm "bash $Remote report $Blocked $DriverExit $($Facts -join ' ')" 2>&1 | ForEach-Object { Write-CohortLog ([string]$_) }
    $ReportExit = $LASTEXITCODE
    $Done = $Scheduled -and ($ReportExit -eq 0)
    Write-CohortLog "FINISH_DONE=$Done VERIFY_EXIT=$VerifyExit SCHEDULE_OK=$Scheduled REPORT_EXIT=$ReportExit DRIVER_EXIT=$DriverExit"
    if ($Done) { exit 0 }
    exit 1
}

# ---- 등록 ----
Write-CohortLog "REGISTER_START SEED_OK=$SeedOk MODEL_OK=$ModelOk"

# ⓪ VM: 최신 main을 받고, 튜터 AI 키가 필요한지 묻는다(S84가 go가 아니면 VM이 거부한다)
$NeedKey = $false
ssh -T -o ConnectTimeout=20 $Vm "cd /opt/whymath && git fetch -q origin main && git checkout -q -B main origin/main && bash $Remote key check" 2>&1 | ForEach-Object {
    Write-CohortLog ([string]$_)
    if ([string]$_ -match "TUTOR_KEY_NEEDED=True") { $NeedKey = $true }
}
$CheckExit = $LASTEXITCODE
if ($CheckExit -ne 0) { Write-CohortLog "KEY_CHECK_EXIT=$CheckExit - 여기서 멈춘다"; exit 1 }
if ($NeedKey) {
    # 키는 ASCII뿐이다 — 이 인코딩이면 앞머리 표시(BOM)가 붙지 않는다
    $OutputEncoding = [System.Text.Encoding]::ASCII
    $PcKey = Get-PcKey
    Write-CohortLog "PC_KEY_FOUND=$([bool]$PcKey)"
    # 이 PC의 키를 먼저 써 보고, 없거나 안 통하면 한 번만 물어본다
    foreach ($Source in "pc", "ask") {
        $Key = $PcKey
        if ($Source -eq "ask") {
            Write-Host "튜터 AI 키가 필요하다. 키 만드는 곳: https://openrouter.ai/settings/keys"
            # Ctrl+V가 안 먹는 창이 있어 모양이 틀리면 세 번까지 다시 묻는다(값 대신 길이만 보인다)
            foreach ($Try in 1..3) {
                $Typed = Read-Host -AsSecureString "키를 마우스 오른쪽 클릭으로 붙이고 Enter (글자는 보이지 않는다 · 건너뛰려면 그냥 Enter)"
                $Key = (New-Object System.Net.NetworkCredential("", $Typed)).Password.Trim()
                $KeyLength = $Key.Length
                $ShapeOk = $Key -match "^[A-Za-z0-9_-]{20,200}$"
                Write-CohortLog "KEY_INPUT_LENGTH=$KeyLength SHAPE_OK=$ShapeOk"
                if ($ShapeOk -or $KeyLength -eq 0) { break }
                $Key = ""
            }
        }
        if (-not $Key) { continue }
        $Key | ssh -T -o ConnectTimeout=20 $Vm "bash $Remote key" 2>&1 | ForEach-Object { Write-CohortLog ([string]$_) }
        if ($LASTEXITCODE -eq 0) { break }
    }
    $Key = $null
    $PcKey = $null
}

# ① VM: 초대 20건(이미 보낸 것은 건너뛴다). 메일 허용 목록과 튜터 키가 이때 한 번에 앱에 들어간다
ssh -T -o ConnectTimeout=20 $Vm "bash $Remote invite" 2>&1 | ForEach-Object { Write-CohortLog ([string]$_) }
$InviteExit = $LASTEXITCODE
if ($InviteExit -ne 0) { Write-CohortLog "INVITE_EXIT=$InviteExit - 여기서 멈춘다"; exit 1 }

$DriverExit = 1
$TutorLive = $false
$Blocked = 0
try {
    # ② 참여 코드를 파일로만 받는다(cmd /c — PowerShell이 바이트를 다시 쓰지 않게). 거부 이유는 표준 오류로 와서 기록에 남는다
    cmd /c "ssh -T -o ConnectTimeout=20 $Vm bash $Remote codes > `"$Codes`"" 2>&1 | ForEach-Object { Write-CohortLog ([string]$_) }
    $CodesExit = $LASTEXITCODE
    if ($CodesExit -eq 0) {
        # ③ 등록·사전 평가. 만 14세 미만 5명은 막히는지 먼저 재고, 동의 페이지를 연 뒤 60분까지 기다린다
        & $Py -u -m golden.pilot.ai_cohort register --codes $Codes --state-dir $Work --open-consent --wait-minutes 60 2>&1 | ForEach-Object {
            $Text = [string]$_
            Write-CohortLog $Text
            if ($Text -match "blocked_before_consent=(\d+)/") { $Blocked = [int]$Matches[1] }
        }
        $DriverExit = $LASTEXITCODE
    }
}
finally {
    # 성공·실패·Ctrl+C 모두 참여 코드 파일을 지운다(창을 통째로 닫으면 다음 실행의 첫머리가 지운다)
    if (Test-Path $Codes) { Remove-Item -Force $Codes }
}
if ($CodesExit -ne 0) { Write-CohortLog "CODES_EXIT=$CodesExit - 참여 코드를 받지 못했다"; exit 1 }

# ④ 튜터를 한 번 불러 확인하고, 건수와 함께 메일 1통으로 보낸다(세션이 메일함에서 읽는다 — 화면을 붙여 넣지 않아도 된다)
ssh -T -o ConnectTimeout=20 $Vm "bash $Remote report $Blocked $DriverExit" 2>&1 | ForEach-Object {
    Write-CohortLog ([string]$_)
    if ([string]$_ -match "TUTOR_LIVE=True") { $TutorLive = $true }
}
$ReportExit = $LASTEXITCODE
Write-CohortLog "REGISTER_DONE=$(($DriverExit -eq 0) -and ($ReportExit -eq 0)) DRIVER_EXIT=$DriverExit REPORT_EXIT=$ReportExit TUTOR_LIVE=$TutorLive CODES_FILE_LEFT=$(Test-Path $Codes)"
if ($DriverExit -ne 0) { exit $DriverExit }
if ($ReportExit -ne 0) { exit $ReportExit }
# 등록은 됐지만 튜터가 답하지 않으면 예약으로 넘어가지 않는다 — 키가 없으면 같은 블록을 다시 돌릴 때 다시 묻는다(이미 저장된 키가 죽은 경우는 세션이 푼다)
if (-not $TutorLive) { exit 1 }
exit 0
