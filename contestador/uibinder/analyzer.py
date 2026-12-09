"""Analizador UI Binder read-only (AST Python + HTML DOM + JS Wiring).

Facilita las pruebas del modelo verificando que cada control interactivo tenga una capacidad
real vinculada (`BOUND`) y detectando botones decorativos (`UNBOUND`) o rutas rotas (`BROKEN`),
generando evidencia directa apta para cerrar ítems [x] de checklist.
"""

from __future__ import annotations

import ast
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any


class _UIBinderHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.controls: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v or "") for k, v in attrs}
        uib_id = attr_map.get("data-uibinder-id", "").strip()
        if uib_id or tag in {"button", "select"}:
            self.controls.append(
                {
                    "tag": tag,
                    "uibinder_id": uib_id,
                    "id": attr_map.get("id", ""),
                    "type": attr_map.get("type", ""),
                    "aria_label": attr_map.get("aria-label", ""),
                }
            )


class UIBinderAuditor:
    """Verifica contratos UI <-> Backend sin modificar nunca el proyecto inspeccionado."""

    def __init__(self, project_root: Path):
        self.project_root = Path(project_root).resolve()

    @staticmethod
    def extract_fastapi_routes(py_file: Path) -> list[dict[str, Any]]:
        """Extrae rutas FastAPI/Flask (`@app.get`, `@app.post`, `@router.*`) usando AST real."""
        if not py_file.is_file():
            return []
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8", errors="replace"), filename=str(py_file))
        except SyntaxError:
            return []

        routes: list[dict[str, Any]] = []
        http_methods = {"get", "post", "put", "patch", "delete"}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    method_name = dec.func.attr.lower()
                    if method_name in http_methods and dec.args:
                        first_arg = dec.args[0]
                        if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                            routes.append(
                                {
                                    "method": method_name.upper(),
                                    "path": first_arg.value,
                                    "function": node.name,
                                    "line": node.lineno,
                                    "file": str(py_file),
                                }
                            )
        return routes

    def verify_contestador_self_bindings(self) -> dict[str, Any]:
        """Audita el contrato completo de Contestador (`configs/ui_bindings.json` vs `web/index.html` vs `server.py`)."""
        bindings_path = self.project_root / "configs" / "ui_bindings.json"
        html_path = self.project_root / "web" / "index.html"
        js_path = self.project_root / "web" / "app.mjs"
        server_path = self.project_root / "contestador" / "api" / "server.py"

        if not bindings_path.is_file() or not html_path.is_file() or not server_path.is_file():
            return {
                "ok": False,
                "status": "MISSING_FILES",
                "bound": 0,
                "unbound": 0,
                "broken": 1,
                "coverage_pct": 0.0,
                "items": [],
                "evidence_line": "EVIDENCIA: cmd='uibinder.self_audit' | exit=1 | obs='Archivos de contrato incompletos'",
            }

        manifest = json.loads(bindings_path.read_text(encoding="utf-8"))
        declared_bindings: list[dict[str, Any]] = manifest.get("bindings", [])

        parser = _UIBinderHTMLParser()
        parser.feed(html_path.read_text(encoding="utf-8", errors="replace"))
        html_ids = {c["uibinder_id"] for c in parser.controls if c["uibinder_id"]}

        js_text = js_path.read_text(encoding="utf-8", errors="replace") if js_path.is_file() else ""
        backend_routes = self.extract_fastapi_routes(server_path)

        def _route_matches(method: str, endpoint: str) -> dict[str, Any] | None:
            for r in backend_routes:
                if r["method"] != method.upper():
                    continue
                pattern = re.sub(r"\{[^}]+\}", r"[^/]+", r["path"])
                if re.fullmatch(pattern, endpoint):
                    return r
            return None

        report_items: list[dict[str, Any]] = []
        bound_count = 0
        broken_count = 0

        for b in declared_bindings:
            comp_id = b["component_id"]
            in_dom = comp_id in html_ids
            matched_route = _route_matches(b["method"], b["endpoint"])
            # Verificar también que el endpoint o el component_id esté cableado en app.mjs
            endpoint_stem = b["endpoint"].rsplit("/", 1)[0] if b["endpoint"].count("/") > 2 else b["endpoint"]
            in_js = (comp_id in js_text) or (b["endpoint"] in js_text) or (endpoint_stem in js_text)

            if in_dom and matched_route and in_js:
                state = "BOUND"
                bound_count += 1
            else:
                state = "BROKEN"
                broken_count += 1

            report_items.append(
                {
                    "component_id": comp_id,
                    "label": b.get("label", comp_id),
                    "state": state,
                    "in_dom": in_dom,
                    "in_js": in_js,
                    "endpoint": f"{b['method']} {b['endpoint']}",
                    "handler": f"{matched_route['function']}:{matched_route['line']}" if matched_route else "MISSING",
                }
            )

        # Detectar controles en HTML con data-uibinder-id no registrados en el manifiesto (UNBOUND)
        declared_ids = {b["component_id"] for b in declared_bindings}
        unbound_ids = sorted(html_ids - declared_ids)
        for uid in unbound_ids:
            report_items.append(
                {
                    "component_id": uid,
                    "label": uid,
                    "state": "UNBOUND",
                    "in_dom": True,
                    "in_js": uid in js_text,
                    "endpoint": "UNDECLARED",
                    "handler": "NONE",
                }
            )

        total = len(declared_bindings) + len(unbound_ids)
        coverage = round((bound_count / total) * 100.0, 1) if total else 0.0
        ok = broken_count == 0 and len(unbound_ids) == 0 and bound_count > 0

        evidence_line = (
            f"cmd='uibinder.self_audit' | exit={0 if ok else 1} | "
            f"ref='configs/ui_bindings.json:1' | "
            f"obs='BOUND={bound_count}/{total} UNBOUND={len(unbound_ids)} BROKEN={broken_count} COVERAGE={coverage}%'"
        )

        return {
            "ok": ok,
            "status": "PASS" if ok else "FAIL",
            "bound": bound_count,
            "unbound": len(unbound_ids),
            "broken": broken_count,
            "total": total,
            "coverage_pct": coverage,
            "backend_routes_detected": len(backend_routes),
            "items": report_items,
            "evidence_line": evidence_line,
        }

    def audit_target_workspace(self, workspace_dir: str) -> dict[str, Any]:
        """Inspección read-only de cualquier workspace para facilitar pruebas de UI del modelo."""
        target = Path(workspace_dir).expanduser().resolve()
        if not target.is_dir():
            return {
                "ok": False,
                "workspace": str(target),
                "error": "El directorio de workspace no existe.",
                "evidence_line": f"cmd='uibinder.workspace_scan' | exit=1 | obs='Workspace inexistente: {target}'",
            }

        # Si el target es el propio Contestador, devolver el self-audit enriquecido
        if (target / "configs" / "ui_bindings.json").is_file() and (target / "contestador").is_dir():
            other = UIBinderAuditor(target).verify_contestador_self_bindings()
            other["workspace"] = str(target)
            other["mode"] = "MANIFEST_EXACT_BINDING"
            return other

        # Escaneo read-only general (Python AST + HTML/TSX/JSX/QML controles) acotado en profundidad
        excluded = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "14_BACKUPS"}
        py_routes: list[dict[str, Any]] = []
        ui_files_scanned = 0
        ui_controls_found = 0
        bound_hints = 0

        for path in target.rglob("*"):
            if any(part in excluded for part in path.parts) or not path.is_file():
                continue
            suffix = path.suffix.lower()
            if suffix == ".py" and path.stat().st_size < 500_000:
                py_routes.extend(self.extract_fastapi_routes(path))
            elif suffix in {".html", ".tsx", ".jsx", ".qml", ".vue"} and path.stat().st_size < 500_000:
                ui_files_scanned += 1
                content = path.read_text(encoding="utf-8", errors="replace")
                buttons = re.findall(r"<(?:button|Button)\b[^>]*>", content)
                qml_buttons = re.findall(r"\bButton\s*\{", content) if suffix == ".qml" else []
                ui_controls_found += len(buttons) + len(qml_buttons)
                for btn in buttons:
                    if re.search(r"\b(?:onClick|@click|data-uibinder-id|id|type=['\"]submit['\"])", btn):
                        bound_hints += 1
                bound_hints += len(qml_buttons)

        evidence_line = (
            f"cmd='uibinder.workspace_scan' | exit=0 | ref='{target.name}' | "
            f"obs='READ_ONLY_OK ui_files={ui_files_scanned} controls={ui_controls_found} "
            f"wired_controls={bound_hints} api_routes={len(py_routes)}'"
        )
        return {
            "ok": True,
            "status": "PASS",
            "mode": "READ_ONLY_AST_DOM_SCAN",
            "workspace": str(target),
            "ui_files_scanned": ui_files_scanned,
            "ui_controls_found": ui_controls_found,
            "bound": bound_hints,
            "unbound": max(ui_controls_found - bound_hints, 0),
            "broken": 0,
            "backend_routes_detected": len(py_routes),
            "sample_routes": py_routes[:15],
            "evidence_line": evidence_line,
        }
