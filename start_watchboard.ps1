# PowerShell 5.1 Launcher for A/HK/US Quant Research Watchboard v2
param(
    [switch]$Serve,
    [switch]$Snapshot,
    [switch]$NoCache,
    [switch]$RedactPortfolio,
    [switch]$Package,
    [switch]$Mock,
    [switch]$NoBrowser,
    [int]$Port = 0
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$env:PYTHONUTF8 = "1"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$pyArgs = @("watchboard.py")
if ($Package) {
    $pyArgs += "--package"
} elseif ($Serve -or (-not $Snapshot)) {
    $pyArgs += "--serve"
}
if ($NoCache) { $pyArgs += "--no-cache" }
if ($RedactPortfolio) { $pyArgs += "--redact-portfolio" }
if ($Mock) { $pyArgs += "--mock" }
if ($NoBrowser) { $pyArgs += "--no-browser" }
if ($Port -gt 0) { $pyArgs += @("--port", "$Port") }

Write-Host "[Watchboard v2] Running: python $($pyArgs -join ' ')" -ForegroundColor Cyan
& python @pyArgs
exit $LASTEXITCODE
