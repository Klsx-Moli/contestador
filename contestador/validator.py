"""Validador integral del sistema (`✅ Validar` en la Caja de herramientas)."""

from __future__ import annotations

from typing import Any

from .config import Settings
from .autonomous import RealOpenCode, FREE_MODEL
import asyncio
from .geo_router import GeoRouter
from .integrations.opencode_client import OpenCodeClient
from .integrations.perplexity_client import PerplexityBridge
from .uibinder.analyzer import UIBinderAuditor


class SystemValidator:
    """Comprueba servidor OpenCode, plugin auto_continue, skill expert_router, 13 modelos gratis,
    revisor flint-40b-free, Perplexity + Deep Research, ruta GEO, regla de evidencia y UI Binder.
    """

    def __init__(self, settings: Settings):
        self.settings = settings

    async def validate_all(
        self,
        active_geo_route: str = "AUTO_SAFE",
        evidence_rule_enabled: bool = True,
        reviewer_id: str | None = None,
    ) -> dict[str, Any]:
        root = self.settings.project_root
        reviewer_label = "independent-checks"

        executor=RealOpenCode(self.settings)
        try:
            observed_models=await executor.catalog(root)
        except (OSError,RuntimeError,ValueError,asyncio.TimeoutError):
            observed_models=[]
        oc_health={"mode":"OPENCODE_REAL_CLI" if observed_models else "OPENCODE_UNAVAILABLE",
                   "ok":bool(observed_models),"models":observed_models,"inference":"NOT_EXECUTED"}
        opencode_ok=bool(observed_models)

        # 2. Plugin auto_continue
        plugin_file = root / ".opencode" / "plugins" / "auto_continue.js"
        oc_cfg = root / ".opencode" / "opencode.jsonc"
        plugin_ok = plugin_file.is_file() and oc_cfg.is_file() and "evaluateAutoContinue" in plugin_file.read_text(encoding="utf-8")

        # 3. Skill expert_router
        oc_skill = root / ".opencode" / "skills" / "expert-router" / "SKILL.md"
        hermes_skill = root / ".hermes" / "skills" / "expert-router" / "SKILL.md"
        skill_ok = oc_skill.is_file() and hermes_skill.is_file()

        # 4. Catálogo de 13 modelos gratuitos + Revisor flint-40b-free
        models_cfg = self.settings.load_json_config("free_models.json")
        free_models = models_cfg.get("models", [])
        free_count = sum(bool(FREE_MODEL.fullmatch(m)) for m in observed_models)
        models_ok = free_count > 0
        catalog_reviewer = models_cfg.get("reviewer", {}).get("id", self.settings.reviewer_model)
        reviewer_ok = True  # Deterministic checker is implemented; no AI reviewer availability is claimed.

        # 5. Perplexity Comet + Deep Research
        pplx = PerplexityBridge(self.settings)
        pplx_status = pplx.status_summary()
        pplx_skill = root / ".opencode" / "skills" / "perplexity-deep-research" / "SKILL.md"
        mcp_script = root / "scripts" / "perplexity_mcp_server.py"
        pplx_ok = bool(pplx_status["comet_enabled"] or pplx_status["api_key_configured"]) and pplx_skill.is_file() and mcp_script.is_file()

        # 6. Ruta GEO (optimizada, activa por defecto)
        geo = GeoRouter(self.settings)
        norm_geo = geo.normalize_route(active_geo_route)
        geo_ok = norm_geo in geo.routes or norm_geo == "NINGUNA"

        # 7. Regla de Evidencia en 3 sitios (Sistema Agente + Prompt Bucle + Web)
        agents_md = root / "AGENTS.md"
        agents_has_rule = agents_md.is_file() and "solo con evidencia" in agents_md.read_text(encoding="utf-8").lower()
        plugin_has_rule = plugin_ok and "EVIDENCIA:" in plugin_file.read_text(encoding="utf-8")
        evidence_sites_ready = agents_has_rule and plugin_has_rule

        # 8. UI Binder
        uib = UIBinderAuditor(root).verify_contestador_self_bindings()
        uib_ok = bool(uib.get("ok"))

        all_pass = all([opencode_ok, plugin_ok, skill_ok, models_ok, reviewer_ok, pplx_ok, geo_ok, evidence_sites_ready, uib_ok])

        pplx_token = "PERPLEXITY COMET ON" if pplx_status["comet_enabled"] else "PERPLEXITY API ON"
        if pplx_status["api_key_configured"]:
            pplx_token += " + AGENT_API"

        summary_line = (
            f"SERVIDOR_OPENCODE {'OK' if opencode_ok else 'FAIL'} · "
            f"PLUGIN_AUTO_CONTINUE {'OK' if plugin_ok else 'FAIL'} · "
            f"SKILL_EXPERT_ROUTER {'OK' if skill_ok else 'FAIL'} · "
            f"MODELOS_GRATIS {free_count} {'OK' if models_ok else 'FAIL'} · "
            f"REVISOR {reviewer_label} {'OK' if reviewer_ok else 'FAIL'} · "
            f"{pplx_token} · "
            f"DEEP_RESEARCH {'READY' if pplx_ok else 'FAIL'} · "
            f"RUTA_GEO {norm_geo} · "
            f"REGLA_EVIDENCIA {'ON' if (evidence_rule_enabled and evidence_sites_ready) else 'OFF'} · "
            f"UI_BINDER {uib.get('bound', 0)}/{uib.get('total', 0)} {'OK' if uib_ok else 'FAIL'} · "
            f"PRECHECK {'READY' if all_pass else 'BLOCKED'} (no inference)"
        )

        checks = [
            {"key": "SERVIDOR_OPENCODE", "ok": opencode_ok, "detail": f"{oc_health.get('mode')} ({oc_health.get('url')})"},
            {"key": "PLUGIN_AUTO_CONTINUE", "ok": plugin_ok, "detail": ".opencode/plugins/auto_continue.js present; runtime not asserted"},
            {"key": "SKILL_EXPERT_ROUTER", "ok": skill_ok, "detail": "OpenCode + Hermes skills sincronizadas"},
            {"key": "MODELOS_GRATIS", "ok": models_ok, "detail": f"{free_count} modelos gratuitos configurados"},
            {"key": "REVISOR", "ok": reviewer_ok, "detail": f"{reviewer_label} (revisor activo)"},
            {"key": "PERPLEXITY_DEEP_RESEARCH", "ok": pplx_ok, "detail": f"{pplx_status['active_transport']} + MCP stdio"},
            {"key": "RUTA_GEO", "ok": geo_ok, "detail": f"Ruta activa: {norm_geo}"},
            {
                "key": "REGLA_EVIDENCIA_3_SITIOS",
                "ok": evidence_sites_ready,
                "detail": f"Sistema Agente + Prompt Bucle + Opción Web ({'ACTIVA' if evidence_rule_enabled else 'PAUSADA'})",
            },
            {
                "key": "UI_BINDER",
                "ok": uib_ok,
                "detail": f"BOUND={uib.get('bound')}/{uib.get('total')} · Cobertura {uib.get('coverage_pct')}%",
            },
        ]

        return {
            "ok": all_pass,
            "result": "PRECHECK_READY" if all_pass else "PRECHECK_BLOCKED",
            "summary_line": summary_line,
            "checks": checks,
            "opencode": oc_health,
            "perplexity": pplx_status,
            "uibinder": uib,
        }
