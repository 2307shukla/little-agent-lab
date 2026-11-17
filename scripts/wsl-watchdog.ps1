<#
.SYNOPSIS
  Detect and repair a frozen WSL / Docker Desktop, then make sure little-agent-lab is running.

  On this laptop WSL can hang after Windows Modern Standby (sleep with the screen off).
  When it does, even `wsl -l -v` never returns and Docker Desktop cannot start. This
  script does what fixes it by hand:
    1. WSL frozen     -> kill wslservice, wsl --shutdown, restart Docker Desktop
    2. Docker frozen  -> restart Docker Desktop
    3. Docker healthy -> docker compose up -d (start the app if it is not running)

  Killing wslservice needs administrator rights, so install it with install-watchdog.ps1
  (runs on wake from standby, at logon and every 10 minutes). Every check is logged to
  logs\watchdog.log in the project folder.

.EXAMPLE
  .\scripts\wsl-watchdog.ps1 -CheckOnly    # report health, change nothing
#>
param([switch]$CheckOnly)

$ErrorActionPreference = "Continue"
$project = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $project "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$logFile = Join-Path $logDir "watchdog.log"
$stateFile = Join-Path $logDir "watchdog-last-repair.txt"
$MinMinutesBetweenRepairs = 10

function Log([string]$Message) {
    $line = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $Message
    Add-Content -Path $logFile -Value $line -Encoding UTF8
    Write-Host $line
    # Keep the log small.
    if ((Get-Item $logFile).Length -gt 512KB) { Get-Content $logFile -Tail 2000 | Set-Content $logFile -Encoding UTF8 }
}

function Invoke-Native([string]$Exe, [string]$Arguments, [int]$Seconds) {
    # Runs a command as its own process and kills it (and its children) if it takes longer than
    # $Seconds. A frozen docker.exe or wsl.exe can't block the watchdog this way; PowerShell
    # background jobs could (Stop-Job waits for the stuck process forever).
    $outFile = [System.IO.Path]::GetTempFileName()
    try {
        $p = Start-Process -FilePath $Exe -ArgumentList $Arguments -NoNewWindow -PassThru `
            -RedirectStandardOutput $outFile -RedirectStandardError "$outFile.err" -WorkingDirectory $project
        # Without reading Handle now, ExitCode stays empty after WaitForExit(timeout) and every check "fails".
        $null = $p.Handle
        if ($p.WaitForExit($Seconds * 1000)) {
            return @{ done = $true; code = $p.ExitCode; output = (Get-Content $outFile -Raw -ErrorAction SilentlyContinue) }
        }
        cmd /c "taskkill /F /T /PID $($p.Id) >nul 2>&1"
        return @{ done = $false; code = $null; output = $null }
    } catch {
        return @{ done = $false; code = $null; output = $null }
    } finally {
        Remove-Item $outFile, "$outFile.err" -Force -ErrorAction SilentlyContinue
    }
}

function Test-Wsl { (Invoke-Native "wsl.exe" "-l -q" 20).done }

function Test-Docker {
    $r = Invoke-Native "docker" "info --format {{.ServerVersion}}" 30
    return [bool]($r.done -and $r.code -eq 0)
}

function Start-App {
    $r = Invoke-Native "docker" "compose up -d" 180
    if (-not $r.done) { Log "docker compose up -d did not finish within 3 minutes." }
}

function Get-DockerDesktopPath {
    $key = Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "Docker Desktop*" } | Select-Object -First 1
    foreach ($candidate in @((Join-Path ([string]$key.InstallLocation) "Docker Desktop.exe"), "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe")) {
        if ($candidate -and (Test-Path $candidate)) { return $candidate }
    }
    return $null
}

function Restart-DockerDesktop {
    Get-Process "Docker Desktop", "com.docker.backend", "com.docker.build" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep 4
    $exe = Get-DockerDesktopPath
    if (-not $exe) { Log "Docker Desktop not found; cannot restart it."; return }
    # Started through explorer so Docker Desktop runs as the normal user, not elevated.
    Start-Process explorer.exe -ArgumentList "`"$exe`""
    Log "Docker Desktop restarted."
}

function Wait-Docker([int]$Seconds) {
    for ($i = 0; $i -lt $Seconds / 5; $i++) { if (Test-Docker) { return $true }; Start-Sleep 5 }
    return $false
}

$wslOk = Test-Wsl
$dockerOk = if ($wslOk) { Test-Docker } else { $false }

if ($CheckOnly) {
    Log ("Check only: WSL {0}, Docker {1}" -f ($(if ($wslOk) { "ok" } else { "FROZEN" })), ($(if ($dockerOk) { "ok" } else { "not responding" })))
    exit ([int](-not ($wslOk -and $dockerOk)))
}

if ($wslOk -and $dockerOk) {
    # Healthy. Make sure the app is up (cheap if it already is).
    Start-App
    exit 0
}

if ((Test-Path $stateFile) -and ((Get-Date) - (Get-Item $stateFile).LastWriteTime).TotalMinutes -lt $MinMinutesBetweenRepairs) {
    Log "Unhealthy (WSL ok: $wslOk, Docker ok: $dockerOk) but a repair ran less than $MinMinutesBetweenRepairs minutes ago; waiting."
    exit 1
}
Set-Content $stateFile (Get-Date -Format o)

if (-not $wslOk) {
    Log "WSL is frozen (wsl -l timed out). Repairing: kill wslservice, wsl --shutdown."
    Get-Process "Docker Desktop", "com.docker.backend", "com.docker.build" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    $kill = cmd /c "taskkill /F /IM wslservice.exe 2>&1"
    Log "taskkill: $kill"
    if ($kill -match "Access is denied") { Log "Not running as administrator; install with install-watchdog.ps1 so repairs can work." }
    $shutdown = Invoke-Native "wsl.exe" "--shutdown" 60
    Log ("wsl --shutdown: " + $(if ($shutdown.done) { "done" } else { "timed out" }))
    if (-not (Test-Wsl)) { Log "WSL still frozen after repair. Restart Windows to clear it."; exit 2 }
    Log "WSL responds again."
} else {
    Log "WSL ok but Docker is not responding."
}

Restart-DockerDesktop
if (Wait-Docker 240) {
    Log "Docker engine is running. Starting little-agent-lab."
    Start-App
    Log "Repair complete."
    exit 0
}
Log "Docker did not come back within 4 minutes. Restart Windows if this repeats."
exit 3
