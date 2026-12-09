#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PYTHON_BIN="python3"
if [ -x ".venv/bin/python" ]; then
  PYTHON_BIN=".venv/bin/python"
fi

echo "[Contestador] Validando sistema..."
"$PYTHON_BIN" scripts/validate_system.py

PORT="${CONTESTADOR_PORT:-8000}"
echo "[Contestador] Servidor activo en http://127.0.0.1:${PORT}"
exec "$PYTHON_BIN" -m uvicorn contestador.api.server:app --host 0.0.0.0 --port "$PORT"
