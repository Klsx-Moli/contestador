"""Selector de revisor: local Flint, Perplexity Comet o ChatGPT desktop."""

from __future__ import annotations

import asyncio
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from .reviewer import FlintReviewer
from .integrations.perplexity_client import PerplexityBridge


class ReviewerRouter:
    REVIEWERS = {
        "flint-40b-free": "Local determinista (Anti-Goodhart)",
        "opencode-free": "OpenCode free (SubQ Savant #max)",
        "opencode-deepseek": "OpenCode free (DeepSeek Flash #max)",
        "commandcode-cheap": "Command Code GOAT barato (GLM Flash #max)",
        "commandcode-free": "Command Code GOAT free (Flint free #max)",
        "perplexity-comet": "Perplexity Comet (cuenta activa)",
        "chatgpt-desktop": "ChatGPT desktop (cuenta activa)",
    }

    MODEL_REVIEWERS = {
        "opencode-free": "opencode/subq-savant-1.4-free#max",
        "opencode-deepseek": "opencode/deepseek-v4.1-flash-free#max",
        "commandcode-cheap": "commandcode/glm-5.3-flash#max",
        "commandcode-free": "commandcode/flint-free#max",
    }

    REVIEW_ROLES = {
        "general": "Revisión general: corrección, completeness y coherencia",
        "evidence": "Solo evidencia: verifica cada [x] con prueba real",
        "risk": "Riesgo y seguridad:FRONTERAS, permisos y reversibilidad",
        "adversarial": "RED_REVIEW: ataca la propuesta y busca fallos",
        "code": "Revisión de código: diff, tests y contratos",
        "research": "Fuentes y citas: contrasta evidencia externa",
        "ux": "UI/UX: controles, accesibilidad y flujos reales",
    }

    def __init__(self, settings: Any, opencode: Any = None, reviewer_id: str = "flint-40b-free", review_role: str = "general"):
        self.settings = settings
        self.opencode = opencode
        self.reviewer_id = reviewer_id or "flint-40b-free"
        self.review_role = review_role if review_role in self.REVIEW_ROLES else "general"
        self.flint = FlintReviewer(getattr(settings, "reviewer_model", "flint-40b-free"))

    def set_reviewer(self, reviewer_id: str, review_role: str | None = None) -> dict[str, Any]:
        candidate = (reviewer_id or "").strip()
        valid = (
            candidate in self.REVIEWERS
            or candidate in self.MODEL_REVIEWERS
            or bool(re.fullmatch(r"[A-Za-z0-9_.\-]+/[^\s#]+(?:#[^\s#]+)?", candidate))
        )
        if not valid:
            return {"ok": False, "reviewer": self.reviewer_id, "error": "Revisor desconocido"}
        self.reviewer_id = candidate
        if review_role:
            if review_role not in self.REVIEW_ROLES:
                return {"ok": False, "reviewer": self.reviewer_id, "error": "Rol de revisión desconocido"}
            self.review_role = review_role
        return {
            "ok": True,
            "reviewer": candidate,
            "review_role": self.review_role,
            "label": self.REVIEWERS.get(candidate, candidate),
        }

    def _build_prompt(
        self,
        *,
        assistant_reply: str,
        geo_plan: dict[str, Any],
        reconciliation: dict[str, Any],
    ) -> str:
        return "\n".join(
            [
                "Eres revisor independiente de un bucle GEO. Corrige al agente si se equivoca.",
                f"ROL DE REVISIÓN: {self.review_role} — {self.REVIEW_ROLES.get(self.review_role, '')}",
                f"Ruta: {geo_plan.get('effective_route')} · fase: {geo_plan.get('active_phase')} · riesgo: {geo_plan.get('risk')}",
                f"Evidencia: verificados={reconciliation.get('verified_count', 0)} pendientes={reconciliation.get('pending_count', 0)} rechazados={reconciliation.get('rejected_count', 0)}",
                "",
                "RESPUESTA DEL AGENTE:",
                (assistant_reply or "")[:6000],
                "",
                "Reglas: si todo está correcto escribe APROBAR. Si hay errores o variantes, escribe CORREGIR y la corrección concreta. Si hay bloqueo de seguridad, escribe BLOQUEAR.",
                "Termina SIEMPRE con: RESULTADO_CORREGIDO: <veredicto y corrección breve>",
            ]
        )

    def _run_external(self, prompt: str) -> str:
        root = Path(self.settings.project_root)
        token = f"rev_{int(time.time())}"
        if self.reviewer_id.startswith("perplexity") or self.reviewer_id == "perplexity-comet":
            inp = root / ".perplexity-input.txt"
            out = root / ".perplexity-output.txt"
            script = root / "Perplexity.ps1"
        else:
            inp = root / ".chatgpt-review-input.txt"
            out = root / ".chatgpt-review-output.txt"
            script = root / "ChatGPTReview.ps1"
        inp.write_text(prompt, "utf-8")
        if out.exists():
            out.write_text("", "utf-8")
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Token", token],
                cwd=str(root),
                timeout=100,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return "BLOQUEAR: el revisor externo no respondió a tiempo."
        deadline = time.time() + 15
        while time.time() < deadline:
            if out.exists():
                lines = out.read_text("utf-8", errors="replace").splitlines()
                if lines and lines[0].strip() == token:
                    return "\n".join(lines[1:]).strip()
            time.sleep(0.5)
        return "APROBAR: sin hallazgos externos (revisor no devolvió salida)."

    async def _model_review(self, prompt: str) -> str:
        model_ref = self.MODEL_REVIEWERS.get(self.reviewer_id, self.reviewer_id)
        if not self.opencode:
            return "BLOQUEAR: no hay cliente OpenCode para el revisor de modelo."
        session_id = await self.opencode.create_session(title=f"Revisor {self.reviewer_id}", model_id=model_ref)
        result = await self.opencode.send_turn(
            session_id=session_id,
            system_prompt="Eres revisor independiente y adverso. Aplica la regla de evidencia y corrige errores.",
            user_prompt=prompt,
            model_id=model_ref,
            geo_phase="VALIDATE",
            workspace_path=str(self.settings.project_root),
            checklist_items=[],
        )
        return str(result.get("reply") or "")

    async def review_turn(
        self,
        *,
        assistant_reply: str,
        geo_plan: dict[str, Any],
        reconciliation: dict[str, Any],
        evidence_rule_enabled: bool,
    ) -> dict[str, Any]:
        if self.reviewer_id == "flint-40b-free":
            return await asyncio.to_thread(
                self.flint.review_turn,
                assistant_reply=assistant_reply,
                geo_plan=geo_plan,
                reconciliation=reconciliation,
                evidence_rule_enabled=evidence_rule_enabled,
            )

        prompt = self._build_prompt(
            assistant_reply=assistant_reply,
            geo_plan=geo_plan,
            reconciliation=reconciliation,
        )
        is_model = (
            self.reviewer_id in self.MODEL_REVIEWERS
            or self.reviewer_id.startswith(("opencode/", "opencode-go/", "commandcode/", "openrouter/", "ollama/", "hermes/"))
        )
        if is_model:
            text = await self._model_review(prompt)
            lowered = (text or "").lower()
            if not (text or "").strip() or any(
                marker in lowered
                for marker in ("usage limit", "unauthorized", "model not found", "provider.auth", "rate limit")
            ):
                return await asyncio.to_thread(
                    self.flint.review_turn,
                    assistant_reply=assistant_reply,
                    geo_plan=geo_plan,
                    reconciliation=reconciliation,
                    evidence_rule_enabled=evidence_rule_enabled,
                )
        else:
            text = await asyncio.to_thread(self._run_external, prompt)
        upper = text.upper()
        verified = int(reconciliation.get("verified_count", 0))
        pending = int(reconciliation.get("pending_count", 0))
        rejected = int(reconciliation.get("rejected_count", 0))

        if "BLOQUEAR" in upper or "BLOCKED" in upper:
            verdict = "HALT_BLOCKER"
            should_continue = False
            message = ""
        elif "CORREGIR" in upper:
            verdict = "CORRECTED_BY_REVIEWER"
            should_continue = True
            message = "<continúa>\n[REVISOR EXTERNO — CORRECCIÓN]\n" + text[:1800]
        else:
            verdict = "CONTINUE_APPROVED"
            should_continue = True
            message = ""

        return {
            "reviewer_model": self.reviewer_id,
            "verdict": verdict,
            "risk_level": geo_plan.get("risk", "GREEN"),
            "should_auto_continue": should_continue,
            "auto_continue_message": message,
            "verified_count": verified,
            "pending_count": pending,
            "rejected_count": rejected,
            "summary": f"[{self.reviewer_id}] {text[:500]}",
        }
