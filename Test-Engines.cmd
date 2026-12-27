@echo off
setlocal
title VOCURA engine tests
if not defined VOCURA_DISTRO set VOCURA_DISTRO=VocuraLocal
start "VOCURA keeps WSL awake" /min wsl.exe -d %VOCURA_DISTRO% -u root -- sleep infinity
set RUN=wsl.exe -d %VOCURA_DISTRO% -u root --cd "%~dp0." -- bash tests/v2s/engines.sh
:menu
echo.
echo  ===== VOCURA: which one do you want to test? =====
echo   1  Legacy engine                      (2.0-S, the safe fallback)
echo   2  New engine, plain replies          (2.0-S)
echo   3  New engine, natural replies        (2.0-S, planned for Monday)
echo   O  Same as 3, but every question with the word "emergency" calls staff (2.0-S, the old rule)
echo   4  Shadow: legacy talks, new watches  (2.0-S)
echo   G  New engine with Groq               (2.0-S, invented callers only)
echo   5  Combined branch                    (separate site)
echo.
echo   6  New test patient, 2.0-S       7  New test patient, Combined
echo   8  What happened in the last calls (2.0-S)
echo   9  Stop Combined                 L  Staff logins (private)
echo   S  Open the script               Q  Quit
choice /c 123456789LSQGO /n /m " Choose: "
set N=%errorlevel%
if %N%==1 %RUN% legacy & start "" http://localhost:6173/ & start "" http://localhost:6173/staff
if %N%==2 %RUN% plain & start "" http://localhost:6173/ & start "" http://localhost:6173/staff
if %N%==3 %RUN% natural & start "" http://localhost:6173/ & start "" http://localhost:6173/staff
if %N%==4 %RUN% shadow & start "" http://localhost:6173/ & start "" http://localhost:6173/staff
if %N%==5 %RUN% combined & start "" http://localhost:7173/ & start "" http://localhost:7173/staff
if %N%==6 %RUN% patient
if %N%==7 %RUN% patient combined
if %N%==8 %RUN% last
if %N%==9 %RUN% combined-stop
if %N%==10 %RUN% login
if %N%==11 start "" notepad "%~dp0docs\v2s\MANUAL-TEST.md"
if %N%==12 goto :eof
if %N%==14 %RUN% natural-old & start "" http://localhost:6173/ & start "" http://localhost:6173/staff
if %N%==13 %RUN% hosted & start "" http://localhost:6173/ & start "" http://localhost:6173/staff
goto menu
