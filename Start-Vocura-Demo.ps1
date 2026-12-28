[CmdletBinding()]
param([switch]$Exotel,[switch]$Twilio,[switch]$Groq,[switch]$CheckOnly,
      [string]$TunnelConfig,[switch]$AuthorizePublicDemo,[switch]$SyntheticOnly)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
function Invoke-DockerChecked {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker operation failed. Review the service status." }
}
function Test-VocuraHttp([string]$Url) {
    try {
        $r=Invoke-RestMethod -Uri $Url -TimeoutSec 8 -MaximumRedirection 0
        if (!$r.ok) { throw "API not ready" }
    } catch { throw "Health check failed at $Url" }
}
Get-Command docker -ErrorAction Stop | Out-Null
Invoke-DockerChecked info --format '{{.ServerVersion}}'
$files=@('compose','-f','compose.yaml')
if ($Groq) { $files+=@('-f','compose.groq-demo.yaml') }
if ($Twilio) { $files+=@('-f','compose.phone.yaml') }
if ($Exotel) { $files+=@('-f','compose.exotel.yaml') }
if ($TunnelConfig) {
    if (!$AuthorizePublicDemo -or !$SyntheticOnly) { throw "Explicit public demo approval and synthetic data required" }
    if ($env:VOCURA_DEMO_HOST -notmatch '^[a-z0-9.-]+$') { throw "Set VOCURA_DEMO_HOST in the launcher environment" }
    Get-Command cloudflared -ErrorAction Stop | Out-Null
    $TunnelConfig=(Resolve-Path -LiteralPath $TunnelConfig).Path
    if ($TunnelConfig -match '"') { throw "Invalid tunnel path" }
    cloudflared tunnel --config $TunnelConfig ingress validate
    if ($LASTEXITCODE) { throw "Invalid Cloudflare routing" }
    $files+=@('-f','compose.tunnel.yaml')
}
Invoke-DockerChecked @files config --quiet
# Do not display the rendered Compose document. It contains secrets.
try {
    $cfg=(Invoke-DockerChecked @files config --format json | Out-String | ConvertFrom-Json)
} catch { throw 'Cannot inspect the rendered Compose configuration' }
$apiEnv=$cfg.services.api.environment
foreach($key in @('LIVEKIT_API_KEY','LIVEKIT_API_SECRET','RECEPTION_LOGIN','SUPERVISOR_LOGIN','SERVICE_TOKEN')){
    if ([string]::IsNullOrWhiteSpace($apiEnv.$key)) { throw "Missing $key" }
}
if ($apiEnv.SUPABASE_URL -or $apiEnv.SUPABASE_PUBLISHABLE_KEY) {
    if ($apiEnv.SUPABASE_URL -notmatch '^https://[a-z0-9-]+\.supabase\.co/?$' -or $apiEnv.SUPABASE_PUBLISHABLE_KEY -notmatch '^sb_publishable_[\w-]+$') {
        throw 'Check the Supabase project URL and publishable key'
    }
}
if ($apiEnv.VAPID_PUBLIC_KEY -or $apiEnv.VAPID_PRIVATE_KEY -or $apiEnv.VAPID_CONTACT) {
    if ($apiEnv.VAPID_PUBLIC_KEY -notmatch '^[a-zA-Z0-9_-]{87}$' -or $apiEnv.VAPID_PRIVATE_KEY -notmatch '^[a-zA-Z0-9_-]{43}$' -or $apiEnv.VAPID_CONTACT -notmatch '^mailto:\S+@\S+$') {
        throw 'Check the VAPID key pair and contact'
    }
}
if ($apiEnv.VOCURA_SYNTHETIC_GPU -eq '1' -and (!$SyntheticOnly -or $apiEnv.VOCURA_ENV -ne 'development' -or $apiEnv.VOCURA_MODEL -ne 'qwen2.5:3b' -or $apiEnv.VOCURA_GPU_URL -notmatch '^https://[a-z0-9.-]+$' -or $apiEnv.VOCURA_GPU_TOKEN.Length -lt 32)) {
    throw 'Notebook requires -SyntheticOnly, development mode, qwen2.5:3b and a private HTTPS endpoint with a dedicated token'
}
if ($Exotel -and $cfg.services.exotel.environment.EXOTEL_STREAM_SECRET -notmatch '^[\x21-\x7e]{32,}$') {
    throw 'Set a dedicated Exotel stream secret of at least 32 printable ASCII characters'
}
if ($TunnelConfig -and $Twilio) {throw 'Use a separate authenticated Twilio origin. This tunnel is for browser and Exotel only.'}
if ($TunnelConfig -and $Exotel -and $cfg.services.exotel.ports[0].published -ne '8091') { throw 'The sample tunnel requires Exotel on 8091' }
$cfg=$null
$apiEnv=$null
if ($CheckOnly) { Write-Output 'Compose validated. No services started.'; return }
# Back up both existing databases before Compose starts a new API.
$existing=Invoke-DockerChecked @files ps -a -q db
if ($existing) {
    Invoke-DockerChecked @files start db
    Invoke-DockerChecked @files exec -T db sh -ec 'pg_isready -U postgres -d vocura'
    New-Item -ItemType Directory -Force -Path backups | Out-Null
    $stamp=Get-Date -Format yyyyMMddHHmmss
    foreach($database in @('vocura','hospital')){
        $file="pre-v4-$database-$stamp.dump"
        Invoke-DockerChecked @files exec -T db pg_dump -Fc -U postgres -f "/tmp/$file" $database
        Invoke-DockerChecked @files exec -T db pg_restore -l "/tmp/$file" | Out-Null
        Invoke-DockerChecked @files cp "db:/tmp/$file" "backups/$file"
        Invoke-DockerChecked @files exec -T db unlink "/tmp/$file"
    }
} elseif (docker volume ls -q --filter name=vocura_records) {
    throw 'Existing records volume without a Compose container. Back it up and restore the original project before upgrade.'
}
Invoke-DockerChecked @files up -d --build --wait --wait-timeout 300
Invoke-DockerChecked @files ps --format 'table {{.Service}}\t{{.State}}\t{{.Health}}'
Test-VocuraHttp 'http://127.0.0.1:5173/api/health'
Invoke-DockerChecked @files exec -T api python readiness_v4.py
if ($Exotel) {
    $port=Invoke-DockerChecked @files port exotel 8090
    $port=($port -split ':')[-1]
    if (!(Invoke-RestMethod "http://127.0.0.1:$port/health" -TimeoutSec 6).api) { throw "Exotel origin unavailable" }
}
Write-Output 'Reception http://127.0.0.1:5173/   Staff http://127.0.0.1:5173/staff'
if ($TunnelConfig) {
    $base="https://$env:VOCURA_DEMO_HOST"
    $proc=Start-Process -FilePath cloudflared -ArgumentList @('tunnel','--config',('"' + $TunnelConfig + '"'),'run') -WindowStyle Hidden -PassThru
    try {
        for($i=0;$i -lt 12;$i++){
            if ($proc.HasExited) {throw 'Tunnel exited'}
            try { Test-VocuraHttp "$base/api/health";break } catch { Start-Sleep -Seconds 2 }
        }
        if ($i -eq 12) { throw 'Public API not reachable' }
        Write-Output "Public reception $base/ and $base/staff. Ctrl+C ends the tunnel."
        if ($Exotel) { Write-Output "Carrier wss://$env:VOCURA_DEMO_HOST/phone/media" }
        $proc.WaitForExit()
    } finally {
        if (!$proc.HasExited) { Stop-Process -InputObject $proc }
    }
}
