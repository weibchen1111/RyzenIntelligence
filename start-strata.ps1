param(
    [string]$ModelPath = "$env:USERPROFILE\Documents\Qwen4-35B-A3B-Strata\Qwen4-35B-A3B-Balanced.strata",
    [int]$Port = 8090,
    [string]$Context = "32k",
    [ValidateSet("gpu", "cpu", "on", "off")]
    [string]$Vision = "gpu"
)

# Start Strata Qwen4-35B-A3B server with GPU vision reader (--vision gpu avoids multi-second CPU image encoding)
$env:NO_PROXY = "127.0.0.1,localhost"
$strata = "$env:LOCALAPPDATA\Strata\terminal\current\bin\strata.cmd"
if (-not (Test-Path $strata)) {
    $cmd = Get-Command strata -ErrorAction SilentlyContinue
    if ($cmd) { $strata = $cmd.Source } else { throw "Strata CLI not found. Please install Strata first." }
}

$argsList = @("launch", "--vision", $Vision, "--context", $Context, "--port", "$Port", "--no-api-key", "--yes", "--no-tui", "--restart")
if ($ModelPath -and (Test-Path $ModelPath)) {
    $argsList += @("--model-path", $ModelPath)
} else {
    Write-Host "Local model path not found at '$ModelPath'; using Strata managed model qwen4-35b-a3b Balanced..." -ForegroundColor Yellow
    $argsList += @("--family", "qwen4-35b-a3b", "--model", "Balanced")
}

& $strata @argsList
