"""Tests del motor del bucle autónomo, recuperación SQLite WAL y revisor flint-40b-free."""

from pathlib import Path

import pytest

from contestador.config import PACKAGE_ROOT, Settings
from contestador.loop_engine import ContestadorLoopEngine
from contestador.storage import ContestadorStore


@pytest.mark.asyncio
async def test_loop_completes_checklist_with_verified_evidence(tmp_path: Path):
    cfg = Settings(
        project_root=PACKAGE_ROOT,
        workspace_path=str(PACKAGE_ROOT),
        db_path=tmp_path / "loop_test.db",
    )
    store = ContestadorStore(cfg.db_path)
    engine = ContestadorLoopEngine(cfg, store)

    final_state = await engine.start_loop(
        objective="Auditar el proyecto Contestador y verificar su checklist",
        checklist_markdown="- [ ] Auditar estructura base\n- [ ] Comprobar contratos UI Binder",
        geo_route="AUTO_SAFE",
        evidence_rule_enabled=True,
        max_turns=4,
        wait_for_completion=True,
    )

    assert final_state["status"] == "COMPLETED"
    assert final_state["last_verdict"] == "PASS_COMPLETE"
    assert all(item["checked"] is True for item in final_state["checklist"])
    assert all(item["status"] == "VERIFIED_WITH_EVIDENCE" for item in final_state["checklist"])

    reviews = store.list_reviews()
    assert len(reviews) >= 1
    assert reviews[0]["reviewer_model"] == "flint-40b-free"


def test_startup_recovery_transitions_orphaned_running_to_paused(tmp_path: Path):
    db_file = tmp_path / "recovery.db"
    store1 = ContestadorStore(db_file)
    store1.set_state(
        "loop_state",
        {
            "run_id": "run_orphan",
            "status": "RUNNING",
            "geo_route": "AUTO_SAFE",
            "evidence_rule_enabled": True,
        },
    )

    # Simular reinicio de proceso abriendo nueva instancia de ContestadorStore sobre la misma DB WAL
    store2 = ContestadorStore(db_file)
    recovered = store2.get_state("loop_state")
    assert recovered["status"] == "PAUSED"
    assert "Recuperado tras reinicio" in recovered["last_message"]
