# Daily PaLaro odds snapshot.
# Task Scheduler calls this with no arguments; the defaults match the free-tier
# budget (two events, five credits each, keep 50 credits in reserve).
param(
    [string]$Date = "",
    [int]$Days = 1,
    [int]$MaxEvents = 2,
    [int]$MinCredits = 50
)

$ErrorActionPreference = "Continue"

$backend = Split-Path -Parent $PSScriptRoot
$python = Join-Path $backend ".venv\Scripts\python.exe"
$reportDir = Join-Path $backend "ml\reports\odds_sync"
$report = Join-Path $reportDir "latest.json"
$log = Join-Path $reportDir "scheduler.log"

New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
Set-Location $backend

"[$(Get-Date -Format o)] starting odds snapshot" |
    Out-File -FilePath $log -Append -Encoding utf8

# Keep the stored schedule fresh even when the API process is not running.
# A scoreboard failure is logged but does not block the odds sync.
$scoreboardOutput = & $python -m scripts.sync_scoreboard --days 7 2>&1 |
    ForEach-Object { $_.ToString() }
$scoreboardExit = $LASTEXITCODE
$scoreboardOutput | Out-File -FilePath $log -Append -Encoding utf8

$oddsArgs = @(
    "-m", "scripts.sync_odds",
    "--max-events", $MaxEvents,
    "--min-credits", $MinCredits,
    "--report-json", $report
)
if ($Date) {
    $oddsArgs += @("--date", $Date)
} else {
    $oddsArgs += @("--days", $Days)
}

$oddsOutput = & $python @oddsArgs 2>&1 |
    ForEach-Object { $_.ToString() }
$oddsExit = $LASTEXITCODE
$oddsOutput | Out-File -FilePath $log -Append -Encoding utf8

"[$(Get-Date -Format o)] finished scoreboard=$scoreboardExit odds=$oddsExit" |
    Out-File -FilePath $log -Append -Encoding utf8

exit $oddsExit
