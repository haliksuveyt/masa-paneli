@echo off
rem Masa Paneli sunucusunu durdurur.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0durdur.ps1"
pause
