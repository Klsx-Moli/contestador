"""Motor del bucle autónomo de Contestador (Iniciar · Pausar · Reanudar · Detener)."""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

from .checklist_evidence import (
    ChecklistItem,
    build_agent_system_evidence_rule,
    build_loop_prompt_evidence_section,
    parse_checklist_markdown,
    reconcile_checklist_with_evidence,
)
from .config import Settings
from .geo_router import GeoRouter
from .integrations.opencode_client import OpenCodeClient
from .reviewer_router import ReviewerRouter
from .storage import ContestadorStore


class ContestadorLoopEngine:
    """Ejecuta el bucle auto-continue sin tocar su semántica segura e integrando GEO + Evidencia [x]."""

    def __init__(self, settings: Settings, store: ContestadorStore):
        self.settings = settings
        self.store = store
        self.geo_router = GeoRouter(settings)
        self.opencode = OpenCodeClient(settings)
        self.reviewer = ReviewerRouter(settings, self.opencode)
        self._task: asyncio.Task[None] | None = None
        self._pause_event = asyncio.Event()
        self._pause_event.set()
        self._stop_requested = False

        # Inicializar estado persistido si no existe
        if self.store.get_state("loop_state") is None:
            self.store.set_state(
                "loop_state",
                {
                    "run_id": "",
                    "session_id": "",
                    "status": "IDLE",  # IDLE | RUNNING | PAUSED | STOPPED | COMPLETED | AWAITING_GATE
                    "workspace_path": settings.workspace_path,
                    "objective": "",
                    "geo_route": self.geo_router.default_route,  # AUTO_SAFE activo por defecto
                    "active_phase": "AUDIT",
                    "risk_level": "GREEN",
                    "evidence_rule_enabled": True,  # Sitio 3: Opción en la web activa por defecto
                    "last_activity": 0,
                    "last_heartbeat": 0,
                    "authorization_gates": [],
                    "checklist": [],
                    "research_context": "",
                    "current_turn": 0,
                    "max_turns": 6,
                    "selected_model": None,
                    "reviewer_id": "flint-40b-free",
                    "review_role": "general",
                    "last_model": "deepseek-v4.1-flash-free",
                    "last_verdict": "READY",
                    "last_message": "Sistema listo. Ruta GEO AUTO_SAFE y regla de evidencia [x] activas por defecto.",
                },
            )

        persisted = self.get_state()
        self.reviewer.set_reviewer(
            persisted.get("reviewer_id") or "flint-40b-free",
            persisted.get("review_role") or "general",
        )

    def get_state(self) -> dict[str, Any]:
        state = self.store.get_state("loop_state") or {}
        # Asegurar ruta GEO por defecto si viniera vacía de versiones previas
        if not state.get("geo_route"):
            state["geo_route"] = self.geo_router.default_route
        if "evidence_rule_enabled" not in state:
            state["evidence_rule_enabled"] = True
        if not state.get("selected_model"):
            catalog = self.settings.load_json_config("free_models.json")
            state["selected_model"] = catalog.get("default_model")
        if not state.get("reviewer_id"):
            state["reviewer_id"] = "flint-40b-free"
        if not state.get("review_role"):
            state["review_role"] = "general"
        return state

    def update_preferences(
        self,
        *,
        workspace_path: str | None = None,
        geo_route: str | None = None,
        evidence_rule_enabled: bool | None = None,
        objective: str | None = None,
        authorization_gates: list[str] | None = None,
        model_id: str | None = None,
        reviewer_id: str | None = None,
        review_role: str | None = None,
    ) -> dict[str, Any]:
        state = self.get_state()
        if workspace_path is not None and workspace_path.strip():
            state["workspace_path"] = workspace_path.strip()
        if geo_route is not None:
            state["geo_route"] = self.geo_router.normalize_route(geo_route)
        if evidence_rule_enabled is not None:
            state["evidence_rule_enabled"] = bool(evidence_rule_enabled)
        if objective is not None:
            state["objective"] = objective
        if authorization_gates is not None:
            state["authorization_gates"] = list(dict.fromkeys(authorization_gates))
        if model_id is not None and model_id.strip():
            state["selected_model"] = model_id.strip()
        if reviewer_id is not None and reviewer_id.strip():
            result = self.reviewer.set_reviewer(reviewer_id.strip(), review_role)
            if result.get("ok"):
                state["reviewer_id"] = reviewer_id.strip()
        if review_role is not None:
            result = self.reviewer.set_reviewer(state.get("reviewer_id", ""), review_role)
            if result.get("ok"):
                state["review_role"] = review_role
        self.store.set_state("loop_state", state)
        return state

    def set_checklist_from_markdown(self, markdown_text: str) -> dict[str, Any]:
        state = self.get_state()
        enforce = bool(state.get("evidence_rule_enabled", True))
        parsed = parse_checklist_markdown(
            markdown_text,
            enforce_evidence=enforce,
            workspace_path=state.get("workspace_path"),
        )
        state["checklist"] = [it.to_dict() for it in parsed]
        rejected = sum(1 for it in parsed if it.status == "REJECTED_NO_EVIDENCE")
        if rejected:
            state["last_message"] = (
                f"Checklist cargada: {rejected} ítem(s) venían marcados [x] sin evidencia y fueron revertidos a [ ]."
            )
        else:
            state["last_message"] = f"Checklist actualizada ({len(parsed)} ítems)."
        self.store.set_state("loop_state", state)
        self.store.log_event("CHECKLIST_UPDATED", state["last_message"], {"count": len(parsed), "rejected": rejected})
        return state

    def attach_research_context(self, findings_markdown: str) -> dict[str, Any]:
        state = self.get_state()
        state["research_context"] = (findings_markdown or "").strip()
        state["last_message"] = "Contexto de Perplexity / Deep Research vinculado al próximo turno del bucle."
        self.store.set_state("loop_state", state)
        return state

    def compile_full_objective(
        self,
        objective_override: str | None = None,
        geo_route_override: str | None = None,
    ) -> dict[str, Any]:
        """Compila el prompt completo (Sitios 1 + 2 + Ruta GEO + Checklist + Deep Research) para Iniciar o Copiar objetivo."""
        state = self.get_state()
        obj = objective_override if objective_override is not None else state.get("objective", "")
        route = geo_route_override if geo_route_override is not None else state.get("geo_route", "AUTO_SAFE")
        enforce = bool(state.get("evidence_rule_enabled", True))
        turn_idx = max(int(state.get("current_turn", 0)), 1)

        geo_plan = self.geo_router.resolve_execution_plan(
            selected_route=route,
            objective=obj,
            turn_index=turn_idx,
            authorization_gates=state.get("authorization_gates", []),
        )

        items = [ChecklistItem(**raw) for raw in state.get("checklist", [])]
        sys_prompt = (
            "Eres un agente autónomo supervisado por CONTESTADOR + OpenCode + GEO Control Plane.\n"
            f"Workspace autorizado: {state.get('workspace_path')}\n\n"
            f"{build_agent_system_evidence_rule(enabled=enforce)}\n"
        )

        sections = [
            geo_plan["directive"],
            f"\n[OBJETIVO PRINCIPAL]\n{obj.strip() or '(Define un objetivo antes de iniciar)'}",
            build_loop_prompt_evidence_section(items, enabled=enforce),
        ]
        if state.get("research_context"):
            sections.append(f"\n[EVIDENCIA E INVESTIGACIÓN PERPLEXITY / DEEP RESEARCH]\n{state['research_context']}\n")

        user_prompt = "\n".join(s for s in sections if s).strip()
        return {
            "system_prompt": sys_prompt,
            "compiled_prompt": user_prompt,
            "geo_plan": geo_plan,
            "evidence_rule_enabled": enforce,
        }

    async def start_loop(
        self,
        *,
        objective: str,
        workspace_path: str | None = None,
        geo_route: str | None = None,
        checklist_markdown: str | None = None,
        evidence_rule_enabled: bool | None = None,
        max_turns: int = 6,
        authorization_gates: list[str] | None = None,
        wait_for_completion: bool = False,
        model_id: str | None = None,
        reviewer_id: str | None = None,
        review_role: str | None = None,
    ) -> dict[str, Any]:
        """🚀 Iniciar: arranca una nueva ejecución gobernada del bucle."""
        if self._task and not self._task.done():
            self._stop_requested = True
            self._pause_event.set()
            await asyncio.sleep(0.05)

        state = self.update_preferences(
            workspace_path=workspace_path,
            geo_route=geo_route,
            evidence_rule_enabled=evidence_rule_enabled,
            objective=objective,
            authorization_gates=authorization_gates,
            model_id=model_id,
            reviewer_id=reviewer_id,
            review_role=review_role,
        )

        if checklist_markdown is not None and checklist_markdown.strip():
            state = self.set_checklist_from_markdown(checklist_markdown)
        elif not state.get("checklist") and "- [" in (objective or ""):
            state = self.set_checklist_from_markdown(objective)

        # Verificar pre-vuelo de gate GEO (ej. CODE manual sin gate o RED_REVIEW)
        pre_plan = self.geo_router.resolve_execution_plan(
            selected_route=state["geo_route"],
            objective=objective,
            turn_index=1,
            authorization_gates=state.get("authorization_gates", []),
        )
        run_id = f"run_{uuid.uuid4().hex[:10]}"
        session_id = await self.opencode.create_session(
            title=f"Contestador {run_id}: {objective[:40]}",
            model_id=state.get("selected_model"),
        )

        state.update(
            {
                "run_id": run_id,
                "session_id": session_id,
                "current_turn": 0,
                "max_turns": max(1, min(int(max_turns), 500)),
                "active_phase": pre_plan["active_phase"],
                "risk_level": pre_plan["risk"],
                "last_activity": time.time(),
                "last_heartbeat": time.time(),
            }
        )

        if pre_plan["requires_gate"] and not pre_plan["gate_satisfied"] and not pre_plan["escalated_to_red"]:
            state["status"] = "AWAITING_GATE"
            state["last_verdict"] = "AWAITING_GEO_GATE"
            state["last_message"] = (
                f"La ruta {pre_plan['effective_route']} exige autorización literal `{pre_plan['required_gate_token']}`. "
                "Añádela o usa AUTO_SAFE."
            )
            self.store.set_state("loop_state", state)
            self.store.log_event("GATE_REQUIRED", state["last_message"], pre_plan)
            return state

        state["status"] = "RUNNING"
        state["last_verdict"] = "RUNNING"
        state["last_message"] = f"Bucle iniciado ({run_id}) con ruta GEO {pre_plan['effective_route']}."
        self.store.set_state("loop_state", state)
        self.store.log_event("LOOP_STARTED", state["last_message"], {"run_id": run_id, "geo": pre_plan["effective_route"]})

        self._stop_requested = False
        self._pause_event.set()
        self._task = asyncio.create_task(self._run_worker(run_id))

        if wait_for_completion:
            await self._task
            return self.get_state()
        # Ceder brevemente el event loop para que el turno 1 arranque de inmediato
        await asyncio.sleep(0.05)
        return self.get_state()

    async def pause_loop(self) -> dict[str, Any]:
        """⏸ Pausar."""
        state = self.get_state()
        if state.get("status") == "RUNNING":
            self._pause_event.clear()
            state["status"] = "PAUSED"
            state["last_message"] = "Bucle en pausa. Pulsa Reanudar para continuar desde el último turno verificado."
            self.store.set_state("loop_state", state)
            self.store.log_event("LOOP_PAUSED", state["last_message"], {"run_id": state.get("run_id")})
        return state

    async def resume_loop(self) -> dict[str, Any]:
        """▶ Reanudar."""
        state = self.get_state()
        if state.get("status") == "PAUSED":
            # Si se pausó por agotar el presupuesto de turnos, ampliarlo para que pueda seguir.
            if state.get("last_verdict") == "MAX_TURNS_REACHED":
                state["max_turns"] = int(state.get("max_turns", 6)) + 100
            state["status"] = "RUNNING"
            state["last_message"] = "Bucle reanudado."
            self.store.set_state("loop_state", state)
            self._pause_event.set()
            if self._task is None or self._task.done():
                run_id = state.get("run_id") or f"run_{uuid.uuid4().hex[:10]}"
                state["run_id"] = run_id
                self.store.set_state("loop_state", state)
                self._stop_requested = False
                self._task = asyncio.create_task(self._run_worker(run_id))
            self.store.log_event("LOOP_RESUMED", state["last_message"], {"run_id": state.get("run_id")})
        return state

    async def stop_loop(self) -> dict[str, Any]:
        """⏹ Detener."""
        self._stop_requested = True
        self._pause_event.set()
        state = self.get_state()
        session_id = state.get("session_id", "")
        if session_id:
            await self.opencode.abort_session(session_id)
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        state["status"] = "STOPPED"
        state["last_message"] = "Bucle detenido manualmente."
        self.store.set_state("loop_state", state)
        self.store.log_event("LOOP_STOPPED", state["last_message"], {"run_id": state.get("run_id")})
        return state

    async def heartbeat_check(self) -> None:
        """El revisor comprueba periódicamente si el ejecutor está atascado y lo guía."""
        state = self.get_state()
        if state.get("status") != "RUNNING" or not state.get("session_id"):
            return
        now = time.time()
        last_activity = float(state.get("last_activity") or 0)
        last_heartbeat = float(state.get("last_heartbeat") or 0)
        if now - last_activity < 90 or now - last_heartbeat < 90:
            return

        geo_plan = self.compile_full_objective()["geo_plan"]
        summary = await self.reviewer.review_turn(
            assistant_reply="HEARTBEAT: el ejecutor lleva más de 90 s sin registrar un turno nuevo. Orienta el siguiente paso.",
            geo_plan=geo_plan,
            reconciliation={"verified_count": 0, "pending_count": len(state.get("checklist", [])), "rejected_count": 0, "rejected_items": []},
            evidence_rule_enabled=bool(state.get("evidence_rule_enabled", True)),
        )
        guidance = (
            f"[HEARTBEAT DEL REVISOR {state.get('reviewer_id')} · ROL {state.get('review_role')}]\n"
            f"{summary.get('summary', '')}\n"
            "Si estás esperando una herramienta o un resultado ambiguo, decide con evidencia real y continúa; "
            "si hay un bloqueo, descríbelo explícitamente para detener el bucle de forma segura."
        )
        ok = await self.opencode.inject_guidance(state["session_id"], guidance)
        state["last_heartbeat"] = now
        state["last_activity"] = now
        state["last_message"] = f"Heartbeat del revisor inyectado ({'OK' if ok else 'sin respuesta'})."
        self.store.set_state("loop_state", state)
        self.store.log_event("REVIEWER_HEARTBEAT", state["last_message"], {"run_id": state.get("run_id"), "injected": ok})

    @staticmethod
    def _model_failed(reply: str) -> bool:
        text = (reply or "").lower()
        markers = (
            "free usage limit",
            "usage limit",
            "doesn't have opencode go",
            "model not found",
            "authentication token is invalid",
            "unauthorized",
            "provider.auth",
            "rate limit",
            "429",
            "402",
        )
        return any(marker in text for marker in markers)

    async def _send_with_flow(
        self,
        state: dict[str, Any],
        compiled: dict[str, Any],
        prompt_to_send: str,
        checklist_objs: list[ChecklistItem],
        geo_plan: dict[str, Any],
    ) -> dict[str, Any]:
        """Ejecuta el turno gratis primero y cae a la cadena barata si el modelo falla."""
        flow = self.settings.load_json_config("model_flow.json")
        primary = state.get("selected_model") or geo_plan["recommended_model"]
        chain = [primary] + [m for m in flow.get("executor_chain", []) if m != primary]
        result: dict[str, Any] = {}
        for candidate in chain:
            result = await self.opencode.send_turn(
                session_id=state.get("session_id", ""),
                system_prompt=compiled["system_prompt"],
                user_prompt=prompt_to_send,
                model_id=candidate,
                geo_phase=geo_plan["active_phase"],
                workspace_path=state.get("workspace_path", self.settings.workspace_path),
                checklist_items=checklist_objs,
            )
            if not self._model_failed(result.get("reply", "")):
                if candidate != primary:
                    state["selected_model"] = candidate
                    state["last_message"] = f"Modelo conmutado a {candidate} por falta de cuota del anterior."
                    self.store.set_state("loop_state", state)
                    self.store.log_event("MODEL_FALLBACK", state["last_message"], {"model": candidate})
                return result
        return result

    async def _run_worker(self, run_id: str) -> None:
        next_continuation_prompt: str | None = None
        while not self._stop_requested:
            await self._pause_event.wait()
            if self._stop_requested:
                break

            state = self.get_state()
            if state.get("run_id") != run_id or state.get("status") not in {"RUNNING"}:
                break

            turn_num = int(state.get("current_turn", 0)) + 1
            max_turns = int(state.get("max_turns", 6))
            if turn_num > max_turns:
                state["status"] = "PAUSED"
                state["last_verdict"] = "MAX_TURNS_REACHED"
                state["last_message"] = f"Alcanzado el límite de seguridad de {max_turns} turnos. Pulsa Reanudar si deseas ampliar."
                self.store.set_state("loop_state", state)
                break

            state["current_turn"] = turn_num
            self.store.set_state("loop_state", state)

            compiled = self.compile_full_objective()
            geo_plan = compiled["geo_plan"]
            enforce_ev = compiled["evidence_rule_enabled"]
            checklist_objs = [ChecklistItem(**raw) for raw in state.get("checklist", [])]

            prompt_to_send = (
                f"{next_continuation_prompt}\n\n{compiled['compiled_prompt']}"
                if next_continuation_prompt
                else compiled["compiled_prompt"]
            )

            turn_res = await self._send_with_flow(state, compiled, prompt_to_send, checklist_objs, geo_plan)

            reply_text = turn_res["reply"]
            reconciliation = reconcile_checklist_with_evidence(
                existing_items=checklist_objs,
                assistant_output=reply_text,
                enforce_evidence=enforce_ev,
                workspace_path=state.get("workspace_path"),
            )

            review = await self.reviewer.review_turn(
                assistant_reply=reply_text,
                geo_plan=geo_plan,
                reconciliation=reconciliation,
                evidence_rule_enabled=enforce_ev,
            )

            auto_cont = bool(review["should_auto_continue"]) and not self._stop_requested
            self.store.add_turn(
                run_id=run_id,
                turn_number=turn_num,
                geo_route=geo_plan["effective_route"],
                geo_phase=geo_plan["active_phase"],
                model_used=turn_res["model_used"],
                prompt_sent=prompt_to_send,
                assistant_reply=reply_text,
                auto_continue_sent=auto_cont,
                stop_reason="" if auto_cont else review["verdict"],
            )
            state["last_activity"] = time.time()

            self.store.add_review(
                run_id=run_id,
                turn_number=turn_num,
                reviewer_model=review["reviewer_model"],
                verdict=review["verdict"],
                risk_level=review["risk_level"],
                verified_count=review["verified_count"],
                pending_count=review["pending_count"],
                rejected_count=review["rejected_count"],
                summary=review["summary"],
                details={
                    "rejected_items": reconciliation.get("rejected_items", []),
                    "geo_phase": geo_plan["active_phase"],
                    "transport": turn_res["mode"],
                },
            )

            # Refrescar estado por si el usuario pulsó Pausar o Detener mientras respondía el modelo
            latest = self.get_state()
            latest["checklist"] = [it.to_dict() for it in reconciliation["items"]]
            latest["active_phase"] = geo_plan["active_phase"]
            latest["risk_level"] = review["risk_level"]
            latest["last_model"] = turn_res["model_used"]
            latest["last_verdict"] = review["verdict"]
            latest["last_message"] = review["summary"]

            if self._stop_requested or latest.get("status") == "STOPPED":
                latest["status"] = "STOPPED"
                self.store.set_state("loop_state", latest)
                break

            if latest.get("status") == "PAUSED":
                self.store.set_state("loop_state", latest)
                next_continuation_prompt = review.get("auto_continue_message") or "<continúa>"
                continue

            if not auto_cont:
                if review["verdict"] in {"PASS_COMPLETE", "PASS_SINGLE_TURN"}:
                    latest["status"] = "COMPLETED"
                elif review["verdict"] in {"AWAITING_GEO_GATE", "HALT_RED_REVIEW"}:
                    latest["status"] = "AWAITING_GATE"
                else:
                    latest["status"] = "STOPPED"
                self.store.set_state("loop_state", latest)
                break

            self.store.set_state("loop_state", latest)
            next_continuation_prompt = review["auto_continue_message"]
            await asyncio.sleep(0.15)
