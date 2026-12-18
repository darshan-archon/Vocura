# Resolve only the explicitly dedicated hybrid key. Never echo Compose output
# or let the test implicitly use a general billing key.
param([switch]$ConfirmedFreeOnly, [string]$Python = "python")
$ErrorActionPreference = "Stop"
Push-Location (Join-Path $PSScriptRoot "..")
$previous = $env:VOCURA_FREE_STT_KEY
try {
    $config = docker compose config --format json | ConvertFrom-Json
    if ($LASTEXITCODE) { throw "Unable to resolve Compose environment" }
    $key = $config.services.voice.environment.VOCURA_FREE_STT_KEY
    if (!$key -or $key -match '[\s$%{}]') { throw "Missing or unresolved dedicated free speech credential" }
    if ($ConfirmedFreeOnly) {
        $env:VOCURA_FREE_STT_KEY = $key
        & $Python -B tests/check_sarvam_auth.py --confirmed-free-only
        if ($LASTEXITCODE) { throw "Sarvam probe failed" }
    } else {
        Write-Output "Dedicated key resolved. No provider request made."
    }
} finally {
    $env:VOCURA_FREE_STT_KEY = $previous
    Pop-Location
}
