"""Enrutador GEO Control Plane optimizado y activo por defecto (`AUTO_SAFE`)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from .config import Settings

RED_RISK_PATTERNS = re.compile(
    r"\b(?:grub|efi|uefi|initramfs|mkinitcpio|dracut|kernel|vmlinuz|diskpart|fdisk|mkfs|"
    r"rm\s+-rf\s+/|format\s+[c-z]:|nvidia-smi|xorg|wayland\s+display\s+manager|"
    r"/etc/sudoers|systemctl\s+(?:mask|disable)|borrar\s+credenciales|emptytrash)\b",
    re.IGNORECASE,
)

DIVERGE_PATTERNS = re.compile(
    r"\b(?:diverge|divergente|no\s+lineal|ortogonal|xprize|invent[oa]s?|disruptiv[oa]|"
    r"tres\s+alternativas|explorar\s+ideas)\b",
    re.IGNORECASE,
)

AUDIT_ONLY_PATTERNS = re.compile(
    r"^\s*(?:audita|auditar|audit|inspecciona|revisa\s+sin\s+tocar|solo\s+lectura|read-only)\b",
    re.IGNORECASE,
)

PLAN_ONLY_PATTERNS = re.compile(
    r"^\s*(?:planifica|planificar|diseña\s+el\s+plan|traza\s+un\s+plan)\b",
    re.IGNORECASE,
)


class GeoRouter:
    """Gestiona rutas GEO, clasificación automática de riesgo y puertas literales AUTHORIZE_GEO_*."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.config = settings.load_json_config("geo_routes.json")
        self.manifest = self._load_manifest(settings.project_root / "GEO-MANIFEST.yaml")
        self.routes: dict[str, dict[str, Any]] = self.config.get("routes", {})
        self.default_route: str = self.config.get("default_route", "AUTO_SAFE")

    @staticmethod
    def _load_manifest(path: Path) -> dict[str, Any]:
        if not path.is_file():
            return {}
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    def normalize_route(self, route: str | None) -> str:
        if not route:
            return self.default_route
        clean = route.strip().upper()
        if clean in {"NINGUNA", "NONE", "OFF"}:
            return "NINGUNA" if self.config.get("allow_none_override", True) else self.default_route
        if clean in self.routes:
            return clean
        return self.default_route

    def resolve_execution_plan(
        self,
        selected_route: str | None,
        objective: str,
        turn_index: int = 1,
        authorization_gates: list[str] | None = None,
    ) -> dict[str, Any]:
        """Determina la ruta efectiva, fase del turno, nivel de riesgo, modelo gratuito y puertas GEO."""
        norm_route = self.normalize_route(selected_route)
        gates_present = set(authorization_gates or [])
        # Extraer también puertas literales escritas directamente dentro del objetivo
        for found_gate in re.findall(r"AUTHORIZE_GEO_[A-Z_]+", objective or ""):
            gates_present.add(found_gate)

        # 1. Interceptación incondicional de riesgo RED (incluso si el usuario eligió otra ruta)
        if RED_RISK_PATTERNS.search(objective or ""):
            red_meta = self.routes["RED_REVIEW"]
            required_gate = red_meta.get("gate_token", "AUTHORIZE_GEO_GRAPHICS_STACK_PHASE")
            gate_ok = required_gate in gates_present
            return {
                "selected_route": norm_route,
                "effective_route": "RED_REVIEW",
                "active_phase": "RED_REVIEW",
                "pipeline": ["RED_REVIEW"],
                "risk": "RED",
                "escalated_to_red": True,
                "read_only": True,
                "requires_gate": True,
                "required_gate_token": required_gate,
                "gate_satisfied": gate_ok,
                "recommended_model": red_meta["recommended_model"],
                "perplexity_mode": red_meta["perplexity_mode"],
                "directive": (
                    "[GEO RED_REVIEW — ESCALADO AUTOMÁTICO POR RIESGO RED]\n"
                    "Se detectaron términos de sistema crítico/arranque/drivers/borrado destructivo.\n"
                    "PROHIBIDO ejecutar comandos mutantes. Entrega obligatoriamente matriz:\n"
                    "RISK: RED | COMPATIBILITY | EXPECTED IMPACT | REVERSIBILITY | BACKUP REQUIRED | ROLLBACK | "
                    "AUTHORITATIVE SOURCES | UNRESOLVED QUESTIONS."
                ),
            }

        if norm_route == "NINGUNA":
            return {
                "selected_route": "NINGUNA",
                "effective_route": "NINGUNA",
                "active_phase": "DIRECT",
                "pipeline": ["DIRECT"],
                "risk": "YELLOW",
                "escalated_to_red": False,
                "read_only": False,
                "requires_gate": False,
                "required_gate_token": None,
                "gate_satisfied": True,
                "recommended_model": "deepseek-v4.1-flash-free",
                "perplexity_mode": "off",
                "directive": "[RUTA GEO DESACTIVADA EXPLÍCITAMENTE POR USUARIO — MODO DIRECTO]",
            }

        # 2. Optimización inteligente cuando está en AUTO_SAFE (activa por defecto)
        effective_route = norm_route
        if norm_route == "AUTO_SAFE":
            if DIVERGE_PATTERNS.search(objective or ""):
                pipeline = ["DIVERGE", "PLAN", "VALIDATE"]
            elif AUDIT_ONLY_PATTERNS.search(objective or ""):
                pipeline = ["AUDIT"]
            elif PLAN_ONLY_PATTERNS.search(objective or ""):
                pipeline = ["AUDIT", "PLAN"]
            else:
                pipeline = ["AUDIT", "PLAN", "CODE", "VALIDATE"]
            phase_idx = min(max(turn_index - 1, 0), len(pipeline) - 1)
            active_phase = pipeline[phase_idx]
            phase_meta = self.routes.get(active_phase, self.routes["AUTO_SAFE"])
            return {
                "selected_route": "AUTO_SAFE",
                "effective_route": "AUTO_SAFE",
                "active_phase": active_phase,
                "pipeline": pipeline,
                "risk": phase_meta.get("risk", "GREEN"),
                "escalated_to_red": False,
                "read_only": active_phase in {"AUDIT", "PLAN", "VALIDATE", "DIVERGE"},
                "requires_gate": False,
                "required_gate_token": None,
                "gate_satisfied": True,
                "recommended_model": phase_meta.get("recommended_model", "deepseek-v4.1-flash-free"),
                "perplexity_mode": phase_meta.get("perplexity_mode", "auto_on_uncertainty"),
                "directive": (
                    f"[GEO CONTROL PLANE — RUTA ACTIVA POR DEFECTO: AUTO_SAFE | FASE TURNO {turn_index}: {active_phase}]\n"
                    f"Pipeline gobernado: {' -> '.join(pipeline)} | Riesgo actual: {phase_meta.get('risk', 'GREEN')}\n"
                    f"Modelo gratuito óptimo sugerido (Expert Router): {phase_meta.get('recommended_model')}\n"
                    f"Instrucción de fase: {phase_meta.get('description')}"
                ),
            }

        # 3. Ruta explícita seleccionada en Caja de herramientas (AUDIT, PLAN, CODE, VALIDATE, DIVERGE, RED_REVIEW)
        meta = self.routes[norm_route]
        pipeline = meta.get("pipeline", [norm_route])
        phase_idx = min(max(turn_index - 1, 0), len(pipeline) - 1)
        active_phase = pipeline[phase_idx]
        req_gate = bool(meta.get("requires_gate", False))
        gate_token = meta.get("gate_token")
        # En VALIDATE permitimos ejecución no destructiva si viene lanzada desde el botón Iniciar del usuario,
        # para CODE y RED_REVIEW verificamos el gate literal o auto-autorización explícita en la UI.
        gate_ok = (not req_gate) or (gate_token in gates_present) or (norm_route == "VALIDATE")

        return {
            "selected_route": norm_route,
            "effective_route": norm_route,
            "active_phase": active_phase,
            "pipeline": pipeline,
            "risk": meta.get("risk", "GREEN"),
            "escalated_to_red": norm_route == "RED_REVIEW",
            "read_only": bool(meta.get("read_only", False)),
            "requires_gate": req_gate,
            "required_gate_token": gate_token,
            "gate_satisfied": gate_ok,
            "recommended_model": meta.get("recommended_model", "deepseek-v4.1-flash-free"),
            "perplexity_mode": meta.get("perplexity_mode", "off"),
            "directive": (
                f"[GEO CONTROL PLANE — RUTA SELECCIONADA: {norm_route} | FASE: {active_phase} | RIESGO: {meta.get('risk')}]\n"
                f"Modelo gratuito asignado (Expert Router): {meta.get('recommended_model')}\n"
                f"Directiva: {meta.get('description')}"
                + (
                    f"\nGate requerido: {gate_token} ({'AUTORIZADO' if gate_ok else 'PENDIENTE DE CONFIRMACIÓN LITERAL'})"
                    if gate_token
                    else ""
                )
            ),
        }
