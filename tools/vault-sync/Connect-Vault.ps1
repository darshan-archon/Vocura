$ErrorActionPreference = 'Stop'
$data = Join-Path $env:LOCALAPPDATA 'VocuraVaultSync'
$ngrokConfig = @((Join-Path $env:LOCALAPPDATA 'ngrok\ngrok.yml'), (Join-Path $env:USERPROFILE '.ngrok2\ngrok.yml'))
$tokenFile = Join-Path $data 'ngrok.dpapi'
if (-not ($ngrokConfig | Where-Object { Test-Path -LiteralPath $_ }) -and -not (Test-Path -LiteralPath $tokenFile) -and -not $env:NGROK_AUTHTOKEN) {
    Start-Process 'https://dashboard.ngrok.com/get-started/your-authtoken'
    $token = Read-Host 'Paste just your ngrok authtoken here (hidden)' -AsSecureString
    if ($token.Length -eq 0) { throw 'An ngrok authtoken is required.' }
    [IO.File]::WriteAllText($tokenFile, (ConvertFrom-SecureString $token))
}
& (Join-Path $data 'Start-VaultReceiver.ps1')
$endpoint = (Get-Content -LiteralPath (Join-Path $data 'endpoint.txt') -Raw).Trim()
$codex = (Get-Content -LiteralPath (Join-Path $data 'codex.path') -Raw).Trim()
& $codex login status
if ($LASTEXITCODE -ne 0) {
    & $codex login
    if ($LASTEXITCODE -ne 0) { throw 'Codex sign-in is required to refresh the notes.' }
}
$ping = Join-Path $data 'github-ping.txt'
$start = [DateTime]::UtcNow
Start-Process 'https://github.com/darshan-archon/Vocura/settings/hooks'
Write-Host 'In Webhooks, choose Add webhook (or edit the existing Vocura vault hook).'
Set-Clipboard -Value $endpoint
Write-Host "Paste the URL from the clipboard into Payload URL. Choose application/json."
$null = Read-Host 'After pasting the URL, press Enter to copy the signing secret'
$secret = [IO.File]::ReadAllText((Join-Path $data 'webhook.secret')).Trim()
Set-Clipboard -Value $secret
Write-Host 'Paste into Secret, select Just the push event, enable Active, and save the webhook.'
$null = Read-Host 'Press Enter after saving to check for a signed delivery'
if ((Get-Clipboard -Raw) -eq $secret) { Set-Clipboard -Value ' ' }
for ($i = 0; $i -lt 20; $i++) {
    if ((Test-Path -LiteralPath $ping) -and (Get-Item -LiteralPath $ping).LastWriteTimeUtc -ge $start) {
        Write-Host 'Verified a signed GitHub ping. Push delivery is connected.'
        return
    }
    Start-Sleep -Seconds 1
}
Write-Host 'No new signed ping seen. In GitHub Recent Deliveries, redeliver the ping and check the response.'
