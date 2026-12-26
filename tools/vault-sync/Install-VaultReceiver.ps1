$ErrorActionPreference = 'Stop'
$checkout = (Get-Item -LiteralPath $PSScriptRoot).Parent.Parent.FullName
if (-not (Test-Path -LiteralPath (Join-Path $checkout 'Vocura Knowledge Base\Topics\Graph sources.md') -PathType Leaf)) {
    throw 'Run this installer from tools\vault-sync inside the Vocura checkout.'
}
$data = Join-Path $env:LOCALAPPDATA 'VocuraVaultSync'
$null = New-Item -ItemType Directory -Force -Path $data
if ((Get-Item -LiteralPath $data).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected linked installation directory.' }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().User
$acl = Get-Acl -LiteralPath $data
$acl.SetAccessRuleProtection($true, $false)
$rule = New-Object Security.AccessControl.FileSystemAccessRule($identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
$acl.SetAccessRule($rule)
Set-Acl -LiteralPath $data -AclObject $acl
[IO.File]::WriteAllText((Join-Path $data 'checkout.path'), $checkout)
foreach ($file in 'receiver.py','refresh.py','Start-VaultReceiver.ps1','Connect-Vault.ps1') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination (Join-Path $data $file) -Force
}
$secretFile = Join-Path $data 'webhook.secret'
if (-not (Test-Path -LiteralPath $secretFile)) {
    $bytes = New-Object byte[] 48
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    [IO.File]::WriteAllText($secretFile, [Convert]::ToBase64String($bytes))
}
$python = (Get-Command pythonw.exe -ErrorAction Stop).Source
$codex = (Get-Command codex.exe -ErrorAction Stop).Source
$agent = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\ngrok.exe'
if (-not (Test-Path -LiteralPath $agent)) { $agent = (Get-Command ngrok.exe -ErrorAction Stop).Source }
[IO.File]::WriteAllText((Join-Path $data 'python.path'), $python)
[IO.File]::WriteAllText((Join-Path $data 'codex.path'), $codex)
[IO.File]::WriteAllText((Join-Path $data 'ngrok.path'), $agent)
$startup = [Environment]::GetFolderPath('Startup')
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $startup 'Vocura vault push receiver.lnk'))
$shortcut.TargetPath = (Get-Command powershell.exe).Source
$shortcut.Arguments = '-NoProfile -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File "' + (Join-Path $data 'Start-VaultReceiver.ps1') + '"'
$shortcut.WorkingDirectory = $data
$shortcut.Save()
& (Join-Path $data 'Start-VaultReceiver.ps1')
