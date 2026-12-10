@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "ChatGPT.ps1"
pause
