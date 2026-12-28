# Asks for the three LiveKit Cloud values and keeps them in .env.phone.local on this computer only (git ignores it).
# It also makes the private token for the Kaggle notebook and puts that on the clipboard.
$ErrorActionPreference = 'Stop'
$file = Join-Path $PSScriptRoot '.env.phone.local'
function Read-Hidden([string]$Ask) {
    $box = Read-Host $Ask -AsSecureString
    $at = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($box)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($at).Trim() } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($at) }
}
$old = @{}
if (Test-Path -LiteralPath $file) {
    foreach ($line in Get-Content -LiteralPath $file) { $k, $v = $line -split '=', 2; if ($v) { $old[$k] = $v } }
}
$site = ((Read-Host 'LiveKit URL (wss://...livekit.cloud)').Trim() -replace '^(wss|https)://', '').TrimEnd('/')
if ($site -notmatch '^[a-z0-9.-]+\.livekit\.cloud$') { throw 'That is not a LiveKit Cloud address. Nothing was saved.' }
$key = (Read-Host 'LiveKit API key (starts with API)').Trim()
if ($key -notmatch '^API[A-Za-z0-9]{6,}$') { throw 'That is not a LiveKit API key. Nothing was saved.' }
$secret = Read-Hidden 'LiveKit API secret (nothing shows while you paste)'
if ($secret -notmatch '^[A-Za-z0-9+/=_-]{32,}$') { throw 'That secret looks incomplete. Nothing was saved.' }
$token = $old['VOCURA_GPU_TOKEN']
if (!$token) {
    $bytes = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    $token = -join ($bytes | ForEach-Object { $_.ToString('x2') })
}
$text = "LIVEKIT_CLOUD_HOST=$site`nLIVEKIT_CLOUD_KEY=$key`nLIVEKIT_CLOUD_SECRET=$secret`nVOCURA_GPU_TOKEN=$token`n"
[IO.File]::WriteAllText($file, $text, (New-Object Text.UTF8Encoding $false))
Set-Clipboard -Value $token
Write-Output 'Saved. The Kaggle token is on your clipboard: paste it only into the Kaggle secret VOCURA_GPU_TOKEN.'
