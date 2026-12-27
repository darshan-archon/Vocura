@echo off
setlocal
title VOCURA phone line
if not defined VOCURA_DISTRO set VOCURA_DISTRO=VocuraLocal
set RUN=wsl.exe -d %VOCURA_DISTRO% -u root --cd "%~dp0." -- bash tests/v2s/phone.sh
:menu
echo.
echo  ===== VOCURA: the phone line (Exotel) =====
%RUN% status
echo.
echo   1  Save the Exotel account (first time only)
echo   2  Start the phone program (this PC only)
echo   3  Open the public address (asks first)
echo   4  Copy the address for Exotel again
echo   5  Close everything
echo   6  Next call starts fresh (closes staff requests nobody answered)
echo   Q  Quit
choice /c 12345Q6 /n /m " Choose: "
set N=%errorlevel%
if %N%==1 %RUN% setup
if %N%==2 %RUN% on
if %N%==3 %RUN% open
if %N%==4 %RUN% address
if %N%==5 %RUN% close
if %N%==6 goto :eof
if %N%==7 %RUN% fresh
goto menu
