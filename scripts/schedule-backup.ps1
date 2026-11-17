<#
.SYNOPSIS
  Create (or remove) a Windows scheduled task that backs up little-agent-lab every night
  and verifies the backup by restoring it into throwaway containers.

.EXAMPLE
  .\scripts\schedule-backup.ps1               # every day at 02:00
  .\scripts\schedule-backup.ps1 -At 23:30
  .\scripts\schedule-backup.ps1 -Remove

  Docker Desktop must be running at that time. If the PC is off or asleep, the task runs
  as soon as possible afterwards. Results appear in .\backups\log.jsonl and in the app.
#>
param(
    [string]$At = "02:00",
    [switch]$Remove
)
$ErrorActionPreference = "Stop"
$TaskName = "LittleAgentLab nightly backup"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed scheduled task '$TaskName'."
    exit 0
}

$script = Join-Path $PSScriptRoot "backup.ps1"
$project = Split-Path -Parent $PSScriptRoot
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`" -Verify" `
    -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Description "Encrypted, incremental backup of little-agent-lab with an automated restore test." -Force | Out-Null
Write-Host "Scheduled '$TaskName' every day at $At (runs as $env:USERNAME, only while you are signed in)."
