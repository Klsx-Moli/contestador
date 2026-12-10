@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "Ejecutar Hermes.ps1"
echo.
pause
