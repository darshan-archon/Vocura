# Keeps the Fast2SMS and WhatsApp keys in .env on this computer only (git ignores it), then restarts the two services
# that use them.   .\Save-MessageKeys.ps1 -For Sms      -For WhatsApp      -For WhatsAppSandbox
param([Parameter(Mandatory)][ValidateSet('Sms', 'WhatsApp', 'WhatsAppSandbox')][string]$For, [switch]$NoRestart)
$ErrorActionPreference = 'Stop'
$file = Join-Path $PSScriptRoot '.env'
if (!(Test-Path -LiteralPath $file)) { throw 'There is no .env here yet. Run Configure.ps1 first.' }
function Read-Hidden([string]$Ask) {
    $box = Read-Host $Ask -AsSecureString
    $at = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($box)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($at).Trim() } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($at) }
}
$new = [ordered]@{}
if ($For -eq 'Sms') {
    $new['FAST2SMS_KEY'] = Read-Hidden 'Fast2SMS API key, from its Dev API page (nothing shows while you paste)'
    if ($new['FAST2SMS_KEY'] -notmatch '^[A-Za-z0-9]{30,}$') { throw 'That key looks incomplete. Nothing was saved.' }
    $numbers = @((Read-Host 'Mobile numbers that may get texts, with commas between (only people who agreed)') -split ',' | ForEach-Object { $_ -replace '\D', '' } | Where-Object { $_ })
    if (!$numbers.Count -or ($numbers | Where-Object { $_ -notmatch '^(91)?[6-9]\d{9}$' })) { throw 'Those are not Indian mobile numbers. Nothing was saved.' }
    $new['FAST2SMS_NUMBERS'] = $numbers -join ','
} elseif ($For -eq 'WhatsAppSandbox') {
    $new['WHATSAPP_SANDBOX_KEY'] = Read-Hidden 'The key that 360dialog sent you on WhatsApp (nothing shows while you paste)'
    if ($new['WHATSAPP_SANDBOX_KEY'] -notmatch '^[A-Za-z0-9_-]{8,}$') { throw 'Paste only the key itself, not the whole message. Nothing was saved.' }
} else {
    $new['WHATSAPP_SANDBOX_KEY'] = ''
    $new['WHATSAPP_PHONE_ID'] = (Read-Host 'Phone number ID, from API Setup (a long number, not the phone number)').Trim()
    if ($new['WHATSAPP_PHONE_ID'] -notmatch '^\d{10,20}$') { throw 'That is not a phone number ID. Nothing was saved.' }
    $new['WHATSAPP_APP_SECRET'] = Read-Hidden 'App secret, from App settings, Basic (nothing shows while you paste)'
    if ($new['WHATSAPP_APP_SECRET'] -notmatch '^[0-9a-f]{32}$') { throw 'That is not an app secret. Nothing was saved.' }
    $new['WHATSAPP_TOKEN'] = Read-Hidden 'Access token (nothing shows while you paste)'
    if ($new['WHATSAPP_TOKEN'] -notmatch '^EA[A-Za-z0-9]{40,}$') { throw 'That token looks incomplete. Nothing was saved.' }
}
$lines = @(Get-Content -LiteralPath $file -Encoding UTF8)
if ($For -eq 'WhatsApp') {
    $old = $lines | Where-Object { $_ -match '^WHATSAPP_VERIFY_TOKEN=.' } | Select-Object -First 1
    $new['WHATSAPP_VERIFY_TOKEN'] = if ($old) { ($old -split '=', 2)[1] } else { [guid]::NewGuid().ToString('N') }
}
$kept = @($lines | Where-Object { !$new.Contains(($_ -split '=', 2)[0]) })
$text = (($kept + @($new.Keys | ForEach-Object { "$_=$($new[$_])" })) -join "`n") + "`n"
[IO.File]::WriteAllText($file, $text, (New-Object Text.UTF8Encoding $false))
if ($For -eq 'WhatsApp') { Set-Clipboard -Value $new['WHATSAPP_VERIFY_TOKEN'] }
Write-Output 'Saved in .env.'
if (!$NoRestart) {
    Push-Location $PSScriptRoot
    try {
        $env:VOCURA_SYNTHETIC_GPU = '0'
        $from = @('--env-file', '.env')
        foreach ($one in '.env.groq.local', '.env.phone.local') { if (Test-Path $one) { $from += '--env-file', $one } }
        foreach ($one in 'compose.yaml', 'compose.override.yaml', 'compose.groq-demo.yaml', 'compose.demo-no-sms.yaml') { if (Test-Path $one) { $from += '-f', $one } }
        if (Test-Path '.env.phone.local') { $from += '-f', 'compose.livekit-cloud.yaml', '-f', 'compose.phone-test.yaml' }
        & docker compose @from up -d --no-deps --wait hospital api
        if ($LASTEXITCODE) { throw 'The keys are saved, but Vocura did not restart. Is Docker running?' }
    } finally { Pop-Location }
}
if ($For -eq 'WhatsAppSandbox' -and !$NoRestart) {
    $log = cmd /c "docker logs vocura-tunnel-1 2>&1" | Out-String
    $links = [regex]::Matches($log, 'https://[a-z0-9-]+\.trycloudflare\.com')
    if (!$links.Count) { throw 'The key is saved, but there is no phone link for WhatsApp to reach. Run .\Start-Phone-Test.ps1, then this again.' }
    $status = & docker exec vocura-api-1 python -c 'import sys, whatsapp; print(whatsapp.listen(sys.argv[1]))' $links[$links.Count - 1].Value
    if ("$status" -notmatch '^20\d$') { throw "360dialog did not accept the key or the address (HTTP $status). Send NEW KEY to its number for another key." }
    Write-Output 'WhatsApp is connected. Send hi to the same 360dialog number.'
}
if ($For -eq 'WhatsApp') { Write-Output 'The verify token is on your clipboard. In Meta, open WhatsApp, Configuration, and paste it beside the address  https://<your phone link>/api/whatsapp/webhook  then subscribe to "messages".' }
