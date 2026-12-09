"""Cliente Perplexity Agent API (`/v1/agent`), Deep Research (`medium`/`high`/`xhigh`/`ultra`) y Puente Comet."""

from __future__ import annotations

import re
import urllib.parse
from typing import Any

import httpx

from ..config import Settings, redact_secrets

VALID_EFFORTS = {"fast", "low", "medium", "high", "xhigh", "ultra"}

MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
RAW_URL_RE = re.compile(r"(https?://[^\s)\]>\"']+)")


class PerplexityBridge:
    """Conecta Contestador con Perplexity Agent API, Deep Research y Perplexity Comet."""

    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def has_api_key(self) -> bool:
        return bool(self.settings.perplexity_api_key.strip())

    def status_summary(self) -> dict[str, Any]:
        return {
            "comet_enabled": self.settings.perplexity_comet_enabled,
            "api_key_configured": self.has_api_key,
            "agent_api_endpoint": f"{self.settings.perplexity_base_url}/v1/agent",
            "default_effort": self.settings.perplexity_default_effort,
            "deep_research_ready": True,
            "active_transport": "AGENT_API + COMET" if self.has_api_key else "COMET_BRIDGE",
            "label": "PERPLEXITY COMET ON" if self.settings.perplexity_comet_enabled else (
                "PERPLEXITY API ON" if self.has_api_key else "PERPLEXITY OFF"
            ),
        }

    @staticmethod
    def build_deep_research_prompt(
        topic: str,
        geo_route: str = "AUTO_SAFE",
        workspace_hint: str = "",
    ) -> str:
        ws_clause = f" Contexto del proyecto: {workspace_hint}." if workspace_hint else ""
        return (
            f"[Deep Research | Ruta GEO: {geo_route}]{ws_clause}\n"
            f"Investiga en profundidad con fuentes primarias y oficiales actualizadas:\n"
            f"{topic.strip()}\n\n"
            "Requisitos de entrega:\n"
            "1. Distingue hechos verificados, inferencias e incertidumbres.\n"
            "2. Incluye citas con URL exacta hacia documentación primaria.\n"
            "3. Cierra con una checklist accionable cuyos ítems indiquen cómo obtener evidencia observable (comando, archivo o URL)."
        )

    def build_comet_urls(self, query: str, deep_research: bool = True, geo_route: str = "AUTO_SAFE") -> dict[str, str]:
        compiled_prompt = self.build_deep_research_prompt(query, geo_route=geo_route) if deep_research else query.strip()
        encoded = urllib.parse.quote(compiled_prompt, safe="")
        return {
            "perplexity_search_url": f"https://www.perplexity.ai/search?q={encoded}",
            "deep_research_skill_url": "https://www.perplexity.ai/computer/skills?skillId=deep-research",
            "compiled_prompt": compiled_prompt,
        }

    @staticmethod
    def parse_agent_api_response(data: dict[str, Any]) -> dict[str, Any]:
        """Extrae texto y citas de la respuesta canónica de `POST /v1/agent` (y fallback legacy Sonar)."""
        output_chunks: list[str] = []
        citations: list[dict[str, Any]] = []
        seen_urls: set[str] = set()

        for item in data.get("output", []) or []:
            if not isinstance(item, dict):
                continue
            # Resultados de búsqueda web devueltos por Agent API
            for res in item.get("results", []) or []:
                if isinstance(res, dict) and res.get("url") and res["url"] not in seen_urls:
                    seen_urls.add(res["url"])
                    citations.append(
                        {
                            "title": res.get("title") or res["url"],
                            "url": res["url"],
                            "date": res.get("date") or res.get("last_updated") or "",
                            "snippet": (res.get("snippet") or "")[:280],
                        }
                    )
            if item.get("type") == "message":
                for part in item.get("content", []) or []:
                    if isinstance(part, dict) and part.get("type") in {"output_text", "text"}:
                        output_chunks.append(part.get("text", ""))
                        for ann in part.get("annotations", []) or []:
                            url = ann.get("url") if isinstance(ann, dict) else None
                            if url and url not in seen_urls:
                                seen_urls.add(url)
                                citations.append(
                                    {
                                        "title": ann.get("title") or url,
                                        "url": url,
                                        "date": "",
                                        "snippet": "",
                                    }
                                )

        # Fallback por si viene de `/chat/completions` legacy (`sonar-deep-research`)
        if not output_chunks and "choices" in data:
            for ch in data.get("choices", []) or []:
                msg = ch.get("message", {}) if isinstance(ch, dict) else {}
                if msg.get("content"):
                    output_chunks.append(msg["content"])
            for raw_url in data.get("citations", []) or []:
                if isinstance(raw_url, str) and raw_url not in seen_urls:
                    seen_urls.add(raw_url)
                    citations.append({"title": raw_url, "url": raw_url, "date": "", "snippet": ""})

        text_out = "\n\n".join(c for c in output_chunks if c).strip()
        if not text_out and isinstance(data.get("output_text"), str):
            text_out = data["output_text"].strip()

        return {
            "id": data.get("id", ""),
            "model": data.get("model", "perplexity-agent"),
            "status": data.get("status", "completed"),
            "output_text": text_out,
            "citations": citations,
            "usage": data.get("usage", {}),
        }

    async def run_research(
        self,
        query: str,
        effort: str = "high",
        domains: list[str] | None = None,
        geo_route: str = "AUTO_SAFE",
        background: bool = False,
    ) -> dict[str, Any]:
        """Ejecuta investigación vía Perplexity Agent API (`/v1/agent`) o prepara paquete Comet si no hay API key."""
        clean_effort = effort.lower().strip() if effort else self.settings.perplexity_default_effort
        if clean_effort not in VALID_EFFORTS:
            clean_effort = "high"

        comet_bundle = self.build_comet_urls(query, deep_research=clean_effort in {"medium", "high", "xhigh", "ultra"}, geo_route=geo_route)

        if not self.has_api_key:
            return {
                "ok": True,
                "mode": "COMET_BRIDGE_READY",
                "effort": clean_effort,
                "model": "perplexity-comet-deep-research",
                "status": "ready_for_comet",
                "output_text": (
                    "Modo sin coste API activo (`PERPLEXITY COMET ON`).\n"
                    "Se ha compilado el prompt de Deep Research listo para abrir en Perplexity Comet "
                    "o pegar hallazgos citados directamente en el bucle.\n\n"
                    f"{comet_bundle['compiled_prompt']}"
                ),
                "citations": [
                    {
                        "title": "Perplexity Computer — Deep Research Skill",
                        "url": comet_bundle["deep_research_skill_url"],
                        "date": "",
                        "snippet": "Acceso directo a la skill Deep Research.",
                    }
                ],
                "comet_urls": comet_bundle,
            }

        payload: dict[str, Any] = {
            "effort": clean_effort,
            "input": self.build_deep_research_prompt(query, geo_route=geo_route),
        }
        if background:
            payload["background"] = True
        if domains:
            clean_domains = [d.strip() for d in domains if d and d.strip()][:20]
            if clean_domains:
                payload["tools"] = [{"type": "web_search", "filters": {"domains": clean_domains}}]

        headers = {
            "Authorization": f"Bearer {self.settings.perplexity_api_key}",
            "Content-Type": "application/json",
        }
        endpoint = f"{self.settings.perplexity_base_url}/v1/agent"

        try:
            timeout = 180.0 if clean_effort in {"high", "xhigh", "ultra"} else 60.0
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(endpoint, json=payload, headers=headers)
                if resp.status_code >= 400:
                    return {
                        "ok": False,
                        "mode": "AGENT_API_ERROR",
                        "effort": clean_effort,
                        "model": "perplexity-agent",
                        "status": f"http_{resp.status_code}",
                        "output_text": redact_secrets(f"Error HTTP {resp.status_code} desde Perplexity Agent API: {resp.text[:500]}"),
                        "citations": [],
                        "comet_urls": comet_bundle,
                    }
                parsed = self.parse_agent_api_response(resp.json())
                return {
                    "ok": True,
                    "mode": "AGENT_API_LIVE",
                    "effort": clean_effort,
                    "model": parsed["model"],
                    "status": parsed["status"],
                    "response_id": parsed["id"],
                    "output_text": parsed["output_text"],
                    "citations": parsed["citations"],
                    "usage": parsed["usage"],
                    "comet_urls": comet_bundle,
                }
        except httpx.HTTPError as exc:
            return {
                "ok": False,
                "mode": "AGENT_API_NETWORK_FALLBACK_COMET",
                "effort": clean_effort,
                "model": "perplexity-comet-fallback",
                "status": "fallback_comet",
                "output_text": redact_secrets(f"Fallo de red al contactar Agent API ({exc}). Usa Abrir Comet con el prompt compilado."),
                "citations": [],
                "comet_urls": comet_bundle,
            }

    @staticmethod
    def ingest_external_findings(raw_markdown: str) -> dict[str, Any]:
        """Extrae citas verificables e ítems de checklist de un informe pegado desde Comet o Deep Research."""
        text = (raw_markdown or "").strip()
        citations: list[dict[str, str]] = []
        seen: set[str] = set()

        for title, url in MARKDOWN_LINK_RE.findall(text):
            if url not in seen:
                seen.add(url)
                citations.append({"title": title.strip(), "url": url.strip(), "date": "", "snippet": "Extraída de informe Markdown"})

        for (url,) in [(m.group(1),) for m in RAW_URL_RE.finditer(text)]:
            if url not in seen:
                seen.add(url)
                citations.append({"title": url, "url": url, "date": "", "snippet": "URL directa detectada"})

        return {
            "ok": bool(text),
            "summary_chars": len(text),
            "citations_count": len(citations),
            "citations": citations,
            "evidence_tag": (
                f"ref='{citations[0]['url']}' | obs='Deep Research ({len(citations)} fuentes verificadas)'"
                if citations
                else "obs='Notas de investigación importadas sin URL explícita'"
            ),
        }
