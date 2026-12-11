"""API FastAPI + Servidor Web de Contestador (puerto 8000 por defecto)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import asyncio
import time

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..checklist_evidence import parse_checklist_markdown
from ..model_catalog import build_catalog
from ..config import Settings
from ..geo_router import GeoRouter
from ..integrations.launchers import prepare_external_launch
from ..integrations.perplexity_client import PerplexityBridge
from ..loop_engine import ContestadorLoopEngine
from ..storage import ContestadorStore
from ..uibinder.analyzer import UIBinderAuditor
from ..validator import SystemValidator


class LoopStartRequest(BaseModel):
    objective: str = Field(default="")
    workspace_path: str | None = None
    geo_route: str | None = None
    checklist_markdown: str | None = None
    evidence_rule_enabled: bool | None = None
    max_turns: int = 6
    authorization_gates: list[str] = Field(default_factory=list)
    wait_for_completion: bool = False
    model_id: str | None = None
    reviewer_id: str | None = None
    review_role: str | None = None


class WorkspaceRequest(BaseModel):
    workspace_path: str


class GeoSelectRequest(BaseModel):
    geo_route: str
    authorization_gates: list[str] | None = None


class EvidenceRuleRequest(BaseModel):
    enabled: bool


class ChecklistUpdateRequest(BaseModel):
    markdown: str


class ObjectiveCompileRequest(BaseModel):
    objective: str | None = None
    geo_route: str | None = None


class LaunchRequest(BaseModel):
    objective: str | None = None
    workspace_path: str | None = None
    open_locally: bool = False


class PerplexityResearchRequest(BaseModel):
    query: str
    effort: str = "high"
    domains: list[str] = Field(default_factory=list)
    geo_route: str | None = None
    attach_to_loop: bool = True


class PerplexityIngestRequest(BaseModel):
    markdown: str
    generate_checklist: bool = False


class UIBinderAuditRequest(BaseModel):
    workspace_path: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    store = ContestadorStore(cfg.db_path)
    engine = ContestadorLoopEngine(cfg, store)

    validator = SystemValidator(cfg)
    geo_router = GeoRouter(cfg)
    pplx_bridge = PerplexityBridge(cfg)
    uib_auditor = UIBinderAuditor(cfg.project_root)

    app = FastAPI(
        title="Contestador Control Plane API",
        version="1.1.0",
        description="Bucle auto-continue OpenCode/Hermes + Regla de Evidencia [x] + Rutas GEO + UI Binder + Perplexity Deep Research",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.settings = cfg
    app.state.store = store
    app.state.engine = engine

    async def _heartbeat_loop() -> None:
        while True:
            await asyncio.sleep(30)
            try:
                await engine.heartbeat_check()
            except Exception:
                pass

    @app.on_event("startup")
    async def _start_heartbeat() -> None:
        asyncio.create_task(_heartbeat_loop())

    @app.get("/api/health")
    async def api_health() -> dict[str, Any]:
        return {"ok": True, "service": "contestador", "version": "1.1.0"}

    @app.get("/api/opencode-shim/global/health")
    async def api_opencode_shim_health() -> dict[str, Any]:
        return {"healthy": True, "version": "1.1.0-contestador-shim"}

    @app.get("/api/live")
    async def api_live_messages() -> dict[str, Any]:
        """Mensajes intermedios del modelo en la sesión actual (para el chat en vivo)."""
        sid = engine.get_state().get("session_id")
        if not sid:
            return {"ok": True, "messages": []}
        from ..integrations.opencode_client import OpenCodeClient
        client = OpenCodeClient(cfg)
        health = await client.check_health()
        if health["mode"] != "OPENCODE_EXTERNAL_SERVER":
            return {"ok": True, "messages": []}
        try:
            async with httpx.AsyncClient(timeout=8.0, auth=client._auth()) as http:
                response = await http.get(f"{cfg.opencode_url}/api/session/{sid}/message")
            raw = response.json().get("data", []) if response.status_code == 200 else []
        except Exception:
            raw = []
        messages = []
        for message in raw:
            if message.get("type") != "assistant":
                continue
            text = " ".join(
                part.get("text", "")
                for part in (message.get("content") or [])
                if isinstance(part, dict) and part.get("type") == "text"
            ).strip()
            tools = [
                part.get("name", "")
                for part in (message.get("content") or [])
                if isinstance(part, dict) and part.get("type") == "tool" and part.get("name")
            ]
            if text or tools:
                messages.append({"id": message.get("id"), "text": text, "tools": tools})
        return {"ok": True, "messages": messages[-12:]}

    @app.get("/api/models/tree")
    async def api_models_tree() -> dict[str, Any]:
        cached = getattr(app.state, "models_tree_cache", None)
        now = time.monotonic()
        if cached and now - cached[0] < 60:
            return {"ok": True, **cached[1]}
        live: list[dict[str, Any]] = []
        try:
            async with httpx.AsyncClient(timeout=4.0, auth=engine.opencode._auth()) as http:
                response = await asyncio.wait_for(
                    http.get(f"{cfg.opencode_url}/api/model"), timeout=6.0
                )
            if response.status_code == 200:
                live = response.json().get("data", [])
        except Exception:
            live = []
        catalog = await asyncio.to_thread(build_catalog, cfg.project_root, live)
        app.state.models_tree_cache = (now, catalog)
        return {"ok": True, **catalog}

    @app.get("/api/state")
    async def api_get_state() -> dict[str, Any]:
        loop_state = engine.get_state()
        free_models = cfg.load_json_config("free_models.json")
        return {
            "ok": True,
            "loop": loop_state,
            "turns": store.list_turns(run_id=loop_state.get("run_id") or None, limit=25),
            "reviews": store.list_reviews(limit=10),
            "research": store.list_research(limit=8),
            "geo_routes": geo_router.routes,
            "default_geo_route": geo_router.default_route,
            "default_model": free_models.get("default_model"),
            "free_models": free_models.get("models", []),
            "reviewer": {
                **(free_models.get("reviewer", {}) or {}),
                "id": loop_state.get("reviewer_id") or (free_models.get("reviewer", {}) or {}).get("id", "flint-40b-free"),
                "review_role": loop_state.get("review_role", "general"),
            },
            "reviewers": engine.reviewer.REVIEWERS,
            "review_roles": engine.reviewer.REVIEW_ROLES,
            "perplexity": pplx_bridge.status_summary(),
        }

    @app.post("/api/loop/start")
    async def api_loop_start(req: LoopStartRequest) -> dict[str, Any]:
        obj = (req.objective or engine.get_state().get("objective", "")).strip()
        if not obj:
            raise HTTPException(status_code=400, detail="Escribe un objetivo antes de pulsar Iniciar.")
        state = await engine.start_loop(
            objective=obj,
            workspace_path=req.workspace_path,
            geo_route=req.geo_route,
            checklist_markdown=req.checklist_markdown,
            evidence_rule_enabled=req.evidence_rule_enabled,
            max_turns=req.max_turns,
            authorization_gates=req.authorization_gates,
            wait_for_completion=req.wait_for_completion,
            model_id=req.model_id,
            reviewer_id=req.reviewer_id,
        )
        return {"ok": True, "loop": state, "turns": store.list_turns(run_id=state.get("run_id") or None, limit=25)}

    @app.post("/api/loop/pause")
    async def api_loop_pause() -> dict[str, Any]:
        state = await engine.pause_loop()
        return {"ok": True, "loop": state}

    @app.post("/api/loop/resume")
    async def api_loop_resume() -> dict[str, Any]:
        state = await engine.resume_loop()
        return {"ok": True, "loop": state}

    @app.post("/api/loop/stop")
    async def api_loop_stop() -> dict[str, Any]:
        state = await engine.stop_loop()
        return {"ok": True, "loop": state}

    @app.post("/api/model/select")
    async def api_select_model(req: dict[str, Any]) -> dict[str, Any]:
        model_id = str(req.get("model_id", "")).strip()
        if not model_id:
            raise HTTPException(status_code=400, detail="model_id requerido")
        state = engine.update_preferences(model_id=model_id)
        switched = False
        if state.get("session_id"):
            switched = await engine.opencode.switch_model(state["session_id"], model_id)
        state["last_message"] = f"Modelo seleccionado: {model_id}" + (" (aplicado a la sesión)" if switched else "")
        store.set_state("loop_state", state)
        store.log_event("MODEL_SELECTED", state["last_message"], {"model_id": model_id, "switched": switched})
        return {"ok": True, "selected_model": state.get("selected_model"), "switched": switched}

    @app.post("/api/workspace")
    async def ui_focus_workspace_and_update(req: WorkspaceRequest) -> dict[str, Any]:
        clean = req.workspace_path.strip()
        if not clean:
            raise HTTPException(status_code=400, detail="La ruta del workspace no puede estar vacía.")
        resolved = Path(clean).expanduser()
        exists = resolved.is_dir()
        state = engine.update_preferences(workspace_path=str(resolved))
        store.log_event("WORKSPACE_CHANGED", f"Ruta configurada: {resolved}", {"exists": exists})
        return {"ok": True, "workspace_path": str(resolved), "exists": exists, "loop": state}

    @app.post("/api/reviewer/select")
    async def api_select_reviewer(req: dict[str, Any]) -> dict[str, Any]:
        reviewer_id = str(req.get("reviewer_id", "")).strip()
        review_role = req.get("review_role")
        result = engine.reviewer.set_reviewer(reviewer_id, review_role)
        if result.get("ok"):
            state = engine.get_state()
            state["reviewer_id"] = reviewer_id
            if review_role:
                state["review_role"] = review_role
            store.set_state("loop_state", state)
        return {"ok": result.get("ok"), "reviewer": result, "loop": engine.get_state()}

    @app.post("/api/validate")
    async def api_validate_system() -> dict[str, Any]:
        state = engine.get_state()
        report = await validator.validate_all(
            active_geo_route=state.get("geo_route", "AUTO_SAFE"),
            evidence_rule_enabled=bool(state.get("evidence_rule_enabled", True)),
            reviewer_id=state.get("reviewer_id"),
        )
        store.log_event("SYSTEM_VALIDATED", report["summary_line"], {"result": report["result"]})
        return report

    @app.post("/api/objective/compile")
    async def api_compile_objective(req: ObjectiveCompileRequest) -> dict[str, Any]:
        compiled = engine.compile_full_objective(
            objective_override=req.objective,
            geo_route_override=req.geo_route,
        )
        return {"ok": True, **compiled}

    @app.get("/api/reviews")
    async def api_get_reviews(run_id: str | None = None) -> dict[str, Any]:
        reviews = store.list_reviews(limit=25)
        if run_id:
            reviews = [review for review in reviews if review.get("run_id") == run_id]
        events = []
        for event in store.list_events(limit=50):
            if event.get("event_type") != "REVIEWER_HEARTBEAT":
                continue
            if run_id and run_id not in (event.get("payload_json") or ""):
                continue
            events.append(event)
        return {
            "ok": True,
            "reviewer_model": engine.get_state().get("reviewer_id") or cfg.reviewer_model,
            "reviews": reviews,
            "heartbeats": events[-8:],
        }

    @app.post("/api/launch/comet")
    async def api_launch_comet(req: LaunchRequest) -> dict[str, Any]:
        compiled = engine.compile_full_objective(objective_override=req.objective)["compiled_prompt"]
        ws = req.workspace_path or engine.get_state().get("workspace_path", cfg.workspace_path)
        res = prepare_external_launch("comet", compiled, ws, open_locally=req.open_locally)
        store.log_event("LAUNCH_COMET", "Preparado enlace Perplexity Comet", {"url": res.get("url", "")[:120]})
        return res

    @app.post("/api/launch/hermes")
    async def api_launch_hermes(req: LaunchRequest) -> dict[str, Any]:
        compiled = engine.compile_full_objective(objective_override=req.objective)["compiled_prompt"]
        ws = req.workspace_path or engine.get_state().get("workspace_path", cfg.workspace_path)
        res = prepare_external_launch("hermes", compiled, ws, open_locally=req.open_locally)
        store.log_event("LAUNCH_HERMES", "Preparado comando Hermes / OpenCode", {"workspace": ws})
        return res

    @app.post("/api/launch/chatgpt")
    async def api_launch_chatgpt(req: LaunchRequest) -> dict[str, Any]:
        compiled = engine.compile_full_objective(objective_override=req.objective)["compiled_prompt"]
        ws = req.workspace_path or engine.get_state().get("workspace_path", cfg.workspace_path)
        res = prepare_external_launch("chatgpt", compiled, ws, open_locally=req.open_locally)
        store.log_event("LAUNCH_CHATGPT", "Preparado enlace ChatGPT", {})
        return res

    @app.post("/api/geo/select")
    async def api_set_geo_route(req: GeoSelectRequest) -> dict[str, Any]:
        state = engine.update_preferences(
            geo_route=req.geo_route,
            authorization_gates=req.authorization_gates,
        )
        plan = geo_router.resolve_execution_plan(
            selected_route=state["geo_route"],
            objective=state.get("objective", ""),
            turn_index=1,
            authorization_gates=state.get("authorization_gates", []),
        )
        store.log_event("GEO_ROUTE_SELECTED", f"Ruta GEO activa: {state['geo_route']}", {"risk": plan["risk"]})
        return {"ok": True, "geo_route": state["geo_route"], "geo_plan": plan, "loop": state}

    @app.post("/api/checklist/rule")
    async def api_set_evidence_rule(req: EvidenceRuleRequest) -> dict[str, Any]:
        state = engine.update_preferences(evidence_rule_enabled=req.enabled)
        msg = (
            "Regla activa en 3 sitios (Sistema · Bucle · Web): cada ítem pasa a [x] solo con evidencia."
            if req.enabled
            else "Regla estricta de evidencia pausada temporalmente."
        )
        state["last_message"] = msg
        store.set_state("loop_state", state)
        store.log_event("EVIDENCE_RULE_TOGGLED", msg, {"enabled": req.enabled})
        return {"ok": True, "evidence_rule_enabled": req.enabled, "loop": state}

    @app.post("/api/checklist/items")
    async def api_update_checklist(req: ChecklistUpdateRequest) -> dict[str, Any]:
        state = engine.set_checklist_from_markdown(req.markdown)
        return {"ok": True, "checklist": state["checklist"], "loop": state}

    @app.post("/api/checklist/audit")
    async def api_audit_checklist_evidence(req: ChecklistUpdateRequest) -> dict[str, Any]:
        state = engine.get_state()
        enforce = bool(state.get("evidence_rule_enabled", True))
        source_md = req.markdown.strip()
        if source_md:
            items = parse_checklist_markdown(
                source_md,
                enforce_evidence=enforce,
                workspace_path=state.get("workspace_path"),
            )
            state["checklist"] = [i.to_dict() for i in items]
            store.set_state("loop_state", state)
        else:
            items_raw = state.get("checklist", [])
            re_md = "\n".join(
                f"- [{'x' if r.get('checked') else ' '}] {r.get('text')}"
                + (f" — EVIDENCIA: {r.get('evidence')}" if r.get("evidence") else "")
                for r in items_raw
            )
            items = parse_checklist_markdown(
                re_md,
                enforce_evidence=enforce,
                workspace_path=state.get("workspace_path"),
            )

        verified = [i.to_dict() for i in items if i.checked]
        rejected = [i.to_dict() for i in items if i.status == "REJECTED_NO_EVIDENCE"]
        pending = [i.to_dict() for i in items if not i.checked]
        return {
            "ok": len(rejected) == 0,
            "evidence_rule_enabled": enforce,
            "verified_count": len(verified),
            "pending_count": len(pending),
            "rejected_count": len(rejected),
            "items": [i.to_dict() for i in items],
            "rejected_items": rejected,
        }

    @app.post("/api/perplexity/research")
    async def api_perplexity_research(req: PerplexityResearchRequest) -> dict[str, Any]:
        if not req.query.strip():
            raise HTTPException(status_code=400, detail="Escribe una consulta para Perplexity / Deep Research.")
        route = req.geo_route or engine.get_state().get("geo_route", "AUTO_SAFE")
        res = await pplx_bridge.run_research(
            query=req.query.strip(),
            effort=req.effort,
            domains=req.domains,
            geo_route=route,
        )
        store.add_research(
            query=req.query.strip(),
            mode=res["mode"],
            effort=res["effort"],
            status=res["status"],
            model_used=res["model"],
            output_text=res["output_text"],
            citations=res.get("citations", []),
        )
        if req.attach_to_loop and res.get("output_text"):
            cite_lines = "\n".join(f"- [{c['title']}]({c['url']})" for c in res.get("citations", [])[:8])
            context_block = f"{res['output_text']}\n\nFuentes:\n{cite_lines}".strip()
            engine.attach_research_context(context_block)
        return res

    @app.post("/api/perplexity/ingest")
    async def api_perplexity_ingest(req: PerplexityIngestRequest) -> dict[str, Any]:
        if not req.markdown.strip():
            raise HTTPException(status_code=400, detail="Pega el texto o informe de Comet / Deep Research primero.")
        parsed = pplx_bridge.ingest_external_findings(req.markdown)
        state = engine.attach_research_context(req.markdown)
        if req.generate_checklist and "- [" in req.markdown:
            state = engine.set_checklist_from_markdown(req.markdown)
        store.add_research(
            query="Informe importado desde Perplexity Comet / Deep Research",
            mode="COMET_INGEST",
            effort="deep-research",
            status="ingested",
            model_used="perplexity-comet",
            output_text=req.markdown.strip(),
            citations=parsed["citations"],
        )
        return {"ok": True, "ingested": parsed, "loop": state}

    @app.post("/api/uibinder/audit")
    async def api_uibinder_audit(req: UIBinderAuditRequest) -> dict[str, Any]:
        ws = req.workspace_path or engine.get_state().get("workspace_path", str(cfg.project_root))
        self_audit = uib_auditor.verify_contestador_self_bindings()
        ws_audit = uib_auditor.audit_target_workspace(ws)
        store.log_event(
            "UIBINDER_AUDIT",
            self_audit["evidence_line"],
            {"workspace": ws, "self_ok": self_audit["ok"], "ws_ok": ws_audit.get("ok")},
        )
        return {
            "ok": bool(self_audit["ok"] and ws_audit.get("ok")),
            "contestador_bindings": self_audit,
            "workspace_audit": ws_audit,
        }

    web_dir = cfg.project_root / "web"
    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app


app = create_app()


def main() -> None:
    import uvicorn

    cfg = Settings.from_env()
    uvicorn.run("contestador.api.server:app", host=cfg.host, port=cfg.port, reload=False)


if __name__ == "__main__":
    main()
