param(
    [switch]$AutoStart,
    [switch]$NoOpen
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

if ($AutoStart) {
    # 부팅 직후 Wi-Fi/네트워크 연결 대기 (최대 60초)
    for ($i = 0; $i -lt 12; $i++) {
        try {
            $ok = Test-NetConnection -ComputerName "news.google.com" -Port 443 -InformationLevel Quiet -WarningAction SilentlyContinue
            if ($ok) { break }
        } catch {}
        Start-Sleep -Seconds 5
    }
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  [KLEI] 韩国教育新闻每日简报 (简体中文版)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

function Find-Python {
    $candidates = @("py -3", "python", "python3")
    foreach ($cmd in $candidates) {
        try {
            $parts = $cmd.Split(" ")
            $exe = $parts[0]
            $pArgs = if ($parts.Length -gt 1) { $parts[1..($parts.Length-1)] } else { @() }
            $ver = & $exe @pArgs -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $ver -match "^\d+\.\d+$") {
                $major, $minor = $ver.Split(".") | ForEach-Object { [int]$_ }
                if ($major -ge 3 -and $minor -ge 8) {
                    return @{ Exe = $exe; Args = $pArgs; Version = $ver }
                }
            }
        } catch {}
    }
    return $null
}

$pyInfo = Find-Python
if (-not $pyInfo) {
    Write-Host "[1/4] Python 3.8 이상 미설치 -> winget으로 Python 3.12 자동 설치 시도..." -ForegroundColor Yellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
        $pyInfo = Find-Python
    }
}

if (-not $pyInfo) {
    Write-Host "[오류] Python 자동 설치 실패. https://www.python.org/downloads/windows/ 에서 설치 후 다시 실행하세요." -ForegroundColor Red
    if (-not $AutoStart) { Read-Host "엔터 키를 누르면 종료합니다" }
    exit 1
}

$VenvPython = Join-Path $ScriptDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[2/4] 전용 가상환경(.venv) 생성 중..." -ForegroundColor Yellow
    & $pyInfo.Exe @($pyInfo.Args) -m venv ".venv"
}

$StampFile = Join-Path $ScriptDir ".venv\.installed_ok"
if (-not (Test-Path $StampFile)) {
    Write-Host "[3/4] pip 최신화 및 필수 패키지 설치 중..." -ForegroundColor Yellow
    try {
        & $VenvPython -m pip install --upgrade pip --quiet
        if (Test-Path (Join-Path $ScriptDir "requirements.txt")) {
            & $VenvPython -m pip install -r "requirements.txt" --quiet
        }
        Set-Content -Path $StampFile -Value (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    } catch {}
}

Write-Host "[4/4] 오늘의 교육 뉴스 수집 및 모바일 동기화 실행 중..." -ForegroundColor Cyan
$pyArgs = @("daily_edu_briefing_zh.py")
if ($NoOpen) { $pyArgs += "--no-open" }

& $VenvPython @pyArgs
