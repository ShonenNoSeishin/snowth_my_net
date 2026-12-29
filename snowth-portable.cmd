@echo off
rem snowth_my_net, portable edition (Windows): double-click this file.
rem It only runs snowth-portable.ps1, next to it, which says what it does.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0snowth-portable.ps1" %*
if errorlevel 1 pause
