#!/usr/bin/env python3
"""Servidor MCP stdio (JSON-RPC 2.0) que expone Perplexity Search y Deep Research a OpenCode y Hermes."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from contestador.config import Settings
from contestador.integrations.perplexity_client import PerplexityBridge

TOOLS_MANIFEST = [
    {
        "name": "perplexity_search",
        "description": "Búsqueda web rápida fundamentada con citas reales vía Perplexity Agent API (/v1/agent, effort=low).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Consulta concisa en lenguaje natural."},
                "domains": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Dominios opcionales a priorizar (ej. ['docs.perplexity.ai', 'opencode.ai']).",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "perplexity_deep_research",
        "description": "Investigación exhaustiva multi-fuente (Deep Research) vía Perplexity Agent API (/v1/agent, effort=high o xhigh) o paquete Comet.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Tema o problema de ingeniería a investigar en profundidad."},
                "effort": {
                    "type": "string",
                    "enum": ["medium", "high", "xhigh", "ultra"],
                    "default": "high",
                    "description": "Nivel de profundidad de Deep Research.",
                },
                "geo_route": {
                    "type": "string",
                    "default": "AUTO_SAFE",
                    "description": "Ruta GEO activa para contextualizar hallazgos y checklist.",
                },
            },
            "required": ["topic"],
        },
    },
]


async def handle_rpc_request(req: dict[str, Any], bridge: PerplexityBridge) -> dict[str, Any] | None:
    method = req.get("method", "")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "contestador-perplexity-deep-research", "version": "1.1.0"},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_MANIFEST}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        args = params.get("arguments") or {}

        if tool_name == "perplexity_search":
            res = await bridge.run_research(
                query=str(args.get("query", "")),
                effort="low",
                domains=args.get("domains") or [],
                geo_route="AUDIT",
            )
        elif tool_name == "perplexity_deep_research":
            res = await bridge.run_research(
                query=str(args.get("topic", "")),
                effort=str(args.get("effort", "high")),
                geo_route=str(args.get("geo_route", "AUTO_SAFE")),
            )
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Herramienta desconocida: {tool_name}"},
            }

        cite_block = "\n".join(f"- [{c['title']}]({c['url']})" for c in res.get("citations", []))
        formatted = f"{res.get('output_text', '')}\n\nFuentes:\n{cite_block}".strip()
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": formatted}],
                "isError": not bool(res.get("ok", True)),
            },
        }

    if req_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Método no soportado: {method}"},
        }
    return None


async def main() -> None:
    settings = Settings.from_env(ROOT)
    bridge = PerplexityBridge(settings)
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = await handle_rpc_request(msg, bridge)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(main())
