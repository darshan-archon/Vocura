<# Links an ordinary WhatsApp account as the hospital's number, for a short demo with made-up patients.
   WhatsApp does not allow this and may block the number: use a spare one.

    .\Start-WhatsApp-Demo.ps1         start, and show the QR code to scan
    .\Start-WhatsApp-Demo.ps1 -Stop   unlink the account, delete its login and switch this off
#>
[CmdletBinding()]
param([switch]$Stop)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Get-Command docker -ErrorAction SilentlyContinue)) { $env:Path += ";$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin" }
function Invoke-Docker { & docker @args; if ($LASTEXITCODE) { throw 'Docker reported a problem. Is Docker Desktop running?' } }
$file = Join-Path $PSScriptRoot '.env'
function Save-Key([string]$Key) {
    $kept = @(Get-Content -LiteralPath $file -Encoding UTF8 | Where-Object { $_ -notmatch '^WHATSAPP_WAHA_(KEY|HOOK)=' })
    $new = @()
    if ($Key) {
        $sha = [Security.Cryptography.SHA256]::Create()
        $hook = -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes("hook:$Key")) | ForEach-Object { $_.ToString('x2') })
        $new = "WHATSAPP_WAHA_KEY=$Key", "WHATSAPP_WAHA_HOOK=$hook"
    }
    [IO.File]::WriteAllText($file, ((($kept + $new) -join "`n") + "`n"), (New-Object Text.UTF8Encoding $false))
}
$env:VOCURA_SYNTHETIC_GPU = '0'
$from = @('compose', '--env-file', '.env')
foreach ($one in '.env.groq.local', '.env.phone.local') { if (Test-Path $one) { $from += '--env-file', $one } }
foreach ($one in 'compose.yaml', 'compose.override.yaml', 'compose.groq-demo.yaml', 'compose.demo-no-sms.yaml') { if (Test-Path $one) { $from += '-f', $one } }
if (Test-Path '.env.phone.local') { $from += '-f', 'compose.livekit-cloud.yaml', '-f', 'compose.phone-test.yaml' }
$demo = $from + @('-f', 'compose.whatsapp-demo.yaml')
$saved = Get-Content -LiteralPath $file -Encoding UTF8 | Where-Object { $_ -match '^WHATSAPP_WAHA_KEY=.' }

if ($Stop) {
    if (!$saved) { Write-Output 'The WhatsApp demo is already off.'; return }
    try { $null = & docker exec vocura-api-1 python -c 'import whatsapp; whatsapp.unlink()' } catch { }
    if ($LASTEXITCODE) { Write-Warning 'The account may still be linked. On its phone, open Linked devices and log this one out.' }
    Invoke-Docker @demo rm -sf waha
    if (docker volume ls -q --filter 'name=^vocura_whatsapp-login$') { $null = Invoke-Docker volume rm vocura_whatsapp-login }
    Save-Key ''
    Invoke-Docker @from up -d --no-deps --wait api
    Write-Output 'The WhatsApp demo is off and its login is deleted.'
    return
}
if (!$saved) { Save-Key ([guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')) }
Invoke-Docker @demo up -d --no-deps --wait api waha
$folder = Join-Path ([IO.Path]::GetTempPath()) ('vocura-qr-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory $folder
$page = Join-Path $folder 'scan.html'
$opened = $false
try {
    for ($i = 0; $i -lt 100; $i++) {
        $said = "$(cmd /c 'docker exec vocura-api-1 python -c "import whatsapp; print(whatsapp.link())" 2>nul')"
        $state, $code = $said -split ' ', 2
        if ($state -eq 'WORKING') { Write-Output 'Linked. From another phone, press "Open WhatsApp" on the site, or send:  Hi reception'; return }
        if ($code) {
            $html = '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="3"><title>Scan with WhatsApp</title><body style="font:20px sans-serif;text-align:center;padding:40px"><h1>Scan with the hospital phone</h1><p>WhatsApp, Linked devices, Link a device</p><img alt="QR code" width="360" src="data:image/png;base64,' + $code + '"><p>This code logs in to that account. Do not share a picture of it.</p>'
            [IO.File]::WriteAllText($page, $html)
            if (!$opened) { Start-Process $page; $opened = $true; Write-Output 'A page with the QR code has opened. Scan it with the phone that will be the hospital.' }
        }
        Start-Sleep -Seconds 3
    }
    throw 'Nobody scanned the code in five minutes. Run this again.'
} finally { Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue }
