# AI 운영 보조 야간 배치(S82) — Kiki 머신(Phaiakes9) 작업 스케줄러가 매일 05:30에 부른다.
#
# 순서: ①VM에서 마스킹된 끊김 발화 JSON을 받는다(읽기 전용 키 · 강제 명령 = ops_pull.sh ·
#         허용 목록 dropoffs·utterances 둘뿐)
#       ②로컬 Ollama로 세 줄을 만든다(python -m golden.pilot.ops.ai_assist · 클라우드 모델 없음)
#       ③세 줄 JSON만 VM 받는 곳에 올린다(올리기 전용 키 · 강제 명령 = assist_inbox.sh뿐)
#       ④같은 읽기 전용 키로 마스킹된 학생 글(utterances)을 받아 Laya 섀도 레코드를 남긴다
#         (python -m golden.pilot.ops.laya_batch · PILOT_LAYA_SHADOW_URL·_API_KEY 사용자 환경변수 ·
#          결과는 $HOME\whymath-pilot-assist\laya\laya_<날짜>.jsonl · 원문·ID 없음)
#         ④가 실패해도 ①~③(07:00 리포트)에는 영향이 없다 — 종료 코드는 ③을 따른다.
# VM의 07:00 리포트가 그 세 줄을 끝에 붙인다. 이 배치가 돌지 않은 날은 리포트에 "입력 없음"(장애 아님).
# 파이썬 코드는 작업 폴더 WhyMath-ops(main 고정 · 런북 블록 B)에서 읽는다 — 공유 작업 사본의 브랜치와 무관.
# 키는 -i 하나만 쓴다(IdentitiesOnly — 에이전트·기본 키가 먼저 맞으면 강제 명령이 걸리지 않는다).
# ssh 출력·입력은 cmd /c로 파일에 직접 잇는다(PowerShell 파이프가 바이트를 cp949로 다시 쓰지 않게).
# 기록: $HOME\whymath-pilot-assist\batch.log (단계별 종료 코드 · 발화 원문은 쓰지 않는다)

$ErrorActionPreference = "Continue"
$Main = "C:\Users\kiki\Desktop\__AI\WhyMath"
$Ops = "C:\Users\kiki\Desktop\__AI\WhyMath-ops"
$Py = "$Main\src\backend\.venv\Scripts\python.exe"
$Work = Join-Path $HOME "whymath-pilot-assist"
$PullKey = Join-Path $HOME ".ssh\whymath_ops_pull"
$PushKey = Join-Path $HOME ".ssh\whymath_ops_push"
$Vm = [Environment]::GetEnvironmentVariable("PILOT_VM", "User")
$Stamp = Get-Date -Format "yyyy-MM-dd"
$Drop = Join-Path $Work "drop_$Stamp.json"
$Utt = Join-Path $Work "utt_$Stamp.json"
$LayaDir = Join-Path $Work "laya"
$Out = Join-Path $Work "assist_$Stamp.json"
$Log = Join-Path $Work "batch.log"
New-Item -ItemType Directory -Force -Path $Work | Out-Null

function Write-BatchLog([string]$Line) {
    $Now = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $Log -Value "$Now $Line" -Encoding UTF8
}

if (-not $Vm) { Write-BatchLog "FAIL PILOT_VM 사용자 환경변수 없음(S78 런북 A블록)"; exit 2 }

# ① 받기 — 원격 명령 이름은 VM의 ops_pull.sh 허용 목록과 정확히 같아야 한다
cmd /c "ssh -i `"$PullKey`" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 $Vm dropoffs > `"$Drop`""
$PullExit = $LASTEXITCODE
$DropBytes = 0
if (Test-Path $Drop) { $DropBytes = (Get-Item $Drop).Length }
Write-BatchLog "PULL_EXIT=$PullExit DROP_BYTES=$DropBytes"
if ($PullExit -ne 0 -or $DropBytes -eq 0) { exit 1 }

# ② 로컬 Ollama 분류(가짜 모드를 끈다 — 이 창에 남은 값이 있어도 실제로 분류한다)
$env:GOLDEN_FAKE_LLM = $null
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
Set-Location "$Ops\src\backend"
& $Py -m golden.pilot.ops.ai_assist --in $Drop --out $Out | Out-Null
$AssistExit = $LASTEXITCODE
Write-BatchLog "ASSIST_EXIT=$AssistExit OUT_EXISTS=$(Test-Path $Out)"
if ($AssistExit -ne 0 -or -not (Test-Path $Out)) { exit 1 }

# ③ 올리기 — 세 줄 JSON만(발화 원문 없음)
cmd /c "ssh -i `"$PushKey`" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 $Vm < `"$Out`""
$PushExit = $LASTEXITCODE
Write-BatchLog "PUSH_EXIT=$PushExit"
# 받은 발화 파일은 올린 뒤 지운다(마스킹본이라도 Kiki 머신에 쌓아 두지 않는다)
if ($PushExit -eq 0) { Remove-Item -Force $Drop }

# ④ Laya 섀도 — 마스킹된 학생 글만 받는다(VM이 가린 뒤 내보낸다)
cmd /c "ssh -i `"$PullKey`" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 $Vm utterances > `"$Utt`""
$UttExit = $LASTEXITCODE
$UttBytes = 0
if (Test-Path $Utt) { $UttBytes = (Get-Item $Utt).Length }
$env:PILOT_LAYA_SHADOW_URL = [Environment]::GetEnvironmentVariable("PILOT_LAYA_SHADOW_URL", "User")
$env:PILOT_LAYA_SHADOW_API_KEY = [Environment]::GetEnvironmentVariable("PILOT_LAYA_SHADOW_API_KEY", "User")
$LayaExit = -1
$LayaSummary = ""
if ($UttExit -eq 0 -and $UttBytes -gt 0) { $LayaSummary = & $Py -m golden.pilot.ops.laya_batch --in $Utt --out-dir $LayaDir; $LayaExit = $LASTEXITCODE }
# 요약에는 상태별 건수만 있다(원문 없음)
Write-BatchLog "UTT_EXIT=$UttExit UTT_BYTES=$UttBytes LAYA_EXIT=$LayaExit LAYA_SUMMARY=$LayaSummary"
if (Test-Path $Utt) { Remove-Item -Force $Utt }
exit $PushExit
