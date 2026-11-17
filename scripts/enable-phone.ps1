<#
.SYNOPSIS
  Use Little Agent Lab from your phone on the same Wi-Fi, through an HTTPS gateway with a login.

  What it does:
    - fills the phone settings in .env: your PC's Wi-Fi address (LAN_HOST), a login user
      (LAN_USER, default "lab") and a random password (LAN_PASSWORD) unless you set one;
    - stores only a bcrypt hash of the password for the gateway (LAN_PASSWORD_HASH);
    - starts the gateway (Caddy) at https://<your PC's address>:8443;
    - saves the gateway's root certificate to certs\little-agent-lab-root.crt so you can
      install it on the phone (then the browser shows no certificate warning).

  The password is never printed: open .env and read LAN_PASSWORD. To change it, edit
  LAN_PASSWORD in .env and run this script again.

  Windows Firewall must allow port 8443 on private networks. This script does not change
  firewall settings; it prints the command to run in an administrator PowerShell.

.EXAMPLE
  .\scripts\enable-phone.ps1             set up (or update) and start the gateway
  .\scripts\enable-phone.ps1 -LocalOnly  start it reachable from this PC only (for testing)
  .\scripts\enable-phone.ps1 -Disable    stop the gateway; the app is local-only again
#>
param([switch]$Disable, [switch]$LocalOnly)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $root ".env"
$utf8NoBom = New-Object System.Text.UTF8Encoding $false
$caddyImage = "caddy:2.10-alpine"
Set-Location $root

if ($Disable) {
    docker compose --profile phone rm --stop --force gateway | Out-Host
    Write-Host "Phone access is off. The app is only reachable from this PC (http://localhost:3000)."
    exit 0
}

& (Join-Path $PSScriptRoot "ensure-env.ps1")

$lines = [System.Collections.Generic.List[string]]([System.IO.File]::ReadAllLines($envPath, $utf8NoBom))
function Get-Setting([string]$Key) {
    foreach ($line in $lines) {
        if ($line -match "^\s*$Key\s*=(.*)$") { return $Matches[1].Trim().Trim("'").Trim('"') }
    }
    return ""
}
function Set-Setting([string]$Key, [string]$Value) {
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^\s*$Key\s*=") { $lines[$i] = "$Key=$Value"; return }
    }
    $lines.Add("$Key=$Value")
}

# The PC's address on the home network: the interface that holds the default route.
function Get-LanAddress {
    $route = Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue |
        Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
    if (-not $route) { return $null }
    $ip = Get-NetIPAddress -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1
    return $ip.IPAddress
}

if ($LocalOnly) {
    $lanHost = "localhost"; $bind = "127.0.0.1"
} else {
    $lanHost = Get-LanAddress
    if (-not $lanHost) { throw "Could not find this PC's Wi-Fi address. Connect to your network and try again." }
    $bind = "0.0.0.0"
}
Set-Setting "LAN_HOST" $lanHost
Set-Setting "LAN_BIND" $bind
if (-not (Get-Setting "LAN_USER")) { Set-Setting "LAN_USER" "lab" }

$password = Get-Setting "LAN_PASSWORD"
if (-not $password) {
    # 18 characters from an alphabet without look-alikes (no 0/O, 1/l/I): easy to type on a phone.
    $alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789".ToCharArray()
    $bytes = New-Object byte[] 18
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $password = -join ($bytes | ForEach-Object { $alphabet[$_ % $alphabet.Length] })
    Set-Setting "LAN_PASSWORD" $password
    $newPassword = $true
}
if ($password.Length -lt 12) { throw "LAN_PASSWORD in .env is shorter than 12 characters. Choose a longer one." }

# bcrypt hash for Caddy. The password goes to the container as an environment variable,
# not on this PC's command line. Single quotes stop Compose expanding the $ signs.
$env:LAL_PW = $password
$hash = (docker run --rm -e LAL_PW $caddyImage sh -c 'caddy hash-password --plaintext "$LAL_PW"').Trim()
Remove-Item Env:\LAL_PW
if ($LASTEXITCODE -ne 0 -or $hash -notmatch '^\$2[aby]\$') { throw "Could not create the password hash with Caddy." }
Set-Setting "LAN_PASSWORD_HASH" "'$hash'"
# Key that signs the login cookie (kept across runs so you stay signed in).
if ((Get-Setting "AUTH_SECRET").Length -lt 32) {
    $secretBytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($secretBytes)
    Set-Setting "AUTH_SECRET" (-join ($secretBytes | ForEach-Object { $_.ToString("x2") }))
}
[System.IO.File]::WriteAllLines($envPath, $lines, $utf8NoBom)

# The API checks the login, so it needs the new settings too.
docker compose --profile phone up -d api gateway | Out-Host
docker compose --profile phone up -d --force-recreate gateway | Out-Host
if ($LASTEXITCODE -ne 0) { throw "The gateway did not start. Run: docker compose --profile phone logs gateway" }

# Export the root certificate once Caddy has created it.
$certDir = Join-Path $root "certs"
New-Item -ItemType Directory -Force $certDir | Out-Null
$certPath = Join-Path $certDir "little-agent-lab-root.crt"
$ErrorActionPreference = "Continue"   # docker writes progress to stderr; PowerShell 5.1 would treat it as an error
for ($i = 0; $i -lt 15; $i++) {
    docker compose --profile phone cp gateway:/data/caddy/pki/authorities/local/root.crt $certPath 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0 -and (Test-Path $certPath)) { break }
    Start-Sleep -Seconds 1
}
$ErrorActionPreference = "Stop"

$url = "https://${lanHost}:8443"
Write-Host ""
Write-Host "Phone access is on: $url" -ForegroundColor Green
Write-Host "  Sign in on the login page: user '$(Get-Setting 'LAN_USER')', password = LAN_PASSWORD in .env$(if ($newPassword) { ' (newly generated)' })"
if (Test-Path $certPath) { Write-Host "  Certificate: $certPath (install on the phone to remove the warning)" }
if (-not $LocalOnly) {
    $rule = Get-NetFirewallRule -DisplayName "Little Agent Lab (phone)" -ErrorAction SilentlyContinue
    if (-not $rule) {
        Write-Host ""
        Write-Host "One more step, in an ADMINISTRATOR PowerShell (allows port 8443 on private networks only):" -ForegroundColor Yellow
        Write-Host '  New-NetFirewallRule -DisplayName "Little Agent Lab (phone)" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Private'
        Write-Host "  Your Wi-Fi must be set to a Private network (Settings > Network & internet > Wi-Fi > your network)."
    }
}
Write-Host "Turn it off any time: .\scripts\enable-phone.ps1 -Disable"
