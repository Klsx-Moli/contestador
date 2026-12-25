from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import sys
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .config import redact_secrets

# Only a model explicitly advertised as free by the real OpenCode catalog is eligible.
FREE_MODEL = re.compile(r"opencode/[A-Za-z0-9._-]+-free$")
COMMANDCODE_MODEL = "commandcode/deepseek/deepseek-v4.1-flash"


def valid_paid_budget(value: Any) -> bool:
    # This is an observed-receipt stop threshold, not a provider invoice cap.
    return type(value) in (int,float) and 0 < value <= 1 and math.isfinite(value)


def valid_receipt_cost(value: Any) -> bool:
    return type(value) in (int,float) and 0 <= value <= 1e6 and math.isfinite(value)
CHECK = re.compile(r"\s+::(file|pytest)=([^\r\n]+)$")

def sha(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

def under(workspace: Path, relative: str) -> Path:
    raw = Path(relative.strip())
    if raw.is_absolute() or raw.drive or ".." in raw.parts or not raw.parts:
        raise ValueError("Check path must be relative to the workspace")
    if any(p.lower() in {".git", ".env", ".ssh", ".venv", "runtime"} for p in raw.parts):
        raise ValueError("Protected path")
    path = (workspace / raw).resolve()
    if not path.is_relative_to(workspace.resolve()):
        raise ValueError("Check path escapes workspace")
    return path

def freeze_checks(workspace: Path, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks = []
    for item in items:
        m = CHECK.search(item["text"])
        record = {"id": item["id"], "kind": "manual", "path": "", "sha256": None}
        if m:
            kind, rel = m.groups()
            path = under(workspace, rel)
            record.update(kind=kind, path=rel.strip())
            if kind == "pytest":
                # Freeze named, pre-existing Python acceptance tests (a file or directory).
                if path.is_file() and path.suffix==".py":
                    targets=[path]
                    support=list(path.parent.rglob("*.py")) if path.parent!=workspace else [path]
                elif path.is_dir():
                    targets=sorted({*path.rglob("test_*.py"),*path.rglob("*_test.py")})
                    support=list(path.rglob("*.py"))
                else:
                    targets=[];support=[]
                if not targets or len(targets)>50:
                    raise ValueError("Independent pytest target must exist and contain 1–50 test files: "+rel)
                record["targets"]=[str(x.relative_to(workspace)) for x in targets]
                record["protected"]={}
                for p in [*support,*targets,*(workspace/n for n in ("conftest.py","pytest.ini","pyproject.toml","setup.cfg","tox.ini"))]:
                    if p.is_file() and p.resolve().is_relative_to(workspace.resolve()):
                        record["protected"][str(p.relative_to(workspace))]=sha(p)
                record["sha256"]=hashlib.sha256(json.dumps(record["protected"],sort_keys=True).encode()).hexdigest()
        checks.append(record)
    return checks

async def run_process(args: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str]:
    kwargs = {"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session":True}
    p = await asyncio.create_subprocess_exec(*args, cwd=str(cwd), env=env, stdin=asyncio.subprocess.DEVNULL,
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **kwargs)
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        if p.returncode is None:
            if os.name=="nt":
                # Terminate only the process tree that this invocation owns.
                killer=await asyncio.create_subprocess_exec("taskkill","/PID",str(p.pid),"/T","/F",stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL,creationflags=0x08000000)
                await killer.wait()
            else:
                import signal
                try: os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError: pass
            if p.returncode is None:
                try: p.kill()
                except ProcessLookupError: pass
            await p.wait()
        raise
    if len(out)>8_000_000:
        raise RuntimeError("Executor output exceeded receipt limit")
    return p.returncode, out.decode("utf-8", errors="replace")

def safe_env() -> dict[str, str]:
    env = dict(os.environ)
    for k in list(env):
        if k.upper().endswith(("_API_KEY", "_TOKEN", "_PASSWORD", "_SECRET", "_SECRET_KEY")) or k.upper().startswith(("OPENCODE_CONFIG", "PYTEST_", "GIT_")):
            env.pop(k, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env

async def verify_checks(workspace: Path, checks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    results = {}
    for c in checks:
        rid, kind = c["id"], c["kind"]
        result = {"ok": False, "detail": "Acceptance not specified; independent review required"}
        try:
            if kind == "file":
                path = under(workspace, c["path"])
                if path.is_file() and path.stat().st_size:
                    result = {"ok": True, "detail": f"artifact {c['path']} size={path.stat().st_size} sha256={sha(path)}"}
                else:
                    result["detail"] = f"Missing or empty artifact: {c['path']}"
            elif kind == "pytest":
                path = under(workspace, c["path"])
                frozen = c.get("protected", {})
                def intact():
                    return bool(c.get("targets")) and all(
                        under(workspace,name).is_file() and sha(under(workspace,name))==digest
                        for name,digest in frozen.items()
                    ) and all(name in frozen for name in c["targets"])
                if not intact():
                    result["detail"] = "Independent acceptance test/config changed; refuse to certify"
                else:
                    with tempfile.TemporaryDirectory(prefix="contestador-check-") as tmp:
                        xml = Path(tmp) / "report.xml"
                        env = safe_env()
                        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
                        config=Path(tmp)/"pytest.ini"; config.write_text("[pytest]\n",encoding="utf-8")
                        code, _ = await run_process([sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider",
                                                   "-c", str(config), "--noconftest", "--rootdir", str(workspace), "--junitxml", str(xml), *[str(under(workspace,t)) for t in c["targets"]]], workspace, env, 120)
                        counts = []
                        if xml.is_file():
                            root = ET.parse(xml).getroot()
                            suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
                            counts = [sum(int(s.get(k, "0")) for s in suites) for k in ("tests", "failures", "errors", "skipped")]
                        ok = code == 0 and bool(counts) and counts[0] > 0 and counts[1:] == [0,0,0] and intact()
                        result = {"ok": ok, "detail": f"independent pytest {c['path']} exit={code} counts={counts}; acceptance manifest SHA={c['sha256']}"}
        except (OSError, ValueError, asyncio.TimeoutError, ET.ParseError) as exc:
            result = {"ok": False, "detail": f"Verifier blocked: {type(exc).__name__}"}
        results[rid] = result
    return results

def progress_signature(workspace: Path) -> str | None:
    """Bounded change signal only, never acceptance evidence."""
    h=hashlib.sha256(); count=0
    excluded={".git",".venv","venv","node_modules","__pycache__",".pytest_cache",".mypy_cache","dist","build","runtime"}
    for root,dirs,files in os.walk(workspace,followlinks=False):
        dirs[:]=sorted(d for d in dirs if d not in excluded and not d.startswith("."))
        for name in sorted(files):
            if name.startswith(".") or name.endswith((".pyc",".log")) or "secret" in name.lower():
                continue
            path=Path(root)/name
            try:
                if path.is_symlink(): continue
                stat=path.stat()
                count+=1
                if count>10000: return None
                h.update(f"{path.relative_to(workspace)}:{stat.st_size}:{stat.st_mtime_ns}\\n".encode())
            except OSError:
                return None
    return h.hexdigest()

async def prepare_workspace(source: Path, controller: Path, run_id: str) -> tuple[Path, dict[str, Any]]:
    """Do not edit original Git checkouts. Pin clean source HEAD and use an isolated local worktree."""
    source=source.resolve()
    git=shutil.which("git")
    if not git:
        if (source/".git").exists(): raise ValueError("Git required for isolated worktree")
        return source,{"kind":"directory","source":str(source)}
    async def cmd(*args, cwd=source):
        return await run_process([git,*args],cwd,safe_env(),60)
    code,root=await cmd("rev-parse","--show-toplevel")
    if code:
        if (source/".git").exists(): raise ValueError("Cannot establish Git identity")
        return source,{"kind":"directory","source":str(source)}
    if Path(root.strip()).resolve()!=source:
        raise ValueError("Select the root of the Git project, not a nested directory")
    code,status=await cmd("status","--porcelain")
    if code or status.strip():
        raise ValueError("Original Git checkout is not clean. Preserve work; choose a clean revision/worktree")
    ret,head=await cmd("rev-parse","HEAD")
    if ret: raise ValueError("Cannot pin Git HEAD")
    head=head.strip()
    branch="contestador/"+run_id
    target=(controller/"runtime"/"workspaces"/run_id).resolve()
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists(): raise ValueError("Run workspace already exists")
    hooks="NUL" if os.name=="nt" else "/dev/null"
    code,_=await cmd("-c",f"core.hooksPath={hooks}","worktree","add","-b",branch,str(target),head)
    if code: raise RuntimeError("Could not create isolated local Git worktree")
    code,actual=await cmd("rev-parse","HEAD",cwd=target)
    if code or actual.strip()!=head: raise RuntimeError("Worktree identity mismatch")
    return target,{"kind":"git-worktree","source":str(source),"baseline":head,"branch":branch,"workspace":str(target)}

class RealOpenCode:
    """One explicit, isolated CLI invocation. No shim, no automatic model substitution."""
    def __init__(self, settings):
        self.settings = settings

    def binary(self) -> str | None:
        explicit = os.environ.get("CONTESTADOR_OPENCODE_EXE")
        if explicit:
            return str(Path(explicit).resolve()) if Path(explicit).is_file() else None
        bundled=self.settings.project_root/"runtime"/"opencode"/("opencode.exe" if os.name=="nt" else "opencode")
        if bundled.is_file():
            if os.name=="nt" and sha(bundled).upper()!="0CDF1FAC4DF2697FEE155A193063796B4C5FA95AB52AFA68599C948C88F3482E":
                return None
            return str(bundled.resolve())
        return shutil.which("opencode")

    @staticmethod
    def model_ref(model: str | None, *, allow_paid: bool = False) -> str:
        value = (model or "").strip()
        if "/" not in value:
            value = "opencode/" + value
        if not FREE_MODEL.fullmatch(value) and not (allow_paid and value == COMMANDCODE_MODEL):
            raise ValueError("FREE_STRICT unless explicit budget for the exact CommandCode model; no fallback")
        return value

    async def catalog(self, workspace: Path) -> list[str]:
        exe = self.binary()
        if not exe:
            return []
        env=safe_env()
        env["OPENCODE_CONFIG_CONTENT"]=json.dumps({"policies":[{"action":"plugin.use","resource":"*","effect":"deny"},{"action":"mcp.use","resource":"*","effect":"deny"}],"warming":False,"update":"disable"})
        code, text = await run_process([exe,"models","--standalone"],workspace,env,40)
        return sorted({line.strip() for line in text.splitlines() if FREE_MODEL.fullmatch(line.strip()) or line.strip()==COMMANDCODE_MODEL}) if code==0 else []

    async def preflight(self, workspace: Path, model: str, *, allow_paid: bool = False) -> str:
        exe = self.binary()
        if not exe:
            raise RuntimeError("OpenCode executable unavailable")
        model = self.model_ref(model, allow_paid=allow_paid)
        if model not in await self.catalog(workspace):
            raise RuntimeError("Exact selected model not detected in this workspace")
        return model

    async def send(self, workspace: Path, model: str, prompt: str, run_id: str, turn: int, readonly: bool, protected: list[str], *, allow_paid: bool = False) -> dict[str, Any]:
        model=self.model_ref(model, allow_paid=allow_paid)
        provider=model.split("/",1)[0]
        exe = self.binary()
        if not exe:
            raise RuntimeError("OpenCode executable unavailable")
        env = safe_env()
        # Tool permission is not an OS sandbox. Disallow shell/network/MCP, external paths and edits to tests and sensitive paths.
        blocks = ["external_directory:*", "shell:*", "subagent:*", "webfetch:*", "websearch:*", "execute:*",
                  "edit:*/.git/*", "edit:*/.env*", "read:*/.env*", "edit:*/.opencode/*", "edit:*/opencode.json*",
                  "edit:*/AGENTS.md", "edit:*/conftest.py"]
        if readonly:
            blocks.append("edit:*")
        for path in protected:
            blocks.extend(["edit:"+path.replace("\\","/"), "edit:*/"+path.replace("\\","/"),
                           "edit:"+str((workspace/path).resolve()).replace("\\","/")])
        permitted = [
            {"action":"*", "resource":"*", "effect":"deny"},
            *[{"action":action,"resource":"*","effect":"allow"} for action in ("read","glob","grep")],
        ]
        if not readonly:
            permitted.append({"action":"edit", "resource":"*", "effect":"allow"})
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps({
            "permissions": permitted,
            "policies": [{"action":"tool.use","resource":b,"effect":"deny"} for b in blocks]
                      + [{"action":"mcp.use","resource":"*","effect":"deny"}, {"action":"plugin.use","resource":"*","effect":"deny"},
                         {"action":"websearch.use","resource":"*","effect":"deny"},
                         {"action":"provider.use","resource":"*","effect":"deny"},
                         {"action":"provider.use","resource":provider,"effect":"allow"}],
            "warming": False, "compaction":{"auto":False}, "update":"disable"
        })
        # A fresh archived session per turn prevents stale outputs, implicit continuation and foreign session reuse.
        args = [exe, "run", "--standalone", "--archived", "--format", "json", "--model", model, "--title", f"Contestador {run_id} turn {turn}", "--", prompt]
        code, output = await run_process(args, workspace, env, 300)
        parts, event_types, costs, session_ids = [], [], [], set()
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            t = event.get("type")
            event_types.append(t)
            part = event.get("part") or {}
            sid = event.get("sessionID") or part.get("sessionID")
            if sid:
                session_ids.add(sid)
            if t == "text" and isinstance(part.get("text"), str):
                parts.append(part["text"])
            if t=="step_finish":
                costs.append(part.get("cost"))
        if code != 0 or "error" in event_types or not parts or "step_finish" not in event_types or len(session_ids) != 1:
            raise RuntimeError("OpenCode turn unconfirmed (exit/event/session/response); reconcile before retry")
        if not costs or any(not valid_receipt_cost(c) for c in costs):
            raise RuntimeError("Missing or invalid cost receipt; reconcile before retry")
        if provider=="opencode" and any(c != 0 for c in costs):
            raise RuntimeError("FREE_STRICT: nonzero cost; stopping")
        return {"mode":"OPENCODE_REAL_CLI","model_used":model,"reply":redact_secrets("\n".join(parts)),
                "session_id":next(iter(session_ids)), "event_types":event_types, "cost":sum(costs)}
