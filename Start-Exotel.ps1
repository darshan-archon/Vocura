# Windows demo only. Never print the credential or expanded Compose config.
[CmdletBinding()]
param([switch]$CheckOnly, [switch]$RebuildGateway)

$ErrorActionPreference = 'Stop'
$oldKey = $env:EXOTEL_STREAM_SECRET
$oldSid = $env:EXOTEL_ACCOUNT_SID
$tunnel = 'vocura-exotel-tunnel'
$files = @('-f', 'compose.yaml', '-f', 'compose.override.yaml',
           '-f', 'compose.local-ports.yaml', '-f', 'compose.phone.yaml')

function Invoke-VocuraDocker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw 'Docker command failed. Check Docker Desktop and the output above.' }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    if ($CheckOnly -and $RebuildGateway) { throw 'Choose one mode.' }
    if (!$oldSid -and (Test-Path .runtime/exotel/account-sid)) {
        $env:EXOTEL_ACCOUNT_SID = (Get-Content .runtime/exotel/account-sid -Raw).Trim()
    }
    if (!$oldKey -and (Test-Path .runtime/exotel/stream-key.dpapi)) {
        $key = Get-Content .runtime/exotel/stream-key.dpapi | ConvertTo-SecureString
        $env:EXOTEL_STREAM_SECRET = [PSCredential]::new('vocura', $key).GetNetworkCredential().Password
    }
    Invoke-VocuraDocker compose @files config --quiet
    if ($RebuildGateway) {
        if (Invoke-VocuraDocker ps -aq --filter "name=^/$tunnel$") {
            throw 'Reassign the number and retire the trial tunnel before rebuilding. See README.md.'
        }
        Invoke-VocuraDocker compose @files up -d --build --no-deps --force-recreate --wait exotel-inbound
    }
    if (!$CheckOnly) {
        # Preserve the network namespace of a gateway already serving calls.
        Invoke-VocuraDocker compose @files up -d --no-recreate --wait exotel-inbound web
    }
    $gateway = Invoke-VocuraDocker compose @files ps -q exotel-inbound
    if (!$gateway) { throw 'The Exotel gateway is not running.' }
    $existing = Invoke-VocuraDocker ps -aq --filter "name=^/$tunnel$"
    if ($existing) {
        $binding = Invoke-VocuraDocker inspect --format '{{.HostConfig.NetworkMode}}' $tunnel
        $image = Invoke-VocuraDocker inspect --format '{{.Config.Image}}' $tunnel
        if ($binding -ne "container:$gateway" -or $image -ne 'cloudflare/cloudflared:latest') {
            throw 'The existing tunnel does not match this gateway. See the replacement steps in README.md.'
        }
        if ((Invoke-VocuraDocker inspect --format '{{.State.Running}}' $tunnel) -ne 'true') {
            if ($CheckOnly) { throw 'The tunnel is stopped.' }
            Invoke-VocuraDocker start $tunnel | Out-Null
        }
    } elseif ($CheckOnly) {
        throw 'The tunnel does not exist.'
    } else {
        Invoke-VocuraDocker run -d --name $tunnel --network "container:$gateway" --cap-drop ALL `
            --security-opt no-new-privileges cloudflare/cloudflared:latest tunnel --no-autoupdate `
            --protocol http2 --url http://127.0.0.1:8090 | Out-Null
    }
    $since = Invoke-VocuraDocker inspect --format '{{.State.StartedAt}}' $tunnel
    for ($n = 0; $n -lt 30; $n++) {
        # cloudflared writes the public hostname to stderr.
        $log = & {
            $ErrorActionPreference = 'Continue'
            docker logs --since $since $tunnel 2>&1 | Out-String
        }
        if ($log -match 'https://([a-z0-9-]+\.trycloudflare\.com)') {
            Write-Host "Voicebot hostname: $($Matches[1])"
            Write-Host 'After a tunnel restart, replace only the hostname in the saved Exotel Voicebot URL.'
            return
        }
        Start-Sleep -Seconds 1
    }
    throw 'No hostname found since the tunnel started. Inspect the tunnel logs before routing calls.'
} finally {
    $env:EXOTEL_STREAM_SECRET = $oldKey
    $env:EXOTEL_ACCOUNT_SID = $oldSid
    Pop-Location
}
