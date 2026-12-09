"""Lanzadores seguros multiplataforma para Perplexity Comet, Hermes y ChatGPT."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any


def _detect_comet_binary() -> str | None:
    system = platform.system().lower()
    if system == "windows":
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog = os.environ.get("PROGRAMFILES", "")
        candidates = [
            Path(local_app) / "Perplexity" / "Comet" / "Application" / "comet.exe",
            Path(prog) / "Perplexity" / "Comet" / "Application" / "comet.exe",
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
    for name in ("comet", "perplexity-comet"):
        found = shutil.which(name)
        if found:
            return found
    return None


def prepare_external_launch(
    target: str,
    compiled_objective: str,
    workspace_path: str,
    open_locally: bool = False,
) -> dict[str, Any]:
    """Construye URL/comando seguro para Comet, Hermes o ChatGPT. Nunca usa `shell=True`."""
    clean_target = target.strip().lower()
    short_prompt = (compiled_objective or "").strip()[:1800]
    encoded = urllib.parse.quote(short_prompt, safe="")

    if clean_target == "comet":
        url = (
            f"https://www.perplexity.ai/search?q={encoded}"
            if short_prompt
            else "https://www.perplexity.ai/computer/skills?skillId=deep-research"
        )
        comet_bin = _detect_comet_binary()
        launched_local = False
        if open_locally and comet_bin:
            try:
                subprocess.Popen([comet_bin, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                launched_local = True
            except OSError:
                launched_local = False
        return {
            "ok": True,
            "target": "comet",
            "label": "Perplexity Comet",
            "url": url,
            "deep_research_url": "https://www.perplexity.ai/computer/skills?skillId=deep-research",
            "local_binary_detected": bool(comet_bin),
            "launched_local_process": launched_local,
            "command_hint": f'"{comet_bin}" "{url}"' if comet_bin else f'xdg-open "{url}"',
        }

    if clean_target == "hermes":
        hermes_bin = shutil.which("hermes")
        opencode_bin = shutil.which("opencode")
        ws = str(Path(workspace_path).expanduser().resolve())
        cmd_str = (
            f'hermes chat --workspace "{ws}"'
            if hermes_bin
            else f'cd "{ws}" && opencode'
        )
        return {
            "ok": True,
            "target": "hermes",
            "label": "Hermes / OpenCode CLI",
            "url": "https://github.com/nousresearch/hermes-agent",
            "workspace": ws,
            "hermes_detected": bool(hermes_bin),
            "opencode_detected": bool(opencode_bin),
            "launched_local_process": False,
            "command_hint": cmd_str,
        }

    if clean_target == "chatgpt":
        url = f"https://chatgpt.com/?q={encoded}" if short_prompt else "https://chatgpt.com/"
        return {
            "ok": True,
            "target": "chatgpt",
            "label": "ChatGPT",
            "url": url,
            "launched_local_process": False,
            "command_hint": url,
        }

    return {"ok": False, "target": clean_target, "error": f"Destino desconocido: {clean_target}"}
