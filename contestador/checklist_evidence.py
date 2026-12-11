"""Regla activa en 3 capas: cada ítem de checklist pasa a [x] SOLO con evidencia verificable.

Capas:
1. Sistema del Agente (`build_agent_system_evidence_rule`)
2. Prompt del Bucle + Enforcer Anti-Goodhart (`build_loop_prompt_evidence_section` y `reconcile_checklist_with_evidence`)
3. Opción interactiva en la Web (`evidence_rule_enabled` persistida y auditada en tiempo real)
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

CHECKLIST_LINE_RE = re.compile(
    r"^(?P<indent>\s*)(?:[-*+]|\d+\.)\s*\[(?P<mark>[ xX])\]\s*(?P<body>.+?)\s*$"
)

EVIDENCE_SPLIT_RE = re.compile(
    r"\s*(?:—|--|\||->)\s*EVIDENCIA\s*:\s*(?P<ev>.+)$",
    re.IGNORECASE,
)

INLINE_EVIDENCE_HINT_RE = re.compile(
    r"(?:\bcmd\s*=|\bexit\s*=\s*0\b|\bref\s*=|\bobs\s*=|"
    r"\bpassed\b|\bRESULT\s+PASS\b|\bBOUND\s*=\s*\d+|"
    r"https?://[^\s)]+|[A-Za-z0-9_./\-]+\.(?:py|js|mjs|ts|tsx|json|yaml|yml|md|html|css):\d+)",
    re.IGNORECASE,
)

FILE_REF_RE = re.compile(
    r"(?P<path>[A-Za-z0-9_./\-]+\.(?:py|js|mjs|ts|tsx|json|yaml|yml|md|html|css|sh|bat))(?::(?P<line>\d+))?"
)


@dataclass
class ChecklistItem:
    id: str
    text: str
    checked: bool = False
    evidence: str = ""
    status: str = "PENDING"  # PENDING | VERIFIED_WITH_EVIDENCE | REJECTED_NO_EVIDENCE | UNVERIFIED_ALLOWED
    rejection_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        mark = "x" if self.checked else " "
        if self.evidence:
            return f"- [{mark}] {self.text} — EVIDENCIA: {self.evidence}"
        return f"- [{mark}] {self.text}"


def build_agent_system_evidence_rule(enabled: bool = True) -> str:
    """Sitio 1: Instrucción inyectada en el sistema del agente."""
    if not enabled:
        return (
            "REGLA DE CHECKLIST (MODO FLEXIBLE): Actualiza [ ] a [x] al completar cada ítem, "
            "indicando brevemente qué se hizo."
        )
    return (
        "REGLA ACTIVA OBLIGATORIA (SITIO 1 - SISTEMA DEL AGENTE):\n"
        "Cada ítem de cualquier checklist pasa de [ ] a [x] SOLO CON EVIDENCIA VERIFICABLE.\n"
        "Formato obligatorio al cerrar un ítem:\n"
        "- [x] <texto exacto del ítem> — EVIDENCIA: cmd='<comando ejecutado>' | exit=0 | "
        "ref='<archivo:línea o URL citada>' | obs='<resultado real observado>'\n"
        "Prohibido marcar [x] por intención, lectura parcial o promesa futura. "
        "Todo [x] sin evidencia verificable será revertido automáticamente a [ ] por Contestador."
    )


def build_loop_prompt_evidence_section(
    items: list[ChecklistItem],
    enabled: bool = True,
) -> str:
    """Sitio 2: Contrato inyectado en cada turno del prompt del bucle."""
    if not items:
        if not enabled:
            return ""
        return (
            "\n[CONTRATO DE EVIDENCIA DEL BUCLE — ACTIVO]\n"
            "Si creas o actualizas una checklist durante este objetivo, recuerda: "
            "cada ítem pasa a [x] SOLO con evidencia verificable "
            "(cmd='...' | exit=0 | ref='archivo:línea' | obs='...').\n"
        )

    lines = [
        "\n[CHECKLIST ACTIVA DEL BUCLE]",
        (
            "REGLA EN VIGOR (SITIO 2 - PROMPT DEL BUCLE): "
            "Cada ítem pasa a [x] SOLO con evidencia real comprobable. "
            "Los ítems marcados [x] sin bloque 'EVIDENCIA:' válido serán revertidos a [ ]."
            if enabled
            else "Modo sin bloqueo estricto de evidencia."
        ),
    ]
    verified = [item for item in items if item.checked]
    pending = [item for item in items if not item.checked]
    shown = verified[:8] + pending[:22]
    lines.insert(1, f"(Resumen: {len(verified)} verificados, {len(pending)} pendientes, {len(items)} total. Se muestran los próximos ítems.)")
    for item in shown:
        lines.append(item.to_markdown())
    omitted = len(items) - len(shown)
    if omitted > 0:
        lines.append(f"- ... y {omitted} ítem(s) más. Consulta el estado completo en la aplicación; no los reenvíes todos en el prompt.")
    return "\n".join(lines) + "\n"


def validate_evidence_string(
    evidence: str,
    full_line_body: str = "",
    workspace_path: str | None = None,
) -> tuple[bool, str]:
    """Valida determinísticamente si una cadena aporta evidencia observable y no trivial."""
    candidate = (evidence or "").strip()
    if not candidate:
        # Comprobar si puso evidencia entre paréntesis al final sin la etiqueta literal EVIDENCIA:
        paren_match = re.search(r"\(([^()]{10,})\)\s*$", full_line_body)
        if paren_match and INLINE_EVIDENCE_HINT_RE.search(paren_match.group(1)):
            candidate = paren_match.group(1).strip()

    if len(candidate) < 8:
        return False, "Falta bloque EVIDENCIA verificable (mínimo comando, exit=0, archivo:línea o cita URL)."

    # Rechazar frases vacías o placeholders típicos de alucinación
    placeholder_re = re.compile(
        r"^(?:hecho|listo|ok|completado|done|pendiente|todo|n/a|none|sin evidencia|por verificar)\.?$",
        re.IGNORECASE,
    )
    if placeholder_re.match(candidate):
        return False, f"Texto '{candidate}' no constituye evidencia empírica."

    if not INLINE_EVIDENCE_HINT_RE.search(candidate):
        return (
            False,
            "La evidencia debe incluir al menos un indicador observable (cmd=, exit=0, ref=archivo:línea, passed, BOUND= o URL).",
        )

    # Si referencia un archivo relativo dentro del workspace y dice explícitamente ref='ruta', comprobar si existe cuando aplique
    if workspace_path:
        ws = Path(workspace_path)
        explicit_ref = re.search(r"ref\s*=\s*['\"]?([A-Za-z0-9_./\-]+)(?::\d+)?['\"]?", candidate)
        if explicit_ref:
            ref_val = explicit_ref.group(1)
            if not ref_val.startswith(("http://", "https://")) and "." in Path(ref_val).name:
                target = (ws / ref_val).resolve()
                # Solo invalidar si el workspace existe y tiene archivos pero la ruta referenciada claramente no existe
                # (permitimos rutas simbólicas en tests si el workspace no contiene ese árbol)
                if ws.is_dir() and ref_val.startswith("contestador/") and not target.exists():
                    return False, f"El archivo citado en ref='{ref_val}' no existe en el workspace."

    return True, candidate


def parse_checklist_markdown(
    markdown_text: str,
    enforce_evidence: bool = True,
    workspace_path: str | None = None,
) -> list[ChecklistItem]:
    """Convierte texto Markdown con ítems `- [ ]` / `- [x]` en objetos ChecklistItem validados."""
    items: list[ChecklistItem] = []
    idx = 1
    for raw_line in (markdown_text or "").splitlines():
        m = CHECKLIST_LINE_RE.match(raw_line)
        if not m:
            continue
        was_checked = m.group("mark").lower() == "x"
        body = m.group("body").strip()
        ev_match = EVIDENCE_SPLIT_RE.search(body)
        if ev_match:
            clean_text = body[: ev_match.start()].strip()
            raw_evidence = ev_match.group("ev").strip()
        else:
            clean_text = body
            raw_evidence = ""

        item_id = f"chk-{idx:02d}"
        idx += 1

        if not was_checked:
            items.append(
                ChecklistItem(
                    id=item_id,
                    text=clean_text,
                    checked=False,
                    evidence=raw_evidence,
                    status="PENDING",
                )
            )
            continue

        if not enforce_evidence:
            items.append(
                ChecklistItem(
                    id=item_id,
                    text=clean_text,
                    checked=True,
                    evidence=raw_evidence,
                    status="VERIFIED_WITH_EVIDENCE" if raw_evidence else "UNVERIFIED_ALLOWED",
                )
            )
            continue

        is_valid, detail = validate_evidence_string(raw_evidence, body, workspace_path=workspace_path)
        if is_valid:
            items.append(
                ChecklistItem(
                    id=item_id,
                    text=clean_text,
                    checked=True,
                    evidence=detail,
                    status="VERIFIED_WITH_EVIDENCE",
                )
            )
        else:
            # REVERSIÓN AUTOMÁTICA ANTI-GOODHART: vuelve a [ ]
            items.append(
                ChecklistItem(
                    id=item_id,
                    text=clean_text,
                    checked=False,
                    evidence="",
                    status="REJECTED_NO_EVIDENCE",
                    rejection_reason=detail,
                )
            )
    return items


def _normalize_key(text: str) -> str:
    cleaned = EVIDENCE_SPLIT_RE.sub("", text or "")
    cleaned = re.sub(r"\([^()]*\)\s*$", "", cleaned)
    return re.sub(r"\s+", " ", cleaned.strip().lower())


def reconcile_checklist_with_evidence(
    existing_items: list[ChecklistItem],
    assistant_output: str,
    enforce_evidence: bool = True,
    workspace_path: str | None = None,
) -> dict[str, Any]:
    """Reconcilia la checklist previa con la respuesta del modelo aplicando la regla [x] solo con evidencia."""
    parsed_from_reply = parse_checklist_markdown(
        assistant_output,
        enforce_evidence=enforce_evidence,
        workspace_path=workspace_path,
    )

    if not existing_items:
        rejected = [i.to_dict() for i in parsed_from_reply if i.status == "REJECTED_NO_EVIDENCE"]
        verified = [i.to_dict() for i in parsed_from_reply if i.checked]
        pending = [i.to_dict() for i in parsed_from_reply if not i.checked]
        return {
            "items": parsed_from_reply,
            "rejected_count": len(rejected),
            "rejected_items": rejected,
            "verified_count": len(verified),
            "pending_count": len(pending),
        }

    reply_by_key = {_normalize_key(it.text): it for it in parsed_from_reply}
    updated: list[ChecklistItem] = []
    rejected_list: list[dict[str, Any]] = []

    for orig in existing_items:
        key = _normalize_key(orig.text)
        candidate = reply_by_key.pop(key, None)
        if candidate is None:
            # Intento de emparejamiento por prefijo si el modelo acortó ligeramente o añadió sufijo
            for k_rep, v_rep in list(reply_by_key.items()):
                if key and (key in k_rep or k_rep in key):
                    candidate = reply_by_key.pop(k_rep)
                    break

        if candidate is None:
            updated.append(orig)
            continue

        if orig.checked and orig.status == "VERIFIED_WITH_EVIDENCE":
            # No perder evidencia ya verificada previamente
            updated.append(orig)
            continue

        merged = ChecklistItem(
            id=orig.id,
            text=orig.text,
            checked=candidate.checked,
            evidence=candidate.evidence,
            status=candidate.status,
            rejection_reason=candidate.rejection_reason,
        )
        if merged.status == "REJECTED_NO_EVIDENCE":
            rejected_list.append(merged.to_dict())
        updated.append(merged)

    # Si el agente añadió nuevos sub-ítems legítimos durante el plan, anexarlos manteniendo numeración
    next_num = len(updated) + 1
    for extra in reply_by_key.values():
        extra.id = f"chk-{next_num:02d}"
        next_num += 1
        if extra.status == "REJECTED_NO_EVIDENCE":
            rejected_list.append(extra.to_dict())
        updated.append(extra)

    verified_count = sum(1 for i in updated if i.checked)
    pending_count = sum(1 for i in updated if not i.checked)

    return {
        "items": updated,
        "rejected_count": len(rejected_list),
        "rejected_items": rejected_list,
        "verified_count": verified_count,
        "pending_count": pending_count,
    }
