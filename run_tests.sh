#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PYTHON_BIN="python3"
if [ -x ".venv/bin/python" ]; then
  PYTHON_BIN=".venv/bin/python"
fi

"$PYTHON_BIN" -m compileall -q contestador scripts tests
"$PYTHON_BIN" -m pytest tests -v
"$PYTHON_BIN" scripts/validate_system.py
