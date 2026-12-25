"""Configuración central, carga segura de entorno y redacción automática de secretos."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PACKAGE_ROOT = Path(__file__).resolve().parent.parent

_SECRET_PATTERNS = [
    re.compile(r"(pplx-[A-Za-z0-9_\-]{8,})"),
    re.compile(r"(sk-[A-Za-z0-9_\-]{10,})"),
    re.compile(r"(Bearer\s+[A-Za-z0-9._\-]{10,})", re.IGNORECASE),
    re.compile(r"""(\b(?:[A-Za-z0-9_]*_)?(?:API_KEY|PASSWORD|SECRET|TOKEN)\s*=\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s"']+)""", re.IGNORECASE),
]


def redact_secrets(text: str | None) -> str:
    """Oculta claves API, tokens Bearer y contraseñas antes de persistir o mostrar."""
    if not text:
        return ""
    cleaned = str(text)
    cleaned = _SECRET_PATTERNS[0].sub("pplx-[REDACTED]", cleaned)
    cleaned = _SECRET_PATTERNS[1].sub("sk-[REDACTED]", cleaned)
    cleaned = _SECRET_PATTERNS[2].sub("Bearer [REDACTED]", cleaned)
    cleaned = _SECRET_PATTERNS[3].sub(r"\1[REDACTED]", cleaned)
    return cleaned


_SECRET_FIELD = re.compile(r"^(?:[A-Za-z0-9_]*_)?(?:api_key|password|secret|token|access_token|refresh_token|authorization)$", re.IGNORECASE)


def redact_structure(value: Any) -> Any:
    """Sanitize values before JSON encoding; never modify serialization syntax."""
    if isinstance(value, dict):
        return {key: ("[REDACTED]" if isinstance(key, str) and _SECRET_FIELD.fullmatch(key)
                      and item is not None else redact_structure(item))
                for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_structure(item) for item in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


def safe_json(value: Any) -> str:
    return json.dumps(redact_structure(value), ensure_ascii=False, allow_nan=False)


def _load_dotenv_if_present(dotenv_path: Path) -> None:
    if not dotenv_path.is_file():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass
class Settings:
    project_root: Path = field(default_factory=lambda: PACKAGE_ROOT)
    host: str = "127.0.0.1"
    port: int = 8000
    workspace_path: str = field(default_factory=lambda: str(PACKAGE_ROOT))
    opencode_url: str = "http://127.0.0.1:4096"
    opencode_username: str = "opencode"
    opencode_password: str = ""
    perplexity_api_key: str = ""
    perplexity_base_url: str = "https://api.perplexity.ai"
    perplexity_default_effort: str = "high"
    perplexity_comet_enabled: bool = True
    openai_compat_base_url: str = ""
    openai_compat_api_key: str = ""
    reviewer_model: str = "flint-40b-free"
    uibinder_url: str = ""
    db_path: Path = field(default_factory=lambda: PACKAGE_ROOT / "runtime" / "contestador.db")

    @classmethod
    def from_env(cls, project_root: Path | None = None) -> "Settings":
        root = (project_root or PACKAGE_ROOT).resolve()
        _load_dotenv_if_present(root / ".env")
        raw_ws = os.environ.get("CONTESTADOR_WORKSPACE", "").strip()
        ws_path = str((root / raw_ws).resolve()) if raw_ws and raw_ws != "." else str(root)
        runtime_dir = root / "runtime"
        runtime_dir.mkdir(parents=True, exist_ok=True)
        return cls(
            project_root=root,
            host=os.environ.get("CONTESTADOR_HOST", "127.0.0.1"),
            port=int(os.environ.get("CONTESTADOR_PORT", "8000")),
            workspace_path=ws_path,
            opencode_url=os.environ.get("OPENCODE_URL", "http://127.0.0.1:4096").rstrip("/"),
            opencode_username=os.environ.get("OPENCODE_SERVER_USERNAME", "opencode"),
            opencode_password=os.environ.get("OPENCODE_SERVER_PASSWORD", ""),
            perplexity_api_key=os.environ.get("PERPLEXITY_API_KEY", "").strip(),
            perplexity_base_url=os.environ.get("PERPLEXITY_BASE_URL", "https://api.perplexity.ai").rstrip("/"),
            perplexity_default_effort=os.environ.get("PERPLEXITY_DEFAULT_EFFORT", "high").strip() or "high",
            perplexity_comet_enabled=os.environ.get("PERPLEXITY_COMET_ENABLED", "true").lower() in {"1", "true", "yes", "on"},
            openai_compat_base_url=os.environ.get("OPENAI_COMPAT_BASE_URL", "").rstrip("/"),
            openai_compat_api_key=os.environ.get("OPENAI_COMPAT_API_KEY", "").strip(),
            reviewer_model=os.environ.get("CONTESTADOR_REVIEWER_MODEL", "flint-40b-free").strip() or "flint-40b-free",
            uibinder_url=os.environ.get("UIBINDER_URL", "").rstrip("/"),
            db_path=runtime_dir / "contestador.db",
        )

    def load_json_config(self, filename: str) -> dict[str, Any]:
        cfg_path = self.project_root / "configs" / filename
        return json.loads(cfg_path.read_text(encoding="utf-8"))
