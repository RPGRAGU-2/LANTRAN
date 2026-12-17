@echo off
title Wi-Fi File Transfer
cd /d "%~dp0"
set PY=py -3
%PY% --version >nul 2>&1 || set PY=python
%PY% --version >nul 2>&1 || (echo Install Python from python.org and tick "Add to PATH". & pause & exit /b 1)
:run
%PY% -m transfer %*
if %errorlevel%==0 exit /b
if %errorlevel%==2 (pause & exit /b)
echo Server stopped. Restarting in 3 seconds. Close this window to quit.
timeout /t 3 >nul
goto run
