Set-Location $PSScriptRoot
$ErrorActionPreference = 'Stop'
if (Test-Path .env) { throw 'Existing .env found. Edit the existing file locally to preserve your credentials.' }
$secret = Read-Host 'Enter your Sarvam API key (input hidden)' -AsSecureString
$key = [Net.NetworkCredential]::new('', $secret).Password.Trim()
if ($key -notmatch '^[A-Za-z0-9._=-]+$') { throw 'Empty key or unsupported characters.' }
function New-Token { [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N') }
$staff = New-Token
$lines = @("SARVAM_API_KEY=$key", "STAFF_PASSWORD=$staff", "SERVICE_TOKEN=$(New-Token)", "POSTGRES_PASSWORD=$(New-Token)", "LIVEKIT_API_KEY=volocal", "LIVEKIT_API_SECRET=$(New-Token)")
$media = Get-NetIPAddress -AddressFamily IPv4 | Where-Object InterfaceAlias -like '*WSL*' | Select-Object -First 1 -ExpandProperty IPAddress
if (!$media) { throw 'Start Docker Desktop with its WSL backend, then rerun configuration.' }
$lines += "VOCURA_MEDIA_IP=$media"
[IO.File]::WriteAllLines((Join-Path $PSScriptRoot '.env'), $lines)
Write-Host 'Configured. Use staff and the STAFF_PASSWORD from the local .env for the staff dashboard.'
