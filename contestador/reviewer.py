"""Revisor independiente (`flint-40b-free`) con auditoría determinista Anti-Goodhart de evidencia."""

from __future__ import annotations

import re
from typing import Any


class FlintReviewer:
    """Evalúa cada turno del bucle antes de autorizar `<continúa>` o aceptar completitud."""

    def __init__(self, reviewer_model: str = "flint-40b-free"):
        self.reviewer_model = reviewer_model

    def review_turn(
        self,
        *,
        assistant_reply: str,
        geo_plan: dict[str, Any],
        reconciliation: dict[str, Any],
        evidence_rule_enabled: bool,
    ) -> dict[str, Any]:
        text = assistant_reply or ""
        rejected_count = int(reconciliation.get("rejected_count", 0))
        verified_count = int(reconciliation.get("verified_count", 0))
        pending_count = int(reconciliation.get("pending_count", 0))
        risk = geo_plan.get("risk", "GREEN")

        asks_gate = bool(
            re.search(r"AUTHORIZE_GEO_[A-Z_]+", text)
            or re.search(r"\b(?:necesito\s+autorizaci[oó]n|confirmaci[oó]n\s+humana)\b", text, re.IGNORECASE)
        )
        reported_blocker = bool(re.search(r"\b(?:BLOCKED|BLOQUEADO|ERROR_CRITICO)\b", text))
        claimed_complete = bool(re.search(r"\b(?:LOOP_COMPLETE|OBJETIVO_COMPLETADO)\b", text))

        if geo_plan.get("escalated_to_red") and not geo_plan.get("gate_satisfied"):
            return {
                "reviewer_model": self.reviewer_model,
                "verdict": "HALT_RED_REVIEW",
                "risk_level": "RED",
                "should_auto_continue": False,
                "auto_continue_message": "",
                "verified_count": verified_count,
                "pending_count": pending_count,
                "rejected_count": rejected_count,
                "summary": (
                    f"[{self.reviewer_model}] Detenido en RED_REVIEW (riesgo RED). "
                    "Se requiere revisión humana y gate literal antes de ejecutar cambios."
                ),
            }

        if reported_blocker:
            return {
                "reviewer_model": self.reviewer_model,
                "verdict": "HALT_BLOCKER",
                "risk_level": risk,
                "should_auto_continue": False,
                "auto_continue_message": "",
                "verified_count": verified_count,
                "pending_count": pending_count,
                "rejected_count": rejected_count,
                "summary": f"[{self.reviewer_model}] El agente reportó un bloqueo explícito; auto-continue detenido.",
            }

        if asks_gate and not geo_plan.get("gate_satisfied"):
            return {
                "reviewer_model": self.reviewer_model,
                "verdict": "AWAITING_GEO_GATE",
                "risk_level": risk,
                "should_auto_continue": False,
                "auto_continue_message": "",
                "verified_count": verified_count,
                "pending_count": pending_count,
                "rejected_count": rejected_count,
                "summary": f"[{self.reviewer_model}] El agente solicitó autorización de puerta GEO; esperando al usuario.",
            }

        # Si violó la regla de evidencia marcando [x] sin prueba empírica
        if evidence_rule_enabled and rejected_count > 0:
            rejected_titles = ", ".join(it["text"][:45] for it in reconciliation.get("rejected_items", [])[:3])
            return {
                "reviewer_model": self.reviewer_model,
                "verdict": "REJECT_NO_EVIDENCE",
                "risk_level": "YELLOW" if risk == "GREEN" else risk,
                "should_auto_continue": True,
                "auto_continue_message": (
                    "<continúa>\n"
                    f"[REVISOR {self.reviewer_model} — RECHAZO POR FALTA DE EVIDENCIA]\n"
                    f"Se revirtieron {rejected_count} ítem(s) de [x] a [ ] ({rejected_titles}).\n"
                    "REGLA ACTIVA: Cada ítem pasa a [x] SOLO con evidencia verificable:\n"
                    "- [x] <ítem> — EVIDENCIA: cmd='<comando>' | exit=0 | ref='<archivo:línea>' | obs='<resultado>'"
                ),
                "verified_count": verified_count,
                "pending_count": pending_count,
                "rejected_count": rejected_count,
                "summary": (
                    f"[{self.reviewer_model}] REJECT_NO_EVIDENCE: revertidos {rejected_count} ítem(s) marcados [x] "
                    "sin prueba verificable. Se solicita evidencia empírica en el siguiente turno."
                ),
            }

        if pending_count > 0:
            return {
                "reviewer_model": self.reviewer_model,
                "verdict": "CONTINUE_APPROVED",
                "risk_level": risk,
                "should_auto_continue": True,
                "auto_continue_message": "<continúa>",
                "verified_count": verified_count,
                "pending_count": pending_count,
                "rejected_count": 0,
                "summary": (
                    f"[{self.reviewer_model}] Progreso validado ({verified_count} verificados con evidencia, "
                    f"{pending_count} pendientes). Auto-continue '<continúa>' autorizado."
                ),
            }

        if claimed_complete or verified_count > 0:
            return {
                "reviewer_model": self.reviewer_model,
                "verdict": "PASS_COMPLETE",
                "risk_level": risk,
                "should_auto_continue": False,
                "auto_continue_message": "",
                "verified_count": verified_count,
                "pending_count": 0,
                "rejected_count": 0,
                "summary": (
                    f"[{self.reviewer_model}] PASS: Objetivo completado con {verified_count} ítem(s) "
                    "respaldados por evidencia verificable."
                ),
            }

        return {
            "reviewer_model": self.reviewer_model,
            "verdict": "PASS_SINGLE_TURN",
            "risk_level": risk,
            "should_auto_continue": False,
            "auto_continue_message": "",
            "verified_count": verified_count,
            "pending_count": 0,
            "rejected_count": 0,
            "summary": f"[{self.reviewer_model}] Turno completado sin trabajo pendiente detectado.",
        }
