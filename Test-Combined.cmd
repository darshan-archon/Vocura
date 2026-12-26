@echo off
title VOCURA: the COMBINED branch
if not defined VOCURA_DISTRO set VOCURA_DISTRO=VocuraLocal
echo Starting the COMBINED branch. The call page opens by itself. Please wait...
wsl.exe -d %VOCURA_DISTRO% -u root --cd "%~dp0." -- bash tests/v2s/engines.sh combined
if errorlevel 1 goto failed
start "" http://localhost:7173/staff
start "" http://localhost:7173/
echo.
echo READY. Leave this window open while you test. Close it when you finish.
wsl.exe -d %VOCURA_DISTRO% -u root -- sleep infinity
goto :eof
:failed
echo It did not start. Send the lines above to Claude.
pause
