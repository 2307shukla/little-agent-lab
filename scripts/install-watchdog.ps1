<#
.SYNOPSIS
  Install (or remove) the WSL/Docker watchdog as a scheduled task. Run in an
  ADMINISTRATOR PowerShell: repairing a frozen WSL needs to kill wslservice.

  The task runs wsl-watchdog.ps1 as you, with highest privileges:
    - when Windows wakes from standby (Kernel-Power event 507)
    - at logon
    - every 10 minutes
  It only acts when WSL or Docker is actually unhealthy; otherwise it just makes sure the
  app is running. Log: logs\watchdog.log in the project folder.

.EXAMPLE
  .\scripts\install-watchdog.ps1
  .\scripts\install-watchdog.ps1 -Remove
#>
param([switch]$Remove)
$ErrorActionPreference = "Stop"
$TaskName = "LittleAgentLab WSL watchdog"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed '$TaskName'."
    exit 0
}

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this in an administrator PowerShell (Start > PowerShell > Run as administrator)."
}

$script = Join-Path $PSScriptRoot "wsl-watchdog.ps1"
$project = Split-Path -Parent $PSScriptRoot
$user = "$env:USERDOMAIN\$env:USERNAME"

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`"" -WorkingDirectory $project

$atLogon = New-ScheduledTaskTrigger -AtLogOn -User $user
$every10 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 10)
# Wake from Modern Standby: System log, Microsoft-Windows-Kernel-Power, event 507.
$eventClass = Get-CimClass -ClassName MSFT_TaskEventTrigger -Namespace Root/Microsoft/Windows/TaskScheduler
$onWake = New-CimInstance -CimClass $eventClass -ClientOnly
$onWake.Enabled = $true
$onWake.Delay = "PT30S"   # give Windows a moment after waking
$onWake.Subscription = @"
<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[Provider[@Name='Microsoft-Windows-Kernel-Power'] and EventID=507]]</Select></Query></QueryList>
"@

$taskPrincipal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances StopExisting -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($atLogon, $every10, $onWake) -Principal $taskPrincipal `
    -Settings $settings -Description "Repairs a frozen WSL/Docker Desktop (common after Modern Standby) and keeps little-agent-lab running." -Force | Out-Null
Write-Host "Installed '$TaskName': on wake from standby, at logon and every 10 minutes. Log: $project\logs\watchdog.log"
