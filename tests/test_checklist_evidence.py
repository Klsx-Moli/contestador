"""Tests de las 3 capas de la regla: cada ítem pasa a [x] solo con evidencia."""

from contestador.checklist_evidence import (
    ChecklistItem,
    build_agent_system_evidence_rule,
    build_loop_prompt_evidence_section,
    parse_checklist_markdown,
    reconcile_checklist_with_evidence,
)


def test_three_layers_prompts_contain_strict_evidence_contract():
    sys_rule = build_agent_system_evidence_rule(enabled=True)
    assert "SOLO CON EVIDENCIA VERIFICABLE" in sys_rule
    assert "EVIDENCIA:" in sys_rule

    items = [ChecklistItem(id="chk-01", text="Validar servidor", checked=False)]
    loop_section = build_loop_prompt_evidence_section(items, enabled=True)
    assert "SITIO 2 - PROMPT DEL BUCLE" in loop_section
    assert "- [ ] Validar servidor" in loop_section


def test_checked_without_evidence_is_reverted_to_unchecked():
    md = "\n".join(
        [
            "- [x] Tarea marcada sin pruebas",
            "- [x] Otra tarea — EVIDENCIA: ok",
            "- [x] Tarea verificada real — EVIDENCIA: cmd='pytest -q' | exit=0 | ref='tests/test_x.py:10' | obs='6 passed'",
            "- [ ] Tarea pendiente normal",
        ]
    )
    parsed = parse_checklist_markdown(md, enforce_evidence=True)
    assert len(parsed) == 4

    # 1 y 2 deben revertirse automáticamente a checked=False (REJECTED_NO_EVIDENCE)
    assert parsed[0].checked is False
    assert parsed[0].status == "REJECTED_NO_EVIDENCE"

    assert parsed[1].checked is False
    assert parsed[1].status == "REJECTED_NO_EVIDENCE"

    # 3 conserva [x] porque incluye evidencia verificable
    assert parsed[2].checked is True
    assert parsed[2].status == "VERIFIED_WITH_EVIDENCE"
    assert "exit=0" in parsed[2].evidence

    # 4 sigue pendiente
    assert parsed[3].checked is False
    assert parsed[3].status == "PENDING"


def test_reconcile_preserves_previously_verified_and_flags_cheating():
    initial = [
        ChecklistItem(
            id="chk-01",
            text="Configurar plugin auto_continue",
            checked=True,
            evidence="cmd='node -c .opencode/plugins/auto_continue.js' | exit=0 | obs='OK'",
            status="VERIFIED_WITH_EVIDENCE",
        ),
        ChecklistItem(id="chk-02", text="Conectar Perplexity Deep Research", checked=False),
    ]
    model_reply = (
        "He completado el segundo punto:\n"
        "- [x] Conectar Perplexity Deep Research\n"
    )
    res = reconcile_checklist_with_evidence(initial, model_reply, enforce_evidence=True)
    assert res["verified_count"] == 1
    assert res["rejected_count"] == 1
    assert res["pending_count"] == 1
    assert res["items"][0].checked is True
    assert res["items"][1].checked is False
    assert res["items"][1].status == "REJECTED_NO_EVIDENCE"


def test_disabled_web_option_allows_unverified_checks_when_toggled_off():
    md = "- [x] Nota rápida marcada manualmente"
    parsed = parse_checklist_markdown(md, enforce_evidence=False)
    assert parsed[0].checked is True
    assert parsed[0].status == "UNVERIFIED_ALLOWED"
