<#
.SYNOPSIS
  Retake the README screenshots (docs\screenshots\light.png, dark.png, phone.png) with a
  headless Microsoft Edge. The app must be running at http://localhost:3000; the screenshots
  show whatever chat opens first, so open the chat you want to show before running this.
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $edge) { throw "Microsoft Edge was not found." }
$node = (Get-Command node -ErrorAction SilentlyContinue).Source
if (-not $node) { $node = "$env:ProgramFiles\nodejs\node.exe" }
$profile = Join-Path $env:TEMP "lal-screenshots-$PID"
$port = 9334
$browser = Start-Process -FilePath $edge -PassThru -WindowStyle Hidden -ArgumentList @(
    "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
    "--remote-debugging-port=$port", "--user-data-dir=$profile", "about:blank")
try {
    Start-Sleep -Seconds 4
    & $node (Join-Path $PSScriptRoot "screenshots.mjs") $port (Join-Path $root "docs\screenshots")
    if ($LASTEXITCODE -ne 0) { throw "Taking the screenshots failed." }
} finally {
    # Edge starts helper processes; stop every process that uses this throwaway profile.
    Get-CimInstance Win32_Process -Filter "Name = 'msedge.exe'" | Where-Object { $_.CommandLine -like "*$profile*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 1
    Remove-Item -Recurse -Force $profile -ErrorAction SilentlyContinue
}
