"""Catálogo unificado de proveedores, modelos y esfuerzos para el selector web."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

EFFORTS = ["minimal", "low", "medium", "high", "xhigh", "max"]

COMMANDCODE_MODELS = [
    ("flint-free", "Flint free (GOAT)", "free"),
    ("glyph-cluster-free", "Glyph Cluster free (GOAT)", "free"),
    ("subq-savant-1.4-free", "SubQ Savant 1.4 free", "free"),
    ("clyster-free", "Clyster free", "free"),
    ("deepseek-v4.1-flash", "DeepSeek V4.1 Flash (GOAT normal)", "cheap"),
    ("deepseek-v4.1-flash-fast", "DeepSeek V4.1 Flash Fast (bajo coste)", "cheap-code"),
    ("glm-5.3-flash", "GLM 5.3 Flash (bajo coste)", "cheap-code"),
    ("qwen3-coder-32b-free", "Qwen3 Coder 32B (código)", "code"),
    ("kimi-k2.5-free", "Kimi K2.5 524K (contexto largo)", "long-context"),
    ("minimax-m2-free", "MiniMax M2 1M (contexto masivo)", "long-context"),
    ("nemotron-ultra-free", "Nemotron Ultra (razonamiento)", "reasoning"),
]

PERPLEXITY_CHAT = [
    "perplexity/sonar",
    "perplexity/sonar-pro",
    "perplexity/sonar-reasoning",
    "openai/gpt-6.2-sol",
    "openai/gpt-6.2-astra",
    "anthropic/claude-sonnet-5-5",
    "anthropic/claude-opus-5-5",
    "google/gemini-3.8-flash",
    "perplexity/kimi-k3",
    "perplexity/glm-5.3-flash",
    "perplexity/nemotron-3.5-super-120b-a12b",
]

PERPLEXITY_DEEP = [
    "perplexity/sonar-deep-research",
    "perplexity/sonar-reasoning-pro",
    "openai/gpt-6.2-sol",
    "anthropic/claude-opus-5-5",
]

CHATGPT_MODES = [
    {"id": "chatgpt/chat", "name": "chat — conversación normal", "efforts": []},
    {"id": "chatgpt/work", "name": "work — con usage/herramientas", "efforts": []},
    {"id": "chatgpt/dot", "name": "dot — asistente dot", "efforts": []},
]


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text("utf8"))
    except Exception:
        return {}


def _ollama_models() -> list[dict[str, Any]]:
    try:
        result = subprocess.run(
            ["ollama", "list"], capture_output=True, text=True, timeout=3, check=False
        )
        lines = result.stdout.splitlines()[1:]
        models = []
        for line in lines:
            name = line.split()[0] if line.strip() else ""
            if name:
                models.append({"id": f"ollama/{name}", "name": name, "tag": "local", "efforts": []})
        return models
    except Exception:
        return []


def _hermes_models() -> list[dict[str, Any]]:
    config = Path.home() / ".hermes" / "config.yaml"
    models: list[dict[str, Any]] = []
    if config.exists():
        try:
            text = config.read_text("utf8", errors="replace")
            for match in re.findall(r"(?:model|default):\s*([^\s#]+)", text):
                match = match.strip().rstrip(":")
                if not match or match.lower() in {"default", "auto"}:
                    continue
                if all(m["id"] != f"hermes/{match}" for m in models):
                    models.append({"id": f"hermes/{match}", "name": match, "tag": "config", "efforts": EFFORTS})
        except Exception:
            pass
    if not models:
        models = [
            {"id": "hermes/subq-savant-1.4-free", "name": "SubQ Savant 1.4 free", "tag": "free", "efforts": EFFORTS},
            {"id": "hermes/deepseek-v4.1-flash-free", "name": "DeepSeek V4.1 Flash free", "tag": "free", "efforts": EFFORTS},
            {"id": "hermes/flint-40b-free", "name": "Flint 40B free", "tag": "free", "efforts": EFFORTS},
        ]
    return models


def build_catalog(project_root: Path | str, live_models: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    root = Path(project_root)
    free_cfg = _read_json(root / "configs" / "free_models.json")
    catalog = free_cfg.get("models", [])

    def fam(model: dict[str, Any]) -> str:
        provider = model.get("provider", "")
        if provider.startswith("commandcode"):
            return "commandcode"
        if provider.startswith("openrouter"):
            return "openrouter"
        if provider.startswith("nous"):
            return "hermes"
        return "opencode"

    providers: dict[str, dict[str, Any]] = {
        "opencode": {"id": "opencode", "label": "OpenCode", "kind": "models", "models": []},
        "hermes": {"id": "hermes", "label": "Hermes", "kind": "models", "models": []},
        "commandcode": {"id": "commandcode", "label": "Command Code GOAT", "kind": "models", "models": []},
        "openrouter": {"id": "openrouter", "label": "OpenRouter free", "kind": "models", "models": []},
        "ollama": {"id": "ollama", "label": "Ollama local", "kind": "models", "models": _ollama_models()},
        "chatgpt": {"id": "chatgpt", "label": "ChatGPT Plus", "kind": "modes", "models": CHATGPT_MODES},
        "perplexity": {
            "id": "perplexity",
            "label": "Perplexity Pro",
            "kind": "research",
            "groups": {
                "chat": [{"id": m, "name": m.split("/")[-1], "efforts": EFFORTS} for m in PERPLEXITY_CHAT],
                "deep_research": [{"id": m, "name": m.split("/")[-1], "efforts": EFFORTS} for m in PERPLEXITY_DEEP],
            },
        },
    }

    for model in catalog:
        family = fam(model)
        provider_map = {
            "opencode": "opencode",
            "openrouter": "openrouter",
            "hermes": "opencode-go",
            "commandcode": "commandcode",
        }
        prefix = provider_map[family]
        declared = model.get("variants")
        efforts = declared if declared else (EFFORTS if family in {"opencode", "openrouter", "commandcode"} else [])
        providers[family]["models"].append({
            "id": f"{prefix}/{model['id']}#{model.get('effort', 'max')}" if efforts else f"{prefix}/{model['id']}",
            "name": model.get("name", model["id"]),
            "tag": model.get("cost_tier", model.get("provider", "free")),
            "efforts": efforts,
            "default_effort": model.get("effort", "max") if efforts else None,
        })

    seen = {m["id"].split("#")[0].rsplit("/", 1)[-1] for m in providers["commandcode"]["models"]}
    for mid, name, tag in COMMANDCODE_MODELS:
        if mid in seen:
            continue
        efforts = EFFORTS if tag in {"code", "long-context", "reasoning"} else (EFFORTS if tag == "free" else [])
        providers["commandcode"]["models"].append({
            "id": f"commandcode/{mid}#max" if efforts else f"commandcode/{mid}",
            "name": name,
            "tag": tag,
            "efforts": efforts,
            "default_effort": "max" if efforts else None,
        })

    for model in _hermes_models():
        if all(existing["id"] != model["id"] for existing in providers["hermes"]["models"]):
            providers["hermes"]["models"].append(model)

    if all(existing["id"] != "opencode-go/beam-contributor#max" for existing in providers["hermes"]["models"]):
        providers["hermes"]["models"].insert(0, {
            "id": "opencode-go/beam-contributor#max",
            "name": "Beam Contributor free",
            "tag": "free",
            "efforts": EFFORTS,
            "default_effort": "max",
        })

    # Fusionar con los modelos que el servidor OpenCode tiene disponibles de verdad,
    # para que todo lo seleccionable en la app exista en la API.
    if live_models:
        known = {m["id"].split("#")[0] for m in providers["opencode"]["models"]}
        for model in live_models:
            provider = model.get("providerID") or ""
            model_id = model.get("id") or ""
            if provider not in {"opencode"} or not model_id:
                continue
            cost = model.get("cost") or []
            if cost and any(float(tier.get("input") or 0) > 0 or float(tier.get("output") or 0) > 0 for tier in cost):
                continue
            if f"{provider}/{model_id}" in known:
                continue
            variants = [v.get("id") for v in (model.get("variants") or []) if v.get("id")] or ["max"]
            providers["opencode"]["models"].append({
                "id": f"{provider}/{model_id}#{variants[0]}",
                "name": model.get("name") or model_id,
                "tag": "free",
                "efforts": variants,
                "default_effort": "max" if "max" in variants else variants[0],
            })

    return {
        "default": free_cfg.get("default_model", "opencode/subq-savant-1.4-free#max"),
        "providers": list(providers.values()),
    }
