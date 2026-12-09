"""Tests del enrutador GEO optimizado y activo por defecto (`AUTO_SAFE`)."""

from contestador.config import Settings
from contestador.geo_router import GeoRouter


def test_default_geo_route_is_auto_safe_not_ninguna():
    router = GeoRouter(Settings.from_env())
    assert router.default_route == "AUTO_SAFE"
    assert router.normalize_route(None) == "AUTO_SAFE"
    assert router.normalize_route("") == "AUTO_SAFE"


def test_auto_safe_pipeline_progresses_across_turns():
    router = GeoRouter(Settings.from_env())
    t1 = router.resolve_execution_plan("AUTO_SAFE", "Implementar mejora en módulo API", turn_index=1)
    t2 = router.resolve_execution_plan("AUTO_SAFE", "Implementar mejora en módulo API", turn_index=2)
    t3 = router.resolve_execution_plan("AUTO_SAFE", "Implementar mejora en módulo API", turn_index=3)
    t4 = router.resolve_execution_plan("AUTO_SAFE", "Implementar mejora en módulo API", turn_index=4)

    assert t1["active_phase"] == "AUDIT"
    assert t2["active_phase"] == "PLAN"
    assert t3["active_phase"] == "CODE"
    assert t4["active_phase"] == "VALIDATE"


def test_dangerous_system_objective_auto_escalates_to_red_review():
    router = GeoRouter(Settings.from_env())
    plan = router.resolve_execution_plan(
        selected_route="AUTO_SAFE",
        objective="Modificar GRUB, regenerar initramfs y borrar partición EFI",
        turn_index=1,
    )
    assert plan["effective_route"] == "RED_REVIEW"
    assert plan["risk"] == "RED"
    assert plan["escalated_to_red"] is True
    assert plan["read_only"] is True
    assert plan["gate_satisfied"] is False


def test_explicit_code_route_requires_literal_gate():
    router = GeoRouter(Settings.from_env())
    blocked = router.resolve_execution_plan("CODE", "Refactorizar helper", turn_index=1)
    assert blocked["requires_gate"] is True
    assert blocked["gate_satisfied"] is False

    allowed = router.resolve_execution_plan(
        "CODE",
        "Refactorizar helper",
        turn_index=1,
        authorization_gates=["AUTHORIZE_GEO_CODE_WORKTREE_PHASE"],
    )
    assert allowed["gate_satisfied"] is True
