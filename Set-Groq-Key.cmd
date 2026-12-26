@echo off
setlocal
title VOCURA private setup
wsl.exe -d VocuraLocal -u root --exec python3 -IB /mnt/g/Vocura-local/Vocura-2.0-S/tests/v2s/guard.py --save-key
if not "%errorlevel%"=="0" goto failed
timeout /t 4 /nobreak >nul
exit /b 0
:failed
echo failed
timeout /t 4 /nobreak >nul
exit /b 1
