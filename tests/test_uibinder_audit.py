"""Tests del verificador UI Binder (contrato 100% BOUND y escaneo read-only)."""

from pathlib import Path

from contestador.config import PACKAGE_ROOT
from contestador.uibinder.analyzer import UIBinderAuditor


def test_contestador_self_bindings_are_100_percent_bound():
    auditor = UIBinderAuditor(PACKAGE_ROOT)
    report = auditor.verify_contestador_self_bindings()
    assert report["ok"] is True, f"Bindings rotos o sueltos: {report}"
    assert report["broken"] == 0
    assert report["unbound"] == 0
    assert report["bound"] == 24
    assert report["coverage_pct"] == 100.0
    assert "exit=0" in report["evidence_line"]


def test_external_workspace_scan_is_read_only(tmp_path: Path):
    sample_py = tmp_path / "mini_api.py"
    sample_py.write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/ping')\ndef ping():\n    return {'ok': True}\n",
        encoding="utf-8",
    )
    sample_html = tmp_path / "view.html"
    sample_html.write_text('<button id="btn-ping">Ping</button>', encoding="utf-8")

    before_py = sample_py.read_bytes()
    before_html = sample_html.read_bytes()

    auditor = UIBinderAuditor(PACKAGE_ROOT)
    res = auditor.audit_target_workspace(str(tmp_path))

    assert res["ok"] is True
    assert res["backend_routes_detected"] == 1
    assert res["ui_controls_found"] == 1
    assert res["bound"] == 1
    # Garantizar invariante read-only estricto
    assert sample_py.read_bytes() == before_py
    assert sample_html.read_bytes() == before_html
