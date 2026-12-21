# One-click demo: split-screen Notepad + Calculator, compute 3 problems, fill answers, and Ctrl+S save
$ErrorActionPreference = "Stop"
$env:NO_PROXY = "127.0.0.1,localhost"
$env:PYTHONIOENCODING = "utf-8"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Close existing Calculator/Notepad for a clean run
Get-Process -Name "CalculatorApp","Notepad" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 300

# Copy fresh template to math_sheet.txt and open in Notepad
Copy-Item ".\examples\math_sheet.txt" ".\math_sheet.txt" -Force
Start-Process notepad.exe (Resolve-Path ".\math_sheet.txt").Path
Start-Sleep -Seconds 1.5

$sw = [System.Diagnostics.Stopwatch]::StartNew()
.\.venv\Scripts\python.exe cli.py "把当前的记事本窗口分屏到左半屏，打开计算器放到右半屏，用计算器依次算出记事本里三道题（268+157、47*16、903-468）的结果，把三个答案分别填回记事本对应的等号后面，最后按 Ctrl+S 保存。"
$sw.Stop()

Write-Host ("`nDemo wall-clock total: {0:F2} s" -f $sw.Elapsed.TotalSeconds) -ForegroundColor Cyan
Write-Host "=== Saved math_sheet.txt ===" -ForegroundColor Green
[System.IO.File]::ReadAllText((Resolve-Path ".\math_sheet.txt").Path, [System.Text.Encoding]::UTF8)
