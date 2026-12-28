<# Lets the Exotel number reach Vocura on this computer through a temporary address. Made-up patients only.

    .\Start-Exotel-Test.ps1         start, and copy the address for Exotel to the clipboard
    .\Start-Exotel-Test.ps1 -Stop   close the address

    The address is new every time, so it has to be pasted into the Exotel flow again after each start.
#>
[CmdletBinding()]
param([switch]$Stop)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Get-Command docker -ErrorAction SilentlyContinue)) { $env:Path += ";$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin" }
function Invoke-Docker { & docker @args; if ($LASTEXITCODE) { throw 'Docker reported a problem. Is Vocura running?' } }
$compose = @('compose', '--env-file', '.env', '-f', 'compose.yaml', '-f', 'compose.override.yaml', '-f', 'compose.exotel.yaml', '-f', 'compose.exotel-test.yaml')
if ($Stop) {
    Invoke-Docker @compose rm -sf exotel-tunnel
    Write-Output 'The Exotel address is closed.'
    return
}
# The phone call must join the same call server as the voice service: LiveKit Cloud during a phone link test, else the local one.
$server = (Invoke-Docker exec vocura-voice-1 printenv LIVEKIT_URL).Trim()
if ($server -like 'wss://*') { $env:EXOTEL_LIVEKIT_URL = $server } else { Remove-Item env:EXOTEL_LIVEKIT_URL -ErrorAction SilentlyContinue }
Invoke-Docker @compose up -d --no-deps --wait exotel
Invoke-Docker @compose up -d --no-deps --force-recreate exotel-tunnel
$name = $null
for ($i = 0; $i -lt 40 -and !$name; $i++) {
    Start-Sleep -Seconds 1
    $log = cmd /c "docker logs vocura-exotel-tunnel-1 2>&1" | Out-String
    if ($log -match 'https://([a-z0-9-]+\.trycloudflare\.com)') { $name = $Matches[1] }
}
if (!$name) { throw 'Cloudflare gave no address. Check the internet connection and run this again.' }
$line = Get-Content -LiteralPath .env | Where-Object { $_ -match '^EXOTEL_STREAM_SECRET=' } | Select-Object -Last 1
$secret = [uri]::EscapeDataString($line.Substring($line.IndexOf('=') + 1).Trim().Trim('"', "'"))
Set-Clipboard -Value "wss://vocura:$secret@$name/phone/media"
Write-Output "Exotel address is open at $name."
Write-Output 'The full address is on your clipboard. It contains a password: paste it only into the Voicebot URL box of your Exotel flow, then save the flow.'
