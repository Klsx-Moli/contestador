@echo off
setlocal
cd /d "%~dp0"
title Contestador Control Plane (OpenCode + GEO + Perplexity Deep Research)

if not exist ".venv\Scripts\python.exe" (
    echo [Contestador] Creando entorno virtual local .venv...
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

echo [Contestador] Ejecutando validacion previa...
".venv\Scripts\python.exe" scripts\validate_system.py

echo [Contestador] Abriendo navegador en http://127.0.0.1:8000 ...
start "" "http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m uvicorn contestador.api.server:app --host 127.0.0.1 --port 8000
pause
