"""Motor del bucle autónomo de Contestador (Iniciar · Pausar · Reanudar · Detener)."""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path
from .autonomous import RealOpenCode, freeze_checks, verify_checks, prepare_workspace, progress_signature, COMMANDCODE_MODEL, valid_paid_budget, valid_receipt_cost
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
from .storage import ContestadorStore, CorruptStateError


class ContestadorLoopEngine:
    """Ejecuta el bucle auto-continue sin tocar su semántica segura e integrando GEO + Evidencia [x]."""

    def __init__(self, settings: Settings, store: ContestadorStore):
        self.settings = settings
        self.store = store
        self.geo_router = GeoRouter(settings)
        self.opencode = OpenCodeClient(settings)
        self.executor = RealOpenCode(settings)
        self._start_lock = asyncio.Lock()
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
                    "paid_budget_usd": None,
                    "reported_cost_total_usd": 0.0,
                    "selected_model": None,
                    "reviewer_id": "independent-checks",
                    "review_role": "general",
                    "last_model": "deepseek-v4.1-flash-free",
                    "last_verdict": "READY",
                    "last_message": "Sistema listo. Ruta GEO AUTO_SAFE y regla de evidencia [x] activas por defecto.",
                },
            )

        persisted = self.get_state()
        if persisted.get("status")=="COMPLETED" and not persisted.get("acceptance_checks"):
            persisted.update(status="PAUSED",last_verdict="LEGACY_UNVERIFIED",last_message="Previous completion had no independent acceptance contract.")
            self.store.set_state("loop_state",persisted)
        self.reviewer.set_reviewer(
            persisted.get("reviewer_id") or "flint-40b-free",
            persisted.get("review_role") or "general",
        )

    def get_state(self) -> dict[str, Any]:
        state = self.store.get_state("loop_state") or {}
        if state.get("last_verdict") == "STATE_CORRUPT":
            return state
        # Asegurar ruta GEO por defecto si viniera vacía de versiones previas
        if not state.get("geo_route"):
            state["geo_route"] = self.geo_router.default_route
        if "evidence_rule_enabled" not in state:
            state["evidence_rule_enabled"] = True
        if not state.get("selected_model"):
            catalog = self.settings.load_json_config("free_models.json")
            state["selected_model"] = catalog.get("default_model")
        state.setdefault("paid_budget_usd", None)
        state.setdefault("reported_cost_total_usd", None if state.get("run_model") == COMMANDCODE_MODEL else 0.0)
        if not state.get("reviewer_id"):
            state["reviewer_id"] = "independent-checks"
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
        for_new_run: bool = False,
    ) -> dict[str, Any]:
        state = self.get_state()
        if state.get("last_verdict") == "STATE_CORRUPT":
            return state
        resumable = state.get('status') == 'PAUSED' and state.get('last_verdict') not in {
            'MAX_TURNS_REACHED','NO_PROGRESS','ACCEPTANCE_REVIEW_REQUIRED','COST_LIMIT_REACHED','LEGACY_UNVERIFIED','PREFLIGHT_BLOCKED','RECOVERY_REQUIRED'}
        if not for_new_run and (state.get('status') == 'RUNNING' or resumable or self._task and not self._task.done()):
            return state  # Active/run-recoverable identity is immutable.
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
        if state.get("last_verdict") == "STATE_CORRUPT":
            return state
        resumable = state.get('status') == 'PAUSED' and state.get('last_verdict') not in {
            'MAX_TURNS_REACHED','NO_PROGRESS','ACCEPTANCE_REVIEW_REQUIRED','COST_LIMIT_REACHED','LEGACY_UNVERIFIED','PREFLIGHT_BLOCKED','RECOVERY_REQUIRED'}
        if state.get('status') == 'RUNNING' or resumable or self._task and not self._task.done():
            return state
        enforce = bool(state.get("evidence_rule_enabled", True))
        parsed = parse_checklist_markdown(
            markdown_text,
            enforce_evidence=enforce,
            workspace_path=state.get("workspace_path"),
        )
        for it in parsed:
            if it.checked:
                it.checked=False
                it.status="UNVERIFIED_CLAIM"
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
        if state.get("last_verdict") == "STATE_CORRUPT":
            return state
        state["research_context"] = (findings_markdown or "").strip()
        state["last_message"] = "Contexto de Perplexity / Deep Research vinculado al próximo turno del bucle."
        self.store.set_state("loop_state", state)
        return state

    def compile_full_objective(
        self,
        objective_override: str | None = None,
        geo_route_override: str | None = None,
        turn_override: int | None = None,
    ) -> dict[str, Any]:
        """Compila el prompt completo (Sitios 1 + 2 + Ruta GEO + Checklist + Deep Research) para Iniciar o Copiar objetivo."""
        state = self.get_state()
        obj = objective_override if objective_override is not None else state.get("objective", "")
        route = geo_route_override if geo_route_override is not None else state.get("geo_route", "AUTO_SAFE")
        enforce = bool(state.get("evidence_rule_enabled", True))
        turn_idx = turn_override if turn_override is not None else max(int(state.get("current_turn", 0)), 1)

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
        self, *, objective: str, workspace_path: str | None = None,
        geo_route: str | None = None, checklist_markdown: str | None = None,
        evidence_rule_enabled: bool | None = None, max_turns: int = 20,
        authorization_gates: list[str] | None = None, wait_for_completion: bool = False,
        model_id: str | None = None, reviewer_id: str | None = None,
        review_role: str | None = None, paid_budget_usd: float | None = None,
    ) -> dict[str, Any]:
        async with self._start_lock:
            if self._task and not self._task.done():
                return self.get_state()
            if not self.store.acquire_run():
                return self.get_state()
            try:
                previous = self.get_state()
                if previous.get("inflight_turn") or previous.get("last_verdict") in {"RECOVERY_REQUIRED", "STATE_CORRUPT"}:
                    self.store.release_run()
                    return previous  # Interrupted remote action must be reconciled, never replayed blindly.
                state = self.update_preferences(
                    workspace_path=workspace_path, geo_route=geo_route or "AUTO_SAFE",
                    evidence_rule_enabled=True, objective=objective,
                    authorization_gates=authorization_gates or [], model_id=model_id,
                    reviewer_id="flint-40b-free", review_role=review_role, for_new_run=True,
                )
                paid = state.get("selected_model") == COMMANDCODE_MODEL
                if paid and not valid_paid_budget(paid_budget_usd):
                    raise ValueError("CommandCode requires explicit reported-cost stop threshold 0 < USD <= 1 for this run")
                if not paid and paid_budget_usd is not None:
                    raise ValueError("Paid budget is only supported for the exact authorized CommandCode model")
                ws = Path(state["workspace_path"]).expanduser().resolve()
                old_identity=previous.get("workspace_identity") or {}
                if old_identity.get("kind")=="git-worktree" and str(ws)==old_identity.get("workspace"):
                    raise ValueError("Select the original project for a new run; previous isolated candidate remains intact")
                if not ws.is_dir() or ws == Path.home() or ws == Path(ws.anchor) or ws == self.settings.project_root.resolve():
                    raise ValueError("Select an existing, separate project directory")
                text = checklist_markdown or (objective if "- [" in objective else "")
                items = parse_checklist_markdown(text, enforce_evidence=True, workspace_path=str(ws))
                if not items:
                    items = [ChecklistItem(id="chk-01", text=objective)]
                # Imported checked claims are not trusted. Each run has its own acceptance contract.
                for it in items:
                    it.checked = False
                    it.status = "PENDING"
                    it.evidence = ""
                    it.rejection_reason = ""
                raw = [it.to_dict() for it in items]
                run_id=f"run_{uuid.uuid4().hex[:10]}"
                ws, identity = await prepare_workspace(ws,self.settings.project_root,run_id)
                if not any("::pytest=" in item["text"] for item in raw):
                    testsdir=ws/"tests"
                    candidates=sorted({*testsdir.rglob("test_*.py"),*testsdir.rglob("*_test.py")}) if testsdir.is_dir() else []
                    if 0<len(candidates)<=50:
                        raw.append(ChecklistItem(id=f"chk-auto-{len(raw)+1}",text="Existing technical regression (not proof of objective) ::pytest=tests").to_dict())
                checks = freeze_checks(ws, raw)
                state.update(run_id=run_id, session_id="", workspace_path=str(ws), workspace_identity=identity,
                             checklist=raw, acceptance_checks=checks, current_turn=0, inflight_turn=None,
                             research_context="", max_turns=max(1,min(int(max_turns),200)),
                             last_activity=time.time(), last_heartbeat=time.time(), status="PAUSED",
                             last_verdict="PREFLIGHT", last_message="Checking real OpenCode", evidence_rule_enabled=True, reviewer_id="independent-checks",
                             consecutive_no_progress=0, last_reply="", last_model="", last_cost=0,
                             paid_budget_usd=paid_budget_usd if paid else None, reported_cost_total_usd=0.0,
                             budget_threshold_reached=False, run_model=state.get("selected_model"), last_transport_receipt=None, receipt_ledger_version=1)
                self.store.set_state("loop_state", state)
                geo = self.geo_router.resolve_execution_plan(selected_route=state["geo_route"],objective=objective,
                        turn_index=1,authorization_gates=state.get("authorization_gates",[]))
                if geo.get("risk") == "RED" or (geo.get("requires_gate") and not geo.get("gate_satisfied")):
                    state.update(status="AWAITING_GATE",last_verdict="AWAITING_GEO_GATE",last_message="Authorization gate must be resolved before execution.")
                    self.store.set_state("loop_state",state)
                    self.store.release_run()
                    return state
                state["selected_model"] = await self.executor.preflight(ws, state.get("selected_model"), **({"allow_paid":True} if paid else {}))
                state["run_model"] = state["selected_model"]
                if paid and state["run_model"] != COMMANDCODE_MODEL:
                    raise ValueError("Paid model identity changed during preflight")
                state.update(status="RUNNING",last_verdict="RUNNING",last_message="Real OpenCode, CommandCode explicit reported-cost threshold, no schedule." if paid else "Real OpenCode, FREE_STRICT, no schedule.")
                self.store.set_state("loop_state",state)
                self._stop_requested=False
                self._pause_event.set()
                self._task=asyncio.create_task(self._run_worker(state["run_id"]))
            except CorruptStateError:
                self.store.release_run()
                return self.get_state()
            except (ValueError, RuntimeError, OSError, asyncio.TimeoutError) as exc:
                state=self.get_state()
                if state.get("last_verdict") == "STATE_CORRUPT":
                    self.store.release_run()
                    return state
                state.update(status="STOPPED",last_verdict="PREFLIGHT_BLOCKED",last_message=str(exc),inflight_turn=None)
                self.store.set_state("loop_state",state)
                self.store.release_run()
                return state
            except BaseException:
                self.store.release_run()
                raise
        if wait_for_completion:
            await self._task
        return self.get_state()

    async def pause_loop(self) -> dict[str, Any]:
        """⏸ Pausar."""
        state = self.get_state()
        if state.get("status") == "RUNNING" and self._task and not self._task.done():
            self._pause_event.clear()
            state["status"] = "PAUSED"
            state["last_message"] = "Bucle en pausa. Pulsa Reanudar para continuar desde el último turno verificado."
            self.store.set_state("loop_state", state)
            self.store.log_event("LOOP_PAUSED", state["last_message"], {"run_id": state.get("run_id")})
        return state

    async def resume_loop(self) -> dict[str, Any]:
        state = self.get_state()
        if state.get("status") != "PAUSED":
            return state
        if state.get("inflight_turn") and (not self._task or self._task.done()) or state.get("last_verdict") == "RECOVERY_REQUIRED":
            return state
        if state.get("last_verdict") in {"MAX_TURNS_REACHED", "NO_PROGRESS", "ACCEPTANCE_REVIEW_REQUIRED", "COST_LIMIT_REACHED"}:
            return state  # Explicit new budget/acceptance needed; never silently expand.
        if self._task and not self._task.done():
            state.update(status="RUNNING",last_message="Resumed")
            self.store.set_state("loop_state",state)
            self._pause_event.set()
        elif self.store.acquire_run():
            try:
                paid = state.get("run_model",state.get("selected_model")) == COMMANDCODE_MODEL
                if state.get("selected_model") != state.get("run_model",state.get("selected_model")) or (paid and (not valid_paid_budget(state.get("paid_budget_usd")) or not valid_receipt_cost(state.get("reported_cost_total_usd")) or state["reported_cost_total_usd"]>=state["paid_budget_usd"])):
                    raise ValueError("Cannot resume changed model or exhausted/unauthorized budget")
                await self.executor.preflight(Path(state["workspace_path"]),state["selected_model"], **({"allow_paid":True} if paid else {}))
            except (RuntimeError, ValueError, OSError, asyncio.TimeoutError) as exc:
                state.update(status="STOPPED",last_verdict="PREFLIGHT_BLOCKED",last_message=str(exc))
                self.store.set_state("loop_state",state)
                self.store.release_run()
                return state
            state.update(status="RUNNING",last_message="Resumed from verified turn boundary")
            self.store.set_state("loop_state",state)
            self._stop_requested=False
            self._pause_event.set()
            self._task=asyncio.create_task(self._run_worker(state["run_id"]))
        return state

    async def stop_loop(self) -> dict[str, Any]:
        state=self.get_state()
        if state.get("last_verdict") == "STATE_CORRUPT":
            return state
        if state.get("status")=="RUNNING" and (not self._task or self._task.done()):
            return state
        self._stop_requested=True
        self._pause_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        state=self.get_state()
        if state.get("inflight_turn"):
            state.update(status="STOPPED",last_verdict="RECOVERY_REQUIRED",last_message="Turn interrupted. Inspect workspace and reconcile before starting again.")
        else:
            state.update(status="STOPPED",last_message="Stopped at safe turn boundary")
        self.store.set_state("loop_state",state)
        return state

    def acknowledge_recovery(self, confirmation: str) -> dict[str, Any]:
        state=self.get_state()
        if confirmation!="RECONCILED_WORKSPACE" or state.get("last_verdict")!="RECOVERY_REQUIRED":
            raise ValueError("Inspect workspace and explicitly confirm reconciliation")
        if self._task and not self._task.done() or not self.store.acquire_run():
            raise ValueError("Executor still active")
        try:
            self.store.log_event("RECOVERY_ACKNOWLEDGED","User confirmed workspace reconciliation",{"run_id":state.get("run_id"),"inflight_turn":state.get("inflight_turn")})
            state.update(status="STOPPED",inflight_turn=None,last_verdict="RECOVERY_ACKNOWLEDGED",last_message="Recovery acknowledged; new run only on explicit start.")
            self.store.set_state("loop_state",state)
            return state
        finally:
            self.store.release_run()

    async def heartbeat_check(self) -> None:
        # Never submit a second request while an executor may be running.
        state=self.get_state()
        if state.get("status") == "RUNNING" and self._task and not self._task.done():
            state["last_heartbeat"]=time.time()
            self.store.set_state("loop_state",state)

    @staticmethod
    def _model_failed(reply: str) -> bool:
        # Real provider errors are validated from CLI events. Do not treat
        # implementation discussion or code mentioning HTTP 429 as a failure.
        first = (reply or "").lstrip().lower().splitlines()
        if not first:
            return False
        return first[0].startswith(("free usage limit", "usage limit", "model not found",
            "authentication token is invalid", "unauthorized", "provider.auth:", "rate limit:",
            "http error 429", "http error 402"))

    async def _run_worker(self, run_id: str) -> None:
        try:
            while not self._stop_requested:
                await self._pause_event.wait()
                state=self.get_state()
                if state.get("run_id") != run_id or state.get("status") != "RUNNING":
                    return
                paid = state.get("run_model",state.get("selected_model")) == COMMANDCODE_MODEL
                if state.get("selected_model") != state.get("run_model",state.get("selected_model")):
                    raise RuntimeError("Run model identity changed")
                if state.get("receipt_ledger_version") == 1:
                    ledger = self.store.list_transport_receipts(run_id)
                    ledger_total = sum(r["cost"] for r in ledger)
                    if (state.get("inflight_turn") or len(ledger) != state["current_turn"]
                            or not valid_receipt_cost(state.get("reported_cost_total_usd"))
                            or abs(ledger_total - state["reported_cost_total_usd"]) > 1e-10):
                        state.update(status="STOPPED", last_verdict="RECOVERY_REQUIRED",
                                     last_message="Transport receipt ledger and state disagree; reconcile before dispatch.")
                        self.store.set_state("loop_state",state)
                        return
                if paid:
                    if not valid_paid_budget(state.get("paid_budget_usd")) or not valid_receipt_cost(state.get("reported_cost_total_usd")):
                        raise RuntimeError("Paid authorization or cost records invalid")
                    if state["reported_cost_total_usd"] >= state["paid_budget_usd"]:
                        state.update(status="PAUSED",last_verdict="COST_LIMIT_REACHED",last_message="Reported-cost threshold reached; no new model turn.",budget_threshold_reached=True)
                        self.store.set_state("loop_state",state)
                        return
                turn=int(state["current_turn"])+1
                if turn>int(state["max_turns"]):
                    state.update(status="PAUSED",last_verdict="MAX_TURNS_REACHED",last_message="Budget exhausted. No silent expansion.")
                    self.store.set_state("loop_state",state)
                    return
                plan=self.compile_full_objective(turn_override=turn)["geo_plan"]
                if plan.get("risk")=="RED" or (plan.get("requires_gate") and not plan.get("gate_satisfied")):
                    state.update(status="AWAITING_GATE",last_verdict="AWAITING_GEO_GATE",last_message="Blocked by GEO gate")
                    self.store.set_state("loop_state",state)
                    return
                ws=Path(state["workspace_path"]).resolve()
                checks=state["acceptance_checks"]
                protected=sorted({name for c in checks for name in c.get("protected",{})})
                before=await verify_checks(ws,checks)
                before_sig=await asyncio.to_thread(progress_signature,ws)
                current=self.get_state()
                if current.get("status")=="PAUSED":
                    continue
                if current.get("status")!="RUNNING" or current.get("run_id")!=run_id:
                    return
                state=current
                prompt=(self.compile_full_objective(turn_override=turn)["compiled_prompt"] +
                        "\nWork only in this project. No external actions, no publication, no credentials. "
                        "Use actual file tools. Do not edit independent tests or their configuration. "
                        "Contestador runs acceptance checks independently. Claims of success do not count. If the objective has no mapped acceptance, implement the requested scope then propose concrete independent acceptance cases during VALIDATE. "
                        "If a check fails, repair implementation; if blocked report BLOCKED. "
                        "\nLatest verified checks: "+str(before)+"\nPrevious turn: "+state.get("last_reply","")[-5000:])
                phase=plan["active_phase"]
                if state["geo_route"]=="AUTO_SAFE" and "CODE" in plan["pipeline"]:
                    phase = "AUDIT" if turn==1 else "PLAN" if turn==2 else "CODE" if turn%2 else "VALIDATE"
                    prompt += "\nEnforced autonomous phase: "+phase

                # Persist the reservation BEFORE invoking a real agent. A crash is indeterminate.
                state.update(inflight_turn=turn,current_turn=turn,active_phase=phase,last_activity=time.time())
                self.store.set_state("loop_state",state)
                result=await self.executor.send(ws,state["selected_model"],prompt,run_id,turn,
                                               phase not in {"CODE","BUILD"},protected, **({"allow_paid":True} if paid else {}))
                cost=result.get("cost")
                if not valid_receipt_cost(cost) or (not paid and cost != 0):
                    raise RuntimeError("Unconfirmed or unauthorized cost receipt")
                self.store.record_transport_receipt(run_id, turn, result)
                latest_cost=self.get_state()
                if latest_cost.get("run_id")!=run_id or latest_cost.get("inflight_turn")!=turn:
                    raise RuntimeError("Run identity changed before receipt")
                total=latest_cost.get("reported_cost_total_usd",0.0)+cost
                latest_cost.update(reported_cost_total_usd=total,last_cost=cost,
                    budget_threshold_reached=bool(paid and total>=latest_cost["paid_budget_usd"]),
                    last_transport_receipt={"turn":turn,"session_id":result["session_id"],"cost":cost,"model":result["model_used"]})
                self.store.set_state("loop_state",latest_cost)
                receipt=await verify_checks(ws,checks)
                after_sig=await asyncio.to_thread(progress_signature,ws)
                latest=self.get_state()
                if latest.get("run_id")!=run_id:
                    raise RuntimeError("Run identity changed")
                verified=0
                for item in latest["checklist"]:
                    verdict=receipt.get(item["id"],{"ok":False,"detail":"No acceptance"})
                    item.update(checked=verdict["ok"],evidence=verdict["detail"],status="VERIFIED_WITH_EVIDENCE" if verdict["ok"] else "PENDING")
                    verified+=int(verdict["ok"])
                all_verified=bool(checks) and verified==len(checks)
                independent=any(c["kind"]=="pytest" for c in checks)
                completed=all_verified and independent and (phase=="VALIDATE" or state["geo_route"]!="AUTO_SAFE" and phase in {"CODE","BUILD"})
                blocked=bool(self._model_failed(result["reply"])) or result["reply"].lstrip().upper().startswith("BLOCKED")
                no_progress = int(latest.get("consecutive_no_progress",0))+1 if before==receipt and before_sig is not None and before_sig==after_sig and phase in {"CODE","BUILD","VALIDATE"} else 0
                verdict="PASS_COMPLETE" if completed else "CONTINUE"
                if blocked: verdict="AGENT_BLOCKED"
                elif phase=="VALIDATE" and any(c["kind"]=="manual" for c in checks) and all(receipt[c["id"]]["ok"] for c in checks if c["kind"]!="manual"):
                    verdict="ACCEPTANCE_REVIEW_REQUIRED"
                elif all_verified and not independent: verdict="ACCEPTANCE_REVIEW_REQUIRED"
                elif state["geo_route"]=="AUTO_SAFE" and "CODE" not in plan["pipeline"] and turn>=len(plan["pipeline"]):
                    verdict="ACCEPTANCE_REVIEW_REQUIRED"
                elif paid and latest.get("budget_threshold_reached") and not completed: verdict="COST_LIMIT_REACHED"
                elif no_progress>=6: verdict="NO_PROGRESS"
                complete=verdict=="PASS_COMPLETE"
                cont=verdict=="CONTINUE"
                self.store.add_turn(run_id,turn,plan["effective_route"],phase,result["model_used"],prompt,result["reply"],cont,verdict if not cont else "")
                self.store.add_review(run_id,turn,"independent-checks",verdict,plan.get("risk","GREEN"),verified,len(checks)-verified,0,
                                      f"{verified}/{len(checks)} independently checked; {verdict}",
                                      {"checks":receipt,"transport":result["mode"],"session_id":result["session_id"],"cost":result["cost"]})
                latest.update(inflight_turn=None,last_activity=time.time(),session_id=result["session_id"],
                              last_model=result["model_used"],last_cost=result["cost"],last_reply=result["reply"][-6000:],
                              last_verdict=verdict,last_message=f"{verified}/{len(checks)} checks; {verdict}",
                              consecutive_no_progress=no_progress)
                if self._stop_requested:
                    latest["status"]="STOPPED"
                elif complete:
                    latest["status"]="COMPLETED"
                elif not cont:
                    latest["status"]="PAUSED" if verdict in {"NO_PROGRESS","ACCEPTANCE_REVIEW_REQUIRED","COST_LIMIT_REACHED"} else "STOPPED"
                self.store.set_state("loop_state",latest)
                if not cont or self._stop_requested:
                    return
                await asyncio.sleep(.15)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            state=self.get_state()
            if state.get("last_verdict") == "STATE_CORRUPT":
                return
            state.update(status="STOPPED",last_verdict="RECOVERY_REQUIRED" if state.get("inflight_turn") else "EXECUTOR_ERROR",
                         last_message=f"Execution unconfirmed: {type(exc).__name__}: {exc}")
            self.store.set_state("loop_state",state)
        finally:
            self.store.release_run()
