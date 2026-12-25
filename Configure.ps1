Set-Location $PSScriptRoot
$ErrorActionPreference = 'Stop'
if (Test-Path .env) {
    $current = @{}  # plain KEY=value lines: ConvertFrom-StringData would read the backslashes in Windows paths as escapes
    foreach ($line in Get-Content .env) { if ($line -match '^\s*([^#=\s][^=]*?)\s*=(.*)$') { $current[$Matches[1]] = $Matches[2] } }
    $defaults = [ordered]@{RECEPTION_LOGIN='mira.demo';RECEPTION_PASSWORD=[guid]::NewGuid().ToString('N');SUPERVISOR_LOGIN='arun.demo';SUPERVISOR_PASSWORD=[guid]::NewGuid().ToString('N');VOCURA_DB_PASSWORD=[guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N');HOSPITAL_DB_PASSWORD=[guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N')}
    foreach ($setting in $defaults.Keys) {
        if (!$current.ContainsKey($setting)) { Add-Content -LiteralPath .env -Value ("`n"+$setting+'='+$defaults[$setting]) }
    }
    Write-Host 'Account and database settings are ready in the local .env file.'
    return
}
$provider = (Read-Host 'Speech provider: sarvam (cloud, default) or local (offline models from prepare_models.py)').Trim().ToLower()
if (!$provider) { $provider = 'sarvam' }
if ($provider -notin 'sarvam', 'local') { throw 'Choose sarvam or local.' }
$speech = @("STT_PROVIDER=$provider")
if ($provider -eq 'sarvam') {
    $secret = Read-Host 'Enter your Sarvam API key (input hidden)' -AsSecureString
    $key = [Net.NetworkCredential]::new('', $secret).Password.Trim()
    if ($key -notmatch '^[A-Za-z0-9._=-]+$') { throw 'Empty key or unsupported characters.' }
    $speech += "SARVAM_API_KEY=$key"
} else {
    $models = Read-Host 'Folder holding the prepared speech models (see services/voice/prepare_models.py --output)'
    if (!$models.Trim()) { throw 'Give the models folder, or choose sarvam.' }
    $speech += "SPEECH_MODELS_DIR=$($models.Trim().Replace('\', '/'))"  # forward slashes: safe for compose and for re-reading .env
}
function New-Token { [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N') }
$staff = New-Token
$lines = $speech + @("RECEPTION_LOGIN=mira.demo", "RECEPTION_PASSWORD=$staff", "SUPERVISOR_LOGIN=arun.demo", "SUPERVISOR_PASSWORD=$(New-Token)", "SERVICE_TOKEN=$(New-Token)", "HOSPITAL_API_KEY=$(New-Token)", "RESUME_KEY=$(New-Token)", "POSTGRES_PASSWORD=$(New-Token)", "VOCURA_DB_PASSWORD=$(New-Token)", "HOSPITAL_DB_PASSWORD=$(New-Token)", "LIVEKIT_API_KEY=$(New-Token)", "LIVEKIT_API_SECRET=$(New-Token)")
$media = Get-NetIPAddress -AddressFamily IPv4 | Where-Object InterfaceAlias -like '*WSL*' | Select-Object -First 1 -ExpandProperty IPAddress
if (!$media) { throw 'Start Docker Desktop with its WSL backend, then rerun configuration.' }
$lines += "VOCURA_MEDIA_IP=$media"
[IO.File]::WriteAllLines((Join-Path $PSScriptRoot '.env'), $lines)
Write-Host 'Configured. Use the named accounts and corresponding passwords from the local .env for the staff dashboard.'
