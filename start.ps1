# Usage: .\start.ps1          start the app (voice off, uses less memory)
#        .\start.ps1 -Voice   also start local speech-to-text and text-to-speech (~1.6 GB more RAM)
param([switch]$Voice)

$ErrorActionPreference = "Stop"

# .env must exist and contain every setting from .env.example (never overwrites your values).
& (Join-Path $PSScriptRoot "scripts\ensure-env.ps1")

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    throw "Ollama is not installed or not on PATH. Install Ollama, then run this script again."
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker is not installed or not on PATH. Start Docker Desktop, then run this script again."
}

function Get-OllamaTags {
    try { return Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -TimeoutSec 3 }
    catch { return $null }
}

$tags = Get-OllamaTags
if (-not $tags) {
    Write-Host "Starting the local Ollama server..."
    $env:OLLAMA_HOST = "0.0.0.0:11434"
    # Faster on CPU: flash attention and a half-size (8-bit) context cache.
    $env:OLLAMA_FLASH_ATTENTION = "1"
    $env:OLLAMA_KV_CACHE_TYPE = "q8_0"
    Start-Process -FilePath (Get-Command ollama).Source -ArgumentList "serve" -WindowStyle Hidden
    for ($attempt = 0; $attempt -lt 30 -and -not $tags; $attempt++) {
        Start-Sleep -Seconds 2
        $tags = Get-OllamaTags
    }
    Remove-Item Env:\OLLAMA_HOST -ErrorAction SilentlyContinue
}
if (-not $tags) { throw "Ollama did not start. Open Ollama and run this script again." }

$installedModels = @($tags.models | ForEach-Object { $_.name })
foreach ($model in @("llama3.1:8b", "llama3.2:3b", "nomic-embed-text:latest", "qwen2.5vl:3b")) {
    if ($installedModels -notcontains $model) {
        Write-Host "Downloading Ollama model $model..."
        ollama pull $model
        if ($LASTEXITCODE -ne 0) { throw "Could not download $model." }
    }
}

Write-Host "Building and starting the app, database, queue, worker, and vector store..."
if ($Voice) { docker compose --profile voice up --build -d } else { docker compose up --build -d }
if ($LASTEXITCODE -ne 0) { throw "Docker Compose could not start the project." }

Write-Host "Waiting for the web app..."
$ready = $false
for ($attempt = 0; $attempt -lt 60 -and -not $ready; $attempt++) {
    Start-Sleep -Seconds 2
    try {
        $null = Invoke-WebRequest -Uri "http://localhost:3000" -TimeoutSec 3
        $ready = $true
    } catch { }
}
if (-not $ready) { throw "The containers started, but the web app did not respond. Run: docker compose logs --tail=100" }

Start-Process "http://localhost:3000"
Write-Host "Little Agent Lab is ready at http://localhost:3000"
Write-Host "Upload a PDF, wait for its summary, then ask a question in the document panel."
