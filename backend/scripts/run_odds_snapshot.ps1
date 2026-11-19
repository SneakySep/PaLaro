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

$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$session = (Get-Process -Id $PID).SessionId
"[$(Get-Date -Format o)] starting odds snapshot as $identity (session $session)" |
    Out-File -FilePath $log -Append -Encoding utf8

# The local dev database runs in Docker. Start it if needed, then fail fast
# with a clear log instead of letting SQLAlchemy hang on a closed port.
$dbContainer = "palaro-db"
$docker = Get-Command docker -ErrorAction SilentlyContinue
if (-not $docker) {
    "[$(Get-Date -Format o)] database preflight: docker not found" |
        Out-File -FilePath $log -Append -Encoding utf8
    exit 2
}

$dbRunning = ""
try {
    $dbRunning = (
        & docker inspect --format "{{.State.Running}}" $dbContainer 2>$null |
            Out-String
    ).Trim()
} catch {
    $dbRunning = ""
}
if ($dbRunning -ne "true") {
    "[$(Get-Date -Format o)] starting database container $dbContainer" |
        Out-File -FilePath $log -Append -Encoding utf8
    & docker start $dbContainer *> $null
}

$dbDeadline = (Get-Date).AddSeconds(90)
do {
    Start-Sleep -Seconds 2
    $dbState = (
        & docker inspect --format "{{.State.Running}}" $dbContainer 2>$null |
            Out-String
    ).Trim()
    if ($dbState -ne "true") {
        # Docker Desktop may still be starting; retry the container start.
        & docker start $dbContainer *> $null
    }
    $dbHealth = (
        & docker inspect --format "{{.State.Health.Status}}" $dbContainer 2>$null |
            Out-String
    ).Trim()
} while ($dbHealth -ne "healthy" -and (Get-Date) -lt $dbDeadline)

if ($dbHealth -ne "healthy") {
    "[$(Get-Date -Format o)] database preflight failed: health=$dbHealth" |
        Out-File -FilePath $log -Append -Encoding utf8
    exit 2
}
"[$(Get-Date -Format o)] database preflight: $dbContainer healthy" |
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
