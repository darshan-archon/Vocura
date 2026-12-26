@echo off
rem Copies the finished 2.0-S lab into the folder Vocura-Kit next to this one, for a backup laptop.
if not defined VOCURA_DISTRO set VOCURA_DISTRO=VocuraLocal
wsl.exe -d %VOCURA_DISTRO% -u root --cd "%~dp0." -- bash tests/v2s/pack_kit.sh
pause
