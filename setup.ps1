# One-click Windows environment setup for RyzenIntelligence (Skydive-Qwen4)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($uv) {
    Write-Host "[1/2] Creating .venv with uv..." -ForegroundColor Cyan
    & $uv.Source venv .venv --python 3.12
    Write-Host "[2/2] Installing dependencies..." -ForegroundColor Cyan
    & $uv.Source pip install --python .\.venv\Scripts\python.exe -r requirements.txt
} else {
    Write-Host "[1/2] Creating .venv with python..." -ForegroundColor Cyan
    python -m venv .venv
    Write-Host "[2/2] Installing dependencies..." -ForegroundColor Cyan
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
}

Write-Host "`nSetup complete! Next steps:" -ForegroundColor Green
Write-Host "  1. Start Strata:  powershell -ExecutionPolicy Bypass -File .\start-strata.ps1"
Write-Host "  2. Run CLI test:  .\.venv\Scripts\python.exe cli.py `"打开计算器算 47*16`" --dry-run"
Write-Host "  3. Launch Bar:    .\run-bar.bat"
