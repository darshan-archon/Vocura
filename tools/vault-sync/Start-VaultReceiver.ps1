$ErrorActionPreference = 'Stop'
$data = Join-Path $env:LOCALAPPDATA 'VocuraVaultSync'
$python = (Get-Content -Raw -LiteralPath (Join-Path $data 'python.path')).Trim()
$port = 47831
$listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
if (-not $listener) {
    $script = Join-Path $data 'receiver.py'
    $worker = Start-Process -FilePath $python -ArgumentList ('"' + $script + '"') -WorkingDirectory $data -WindowStyle Hidden -PassThru
    $started = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 250
        if ($worker.HasExited) { throw 'Receiver exited. See receiver.log in the installation directory.' }
        $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
        if ($listener) { $started = $true; break }
    }
    if (-not $started) { throw 'The receiver did not start.' }
}
$owner = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $listener[0].OwningProcess)
if ($owner.ExecutablePath -ne $python -or -not $owner.CommandLine.Contains((Join-Path $data 'receiver.py'))) {
    throw 'Another application owns the receiver port.'
}
$ngrokConfig = @((Join-Path $env:LOCALAPPDATA 'ngrok\ngrok.yml'), (Join-Path $env:USERPROFILE '.ngrok2\ngrok.yml'))
$tokenFile = Join-Path $data 'ngrok.dpapi'
if (-not ($ngrokConfig | Where-Object { Test-Path -LiteralPath $_ }) -and -not $env:NGROK_AUTHTOKEN -and -not (Test-Path -LiteralPath $tokenFile)) {
    Write-Output 'Local receiver is listening. Configure the ngrok account to connect HTTPS.'
    return
}
$agent = (Get-Content -Raw -LiteralPath (Join-Path $data 'ngrok.path')).Trim()
$api = 'http://127.0.0.1:4040/api/tunnels'
function Get-VaultTunnel {
    try {
        $tunnels = (Invoke-RestMethod -Uri $api -TimeoutSec 2).tunnels
        return $tunnels | Where-Object { $_.config.addr -eq 'http://127.0.0.1:47831' -and $_.public_url.StartsWith('https://') } | Select-Object -First 1
    } catch { return $null }
}
$tunnel = Get-VaultTunnel
if (-not $tunnel) {
    if (Get-NetTCPConnection -State Listen -LocalPort 4040 -ErrorAction SilentlyContinue) { throw 'The ngrok management port is already in use by another agent.' }
    $agentLog = Join-Path $data 'ngrok.log'
    $arguments = 'http http://127.0.0.1:47831 --inspect=false --log="' + $agentLog + '"'
    $savedToken = $env:NGROK_AUTHTOKEN
    try {
        if (-not $savedToken -and (Test-Path -LiteralPath $tokenFile)) {
            $token = ConvertTo-SecureString (Get-Content -LiteralPath $tokenFile -Raw).Trim()
            $env:NGROK_AUTHTOKEN = [Net.NetworkCredential]::new('', $token).Password
        }
        $process = Start-Process -FilePath $agent -ArgumentList $arguments -WindowStyle Hidden -PassThru
    } finally { $env:NGROK_AUTHTOKEN = $savedToken }
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        $tunnel = Get-VaultTunnel
        if ($tunnel) { break }
        if ($process.HasExited) { throw "ngrok stopped. See $agentLog." }
    }
}
if (-not $tunnel) { throw 'The HTTPS tunnel did not become ready.' }
$url = $tunnel.public_url + '/github/push'
Set-Content -LiteralPath (Join-Path $data 'endpoint.txt') -Value $url
Write-Output $url
