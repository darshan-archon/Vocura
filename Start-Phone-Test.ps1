<# Opens Vocura on a temporary public link for a phone. Free services only, made-up patients only.

    .\Start-Phone-Test.ps1                                         start, and print the link
    .\Start-Phone-Test.ps1 -GpuLink https://....trycloudflare.com  the same, with the model on Kaggle
    .\Start-Phone-Test.ps1 -Stop                                   close the link and go back to local only
    .\Start-Phone-Test.ps1 -SiteOnly                               the link without phone audio (no LiveKit keys needed)
#>
[CmdletBinding()]
param([string]$GpuLink, [switch]$Stop, [switch]$SiteOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Get-Command docker -ErrorAction SilentlyContinue)) { $env:Path += ";$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin" }
function Invoke-Docker { & docker @args; if ($LASTEXITCODE) { throw 'Docker reported a problem. Is Docker Desktop running?' } }

# The Exotel number, when it is running, has to join the same call server as the voice service.
function Move-Exotel($Server) {
    if (!(docker ps -q --filter 'name=^vocura-exotel-1$')) { return }
    $env:EXOTEL_LIVEKIT_URL = $Server
    Invoke-Docker compose --env-file .env -f compose.yaml -f compose.override.yaml -f compose.exotel.yaml up -d --no-deps --wait exotel
}

$base = @('compose', '--env-file', '.env', '--env-file', '.env.groq.local')
$files = @('-f', 'compose.yaml', '-f', 'compose.override.yaml', '-f', 'compose.groq-demo.yaml', '-f', 'compose.demo-no-sms.yaml')
foreach ($name in 'VOCURA_GPU_URL', 'VOCURA_SYNTHETIC_GPU', 'VOCURA_GPU_TOKEN') { Remove-Item "env:$name" -ErrorAction SilentlyContinue }
if ($Stop) {
    Invoke-Docker @base @files -f compose.phone-test.yaml rm -sf tunnel web-public
    Invoke-Docker @base @files up -d --no-deps --wait api voice
    Move-Exotel 'ws://livekit:7880'
    Write-Output 'The public link is closed. Vocura runs on this computer only: http://127.0.0.1:5173'
    return
}
$keys = Test-Path -LiteralPath .env.phone.local
if (!$keys -and !$SiteOnly) { throw 'Run .\Save-PhoneKeys.ps1 first: a phone cannot be heard without the LiveKit keys.' }
if ($keys) { $base += @('--env-file', '.env.phone.local') }
if (!$SiteOnly) { $files += @('-f', 'compose.livekit-cloud.yaml') }
if ($GpuLink) {
    $GpuLink = $GpuLink.Trim().TrimEnd('/')
    if (!$keys -or $GpuLink -cnotmatch '^https://[a-z0-9-]+\.trycloudflare\.com$') { throw 'Paste the whole link that the Kaggle notebook printed.' }
    $env:VOCURA_GPU_URL = $GpuLink
    $env:VOCURA_SYNTHETIC_GPU = '1'
} else { $env:VOCURA_SYNTHETIC_GPU = '0' }
$files += @('-f', 'compose.phone-test.yaml')
Invoke-Docker @base @files up -d --no-deps --build --wait api voice web-public
Move-Exotel ((Invoke-Docker exec vocura-voice-1 printenv LIVEKIT_URL).Trim())
Invoke-Docker @base @files up -d --no-deps --force-recreate tunnel
$link = $null
for ($i = 0; $i -lt 40 -and !$link; $i++) {
    Start-Sleep -Seconds 1
    $log = cmd /c "docker logs vocura-tunnel-1 2>&1" | Out-String
    if ($log -match 'https://[a-z0-9-]+\.trycloudflare\.com') { $link = $Matches[0] }
}
if (!$link) { throw 'Cloudflare gave no link. Check the internet connection and run this again.' }
for ($i = 0; $i -lt 30; $i++) {
    try { if ((Invoke-RestMethod "$link/api/health" -TimeoutSec 5).ok) { break } } catch { }
    Start-Sleep -Seconds 2
}
if ($i -eq 30) { Write-Warning 'This computer cannot open the link yet. Try it on the phone (mobile data) in a minute.' }
if ($GpuLink) { Write-Output ('Kaggle model: ' + (Invoke-Docker exec vocura-api-1 python -c 'import model_gate; print(model_gate.remote_status())')) }
Write-Output "Open this on your phone: $link"
Write-Output 'Anyone with the link can use the patient page. Close it when you finish: .\Start-Phone-Test.ps1 -Stop'
