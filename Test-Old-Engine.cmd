@echo off
title VOCURA: the OLD engine
if not defined VOCURA_DISTRO set VOCURA_DISTRO=VocuraLocal
echo Starting the OLD engine. The call page opens by itself. Please wait...
wsl.exe -d %VOCURA_DISTRO% -u root --cd "%~dp0." -- bash tests/v2s/engines.sh legacy
if errorlevel 1 goto failed
start "" http://localhost:6173/staff
start "" http://localhost:6173/
echo.
echo READY. Leave this window open while you test. Close it when you finish.
wsl.exe -d %VOCURA_DISTRO% -u root -- sleep infinity
goto :eof
:failed
echo It did not start. Send the lines above to Claude.
pause
