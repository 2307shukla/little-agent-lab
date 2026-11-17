<#
.SYNOPSIS
  Back up, verify, list or restore little-agent-lab (database, vectors and uploaded files).

.EXAMPLE
  .\scripts\backup.ps1               # encrypted, incremental backup + 30-day pruning
  .\scripts\backup.ps1 -Verify       # backup, then restore it into throwaway containers and check it
  .\scripts\backup.ps1 -List         # list snapshots
  .\scripts\backup.ps1 -Restore 20261117-020000   # restore a snapshot (asks first)

  Backups are written to .\backups (ignored by git). BACKUP_PASSPHRASE must be set in .env.
#>
param(
    [switch]$Verify,
    [switch]$List,
    [string]$Restore
)
$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
Set-Location $project
& (Join-Path $PSScriptRoot "ensure-env.ps1")   # creates .env and a backup passphrase if needed
New-Item -ItemType Directory -Force (Join-Path $project "backups") | Out-Null
# Full record of each run (the nightly task has no visible window).
Start-Transcript -Path (Join-Path $project "backups\last-run.log") -Force | Out-Null
# Docker reports normal progress on stderr; rely on exit codes instead of stopping on it.
$ErrorActionPreference = "Continue"

function Write-Failure([string]$Action, [string]$Message) {
    # The backup tool logs its own runs; this covers failures before it can start, so a
    # broken Docker never looks like "nothing happened" in the app's status bar.
    $entry = [ordered]@{ time = (Get-Date).ToUniversalTime().ToString("o"); action = $Action; status = "failed"; error = $Message }
    Add-Content -Path (Join-Path $project "backups\log.jsonl") -Value ($entry | ConvertTo-Json -Compress) -Encoding UTF8
    Write-Host "$Action failed: $Message" -ForegroundColor Red
    $webhook = (Get-Content (Join-Path $project ".env") | Where-Object { $_ -match '^ALERT_WEBHOOK_URL=(.+)$' } | ForEach-Object { $Matches[1].Trim() }) | Select-Object -First 1
    if ($webhook) {
        try { Invoke-RestMethod -Method Post -Uri $webhook -ContentType "application/json" -Body (@{ text = ":rotating_light: little-agent-lab $Action FAILED: $Message" } | ConvertTo-Json) | Out-Null } catch { }
    }
}

function Test-Docker {
    $job = Start-Job { docker info --format '{{.ServerVersion}}' 2>$null; $LASTEXITCODE }
    $done = Wait-Job $job -Timeout 30
    $output = if ($done) { Receive-Job $job } else { $null }
    Remove-Job $job -Force
    return [bool]($done -and $output -and $output[-1] -eq 0)
}

if (-not (Test-Docker)) {
    Write-Failure "backup" "Docker is not responding. Start Docker Desktop (if it hangs: in an admin PowerShell run 'taskkill /F /IM wslservice.exe' then 'wsl --shutdown'), then run scripts\backup.ps1 again."
    Stop-Transcript | Out-Null
    exit 2
}

function Invoke-Tool([string[]]$ToolArgs) {
    # Send the tool's output to the console, not into the return value: in PowerShell a
    # function returns everything it outputs, which would make $code an array.
    docker compose --profile tools run --rm --build backup @ToolArgs | Out-Host
    return [int]$LASTEXITCODE
}

if ($List) { exit (Invoke-Tool @("list")) }

if ($Restore) {
    Write-Host "Restoring snapshot $Restore REPLACES the current database, search index and files." -ForegroundColor Yellow
    $answer = Read-Host "Type RESTORE to continue"
    if ($answer -ne "RESTORE") { Write-Host "Cancelled."; exit 1 }
    docker compose stop api worker
    try {
        $code = Invoke-Tool @("restore", $Restore, "--yes")
        if ($code -eq 0) {
            # Cached answers may refer to the replaced data.
            docker compose exec -T redis redis-cli -n 2 FLUSHDB | Out-Null
        }
    } finally {
        docker compose start api worker
    }
    exit $code
}

$code = Invoke-Tool @("backup")
if ($code -eq 0 -and $Verify) {
    docker compose --profile restoretest up -d restore-db restore-qdrant
    try {
        $code = Invoke-Tool @("verify")
    } finally {
        docker compose --profile restoretest rm -s -f -v restore-db restore-qdrant | Out-Null
    }
}
Stop-Transcript | Out-Null
exit $code
