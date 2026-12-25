@echo off
setlocal
cd /d "%~dp0"
title Contestador - Inicio local
where pwsh.exe >nul 2>nul
if errorlevel 1 (
    echo Se requiere PowerShell 7; instalalo antes de iniciar Contestador.
    pause
    exit /b 1
)
pwsh.exe -NoLogo -NoProfile -File "%~dp0scripts\Start-Contestador.ps1" %*
if errorlevel 1 (
    echo No se pudo iniciar Contestador.
    pause
    exit /b 1
)
exit /b 0
