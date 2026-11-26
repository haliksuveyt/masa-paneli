@echo off
rem Masa Paneli sunucusunu pencere açmadan başlatır.
cd /d "%~dp0"
start "" pythonw server\panel.py
