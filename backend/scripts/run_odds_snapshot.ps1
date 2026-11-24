# Daily PaLaro odds snapshot.
# Task Scheduler calls this with no arguments; the defaults match the free-tier
# budget (two events, five credits each, keep 50 credits in reserve).
#
# The database can be either:
#   * the local Docker Desktop container (default), or
#   * an external/managed Postgres reachable from DATABASE_URL.
# Docker is only preflighted for a local database, so the same script also
# works on a host where Postgres is not managed by Docker.
param(
    [string]$Date = "",
    [int]$Days = 1,
    [int]$MaxEvents = 2,
    [int]$MinCredits = 50,
    [switch]$SkipDockerPreflight,
    [switch]$StartDockerDesktop
)

$ErrorActionPreference = "Continue"

$backend = Split-Path -Parent $PSScriptRoot
$python = Join-Path $backend ".venv\Scripts\python.exe"
$reportDir = Join-Path $backend "ml\reports\odds_sync"
$report = Join-Path $reportDir "latest.json"
$log = Join-Path $reportDir "scheduler.log"
$envFile = Join-Path $backend ".env"

New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
Set-Location $backend

function Write-Log([string]$Message) {
    "[$(Get-Date -Format o)] $Message" |
        Out-File -FilePath $log -Append -Encoding utf8
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$session = (Get-Process -Id $PID).SessionId
Write-Log "starting odds snapshot as $identity (session $session)"

function Get-EnvValue([string]$Name) {
    if (-not (Test-Path $envFile)) { return $null }
    $line = Get-Content $envFile |
        Where-Object { $_ -match "^\s*$([regex]::Escape($Name))\s*=" } |
        Select-Object -First 1
    if (-not $line) { return $null }
    return (($line -split "=", 2)[1]).Trim().Trim('"').Trim("'")
}

# A non-local DATABASE_URL means an external/managed Postgres, so Docker is not
# part of the dependency chain. This is the normal production path.
$databaseUrl = if ($env:DATABASE_URL) { $env:DATABASE_URL } else { Get-EnvValue "DATABASE_URL" }
$databaseHost = $null
if ($databaseUrl -and $databaseUrl -match "@([^/:]+)") {
    $databaseHost = $Matches[1]
}
$externalDatabase = $false
if ($databaseUrl) {
    if (-not $databaseHost) {
        $externalDatabase = $true
    } elseif ($databaseHost -notin @("localhost", "127.0.0.1", "::1")) {
        $externalDatabase = $true
    }
}
if ($SkipDockerPreflight -or $env:PALARO_SKIP_DOCKER_PREFLIGHT -eq "1" -or $externalDatabase) {
    $loggedHost = if ($databaseHost) { $databaseHost } else { "unparsed" }
    Write-Log "database preflight skipped (database host: $loggedHost)"
} else {
    $dbContainer = "palaro-db"

    function Test-DockerEngine {
        & docker info *> $null
        return $LASTEXITCODE -eq 0
    }

    $docker = Get-Command docker -ErrorAction SilentlyContinue
    if (-not $docker) {
        Write-Log "database preflight: docker not found"
        exit 2
    }

    if (-not (Test-DockerEngine)) {
        Write-Log "docker engine unavailable; checking for Docker Desktop"
        $desktopCandidates = @(
            (Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"),
            (Join-Path ${env:ProgramFiles(x86)} "Docker\Docker\Docker Desktop.exe")
        ) | Where-Object { $_ -and (Test-Path $_) }

        if ($desktopCandidates.Count -gt 0 -and ($StartDockerDesktop -or -not $PSBoundParameters.ContainsKey("StartDockerDesktop"))) {
            Write-Log "starting Docker Desktop"
            Start-Process -FilePath $desktopCandidates[0] | Out-Null
            $engineDeadline = (Get-Date).AddSeconds(180)
            do {
                Start-Sleep -Seconds 5
                if (Test-DockerEngine) { break }
            } while ((Get-Date) -lt $engineDeadline)
        }

        if (-not (Test-DockerEngine)) {
            Write-Log "database preflight failed: docker engine unreachable (start Docker Desktop and sign in once)"
            exit 2
        }
        Write-Log "docker engine ready"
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
        Write-Log "starting database container $dbContainer"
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
        Write-Log "database preflight failed: health=$dbHealth"
        exit 2
    }
    Write-Log "database preflight: $dbContainer healthy"
}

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

Write-Log "finished scoreboard=$scoreboardExit odds=$oddsExit"

exit $oddsExit
