<#
.SYNOPSIS
  Make sure .env exists and has every setting from .env.example, with real secrets.

  - No .env: copy .env.example to .env.
  - Existing .env: never overwritten. Settings that are new in .env.example are appended
    with their default values; your own values are kept.
  - SEARXNG_SECRET and BACKUP_PASSPHRASE are filled with strong random values when empty
    or still the placeholder. A backup passphrase is never generated when backups already
    exist (a new one could not decrypt them), you are warned instead.

  Run automatically by start.ps1 and backup.ps1; safe to run any time.
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$examplePath = Join-Path $root ".env.example"
$envPath = Join-Path $root ".env"
$utf8NoBom = New-Object System.Text.UTF8Encoding $false   # docker compose expects no BOM

function New-Secret([int]$Bytes) {
    $buffer = New-Object byte[] $Bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    return -join ($buffer | ForEach-Object { $_.ToString("x2") })
}

if (-not (Test-Path $examplePath)) { throw ".env.example is missing from $root" }

$created = $false
if (-not (Test-Path $envPath)) {
    Copy-Item $examplePath $envPath
    $created = $true
    Write-Host "Created .env from .env.example"
}

$lines = [System.Collections.Generic.List[string]]([System.IO.File]::ReadAllLines($envPath, $utf8NoBom))
$present = @{}
foreach ($line in $lines) { if ($line -match '^\s*([A-Za-z0-9_]+)\s*=') { $present[$Matches[1]] = $true } }

# Settings added to .env.example since this .env was made.
$added = @()
foreach ($line in [System.IO.File]::ReadAllLines($examplePath, $utf8NoBom)) {
    if ($line -match '^\s*([A-Za-z0-9_]+)\s*=' -and -not $present.ContainsKey($Matches[1])) {
        $lines.Add($line)
        $present[$Matches[1]] = $true
        $added += $Matches[1]
    }
}
if ($added.Count -and -not $created) { Write-Host ("Added new settings to .env: " + ($added -join ", ")) }

# Secrets that must not stay empty or at the placeholder.
$placeholders = @("", "change-me-to-a-long-random-string")
$backupsExist = Test-Path (Join-Path $root "backups\repo.json")
$generated = @()
for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -notmatch '^\s*(SEARXNG_SECRET|BACKUP_PASSPHRASE)\s*=(.*)$') { continue }
    $key = $Matches[1]
    $value = $Matches[2].Trim().Trim('"')
    if ($placeholders -notcontains $value) { continue }
    if ($key -eq "BACKUP_PASSPHRASE" -and $backupsExist) {
        Write-Warning "BACKUP_PASSPHRASE is empty but backups already exist. Put your saved passphrase back in .env; a new one could not decrypt them."
        continue
    }
    $lines[$i] = "$key=" + (New-Secret 24)
    $generated += $key
}

[System.IO.File]::WriteAllLines($envPath, $lines, $utf8NoBom)

if ($generated -contains "BACKUP_PASSPHRASE") {
    Write-Host ""
    Write-Host "A new BACKUP_PASSPHRASE was generated in .env." -ForegroundColor Yellow
    Write-Host "Copy it from .env into your password manager now: without it your backups cannot be decrypted." -ForegroundColor Yellow
    Write-Host ""
}
if ($generated -contains "SEARXNG_SECRET") { Write-Host "Generated SEARXNG_SECRET in .env." }
