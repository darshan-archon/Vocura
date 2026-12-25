@echo off
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%LOCALAPPDATA%\VocuraVaultSync\Connect-Vault.ps1"
pause
