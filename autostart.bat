@echo off
rem Run once: starts the transfer server every time you log in to Windows.
set "LINK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\wifi_transfer.bat"
> "%LINK%" echo @start "" /min "%~dp0start.bat"
echo Autostart enabled. To undo, delete:
echo %LINK%
pause
