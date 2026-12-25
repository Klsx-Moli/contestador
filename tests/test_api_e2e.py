"""Tests E2E sobre todos los endpoints HTTP de FastAPI vinculados a la Caja de herramientas."""

from pathlib import Path

import httpx
import pytest

from contestador.api.server import create_app
from contestador.config import PACKAGE_ROOT, Settings


@pytest.mark.asyncio
async def test_all_toolbox_endpoints_and_validation_pass(tmp_path: Path, monkeypatch):
    from contestador.autonomous import RealOpenCode
    async def catalog(self, workspace): return ['opencode/example-free']
    monkeypatch.setattr(RealOpenCode, 'catalog', catalog)
    target=tmp_path/'target'; target.mkdir()
    cfg = Settings(
        project_root=PACKAGE_ROOT,
        workspace_path=str(PACKAGE_ROOT),
        db_path=tmp_path / "api_e2e.db",
    )
    app = create_app(cfg)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Health & State inicial
        r_health = await client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["ok"] is True
        assert r_health.json()["instance_root"] == str(PACKAGE_ROOT.resolve())

        r_state = await client.get("/api/state")
        assert r_state.status_code == 200
        st = r_state.json()
        assert st["loop"]["geo_route"] == "AUTO_SAFE"
        assert st["loop"]["evidence_rule_enabled"] is True
        assert st["free_models"] == [] and st["model_catalog_status"] == "NOT_CHECKED_OR_UNAVAILABLE"
        live=await client.get("/api/models/tree")
        assert live.json()["providers"][0]["models"][0]["id"] == "opencode/example-free"

        # 2. Validar sistema completo (`✅ Validar`)
        r_val = await client.post("/api/validate", json={})
        assert r_val.status_code == 200
        val_data = r_val.json()
        assert val_data["ok"] is True
        assert "SERVIDOR_OPENCODE OK" in val_data["summary_line"]
        assert "PLUGIN_AUTO_CONTINUE OK" in val_data["summary_line"]
        assert "SKILL_EXPERT_ROUTER OK" in val_data["summary_line"]
        assert "MODELOS_GRATIS 1 OK" in val_data["summary_line"]
        assert "REVISOR independent-checks OK" in val_data["summary_line"]
        assert "PERPLEXITY COMET ON" in val_data["summary_line"]
        assert "PRECHECK READY" in val_data["summary_line"]

        # 3. Seleccionar Ruta GEO (`🧭 Rutas GEO`)
        r_geo = await client.post("/api/geo/select", json={"geo_route": "DIVERGE"})
        assert r_geo.status_code == 200
        assert r_geo.json()["geo_route"] == "DIVERGE"

        # Volver a AUTO_SAFE
        await client.post("/api/geo/select", json={"geo_route": "AUTO_SAFE"})

        # 4. Auditar evidencia de checklist bloqueando trampa [x] sin evidencia
        r_chk = await client.post(
            "/api/checklist/audit",
            json={
                "markdown": "- [x] Ítem falso sin pruebas\n- [x] Ítem real — EVIDENCIA: cmd='pytest' | exit=0 | obs='PASS'"
            },
        )
        assert r_chk.status_code == 200
        chk_j = r_chk.json()
        assert chk_j["rejected_count"] == 1
        assert chk_j["verified_count"] == 0

        # 5. Compilar objetivo (`📋 Copiar objetivo`)
        r_comp = await client.post("/api/objective/compile", json={"objective": "Verificar módulos"})
        assert r_comp.status_code == 200
        assert "SOLO CON EVIDENCIA VERIFICABLE" in r_comp.json()["system_prompt"]

        # 6. Conectores Comet, Hermes y ChatGPT
        for target in ("comet", "hermes", "chatgpt"):
            r_l = await client.post(f"/api/launch/{target}", json={"objective": "Prueba puente"})
            assert r_l.status_code == 200
            assert r_l.json()["ok"] is True

        # 7. Perplexity Deep Research + Ingesta Comet
        r_dr = await client.post(
            "/api/perplexity/research",
            json={"query": "Integración de MCP en OpenCode", "effort": "high"},
        )
        assert r_dr.status_code == 200
        assert r_dr.json()["ok"] is True

        r_ing = await client.post(
            "/api/perplexity/ingest",
            json={"markdown": "Hallazgo citado: [Agent API](https://docs.perplexity.ai/docs/agent-api/quickstart)"},
        )
        assert r_ing.status_code == 200
        assert r_ing.json()["ingested"]["citations_count"] == 1

        # 8. UI Binder Audit (`🧩 Probar UI Binder`)
        r_uib = await client.post("/api/uibinder/audit", json={})
        assert r_uib.status_code == 200
        assert r_uib.json()["ok"] is True
        assert r_uib.json()["contestador_bindings"]["bound"] == 26

        # 9. Ciclo Iniciar -> Pausar -> Reanudar -> Detener
        r_start = await client.post(
            "/api/loop/start",
            json={
                "objective": "Ejecutar verificación completa",
                "workspace_path": str(target),
                "model_id": "opencode/not-admitted-free",
                "checklist_markdown": "- [ ] Paso 1\n- [ ] Paso 2\n- [ ] Paso 3",
                "wait_for_completion": True,
            },
        )
        assert r_start.status_code == 200
        assert r_start.json()["loop"]["status"] == "STOPPED"
        assert r_start.json()["loop"]["last_verdict"] == "PREFLIGHT_BLOCKED"

        r_rev = await client.get("/api/reviews")
        assert r_rev.status_code == 200
        assert r_rev.json()["reviews"] == []
