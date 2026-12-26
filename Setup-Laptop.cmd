@echo off
rem One time only, on a laptop that has never run the lab. Downloads about 10 GB in all.
if not defined VOCURA_DISTRO set VOCURA_DISTRO=VocuraLocal
wsl.exe -d %VOCURA_DISTRO% -u root --cd "%~dp0." -- bash tests/v2s/setup_laptop.sh %*
pause
