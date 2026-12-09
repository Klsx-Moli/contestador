#!/usr/bin/env python3
"""Ejecuta la validación integral de Contestador desde línea de comandos o CI."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from contestador.config import Settings
from contestador.validator import SystemValidator


async def _run(as_json: bool) -> int:
    settings = Settings.from_env(ROOT)
    validator = SystemValidator(settings)
    report = await validator.validate_all(active_geo_route="AUTO_SAFE", evidence_rule_enabled=True)
    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(report["summary_line"])
    return 0 if report["ok"] else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Validador del sistema Contestador")
    parser.add_argument("--json", action="store_true", help="Imprimir reporte detallado en formato JSON")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(as_json=args.json)))


if __name__ == "__main__":
    main()
