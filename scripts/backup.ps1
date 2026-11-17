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
Set-Location (Split-Path -Parent $PSScriptRoot)
& (Join-Path $PSScriptRoot "ensure-env.ps1")   # creates .env and a backup passphrase if needed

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
if ($code -ne 0) { exit $code }

if ($Verify) {
    docker compose --profile restoretest up -d restore-db restore-qdrant
    try {
        $code = Invoke-Tool @("verify")
    } finally {
        docker compose --profile restoretest rm -s -f -v restore-db restore-qdrant | Out-Null
    }
}
exit $code
