"""Persistencia SQLite WAL con recuperación en arranque y auditoría sin secretos."""

from __future__ import annotations

import json
import math
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .config import redact_secrets, safe_json


class CorruptStateError(ValueError):
    """Existing persisted state cannot be decoded; never overwrite it."""


def _decode_state(key: str, raw: str) -> Any:
    def reject_constant(value):
        raise ValueError("Non-finite persisted number")
    def finite_float(value):
        out = float(value)
        if not math.isfinite(out):
            raise ValueError("Non-finite persisted number")
        return out
    def unique_keys(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError("Duplicate persisted key")
            result[name] = value
        return result
    try:
        value = json.loads(raw, parse_constant=reject_constant, parse_float=finite_float,
                           object_pairs_hook=unique_keys)
        if key == "loop_state" and (not isinstance(value, dict) or
                value.get("status") not in {"IDLE", "RUNNING", "PAUSED", "STOPPED", "COMPLETED", "AWAITING_GATE"}):
            raise ValueError("Invalid loop state shape")
        return value
    except (ValueError, TypeError) as exc:
        raise CorruptStateError(f"Persisted state {key} cannot be decoded or validated") from exc


def _corrupt_loop_state():
    return {"status": "RECOVERY_REQUIRED", "last_verdict": "STATE_CORRUPT",
            "last_message": "Persisted state is corrupt; preserve database and reconcile offline before any new run.",
            "reported_cost_total_usd": None, "paid_budget_usd": None,
            "run_id": None, "current_turn": 0, "checklist": [], "authorization_gates": []}


class ContestadorStore:
    """Almacén persistente en SQLite (modo WAL) para estado del bucle, revisiones y Deep Research."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._run_file = None
        self._init_schema()
        if self.acquire_run():
            try:
                self._recover_orphaned_running_state()
            finally:
                self.release_run()

    def acquire_run(self) -> bool:
        if self._run_file is not None:
            return False
        handle = open(str(self.db_path) + ".run.lock", "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                if not handle.read(1):
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._run_file = handle
        return True

    def release_run(self) -> None:
        if self._run_file is not None:
            self._run_file.close()
            self._run_file = None


    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS kv_state (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS loop_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    turn_number INTEGER NOT NULL,
                    geo_route TEXT NOT NULL,
                    geo_phase TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    prompt_sent TEXT NOT NULL,
                    assistant_reply TEXT NOT NULL,
                    auto_continue_sent INTEGER NOT NULL DEFAULT 0,
                    stop_reason TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS transport_receipts (
                    run_id TEXT NOT NULL,
                    turn_number INTEGER NOT NULL,
                    model_used TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    cost REAL NOT NULL,
                    mode TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (run_id, turn_number)
                );

                CREATE TABLE IF NOT EXISTS reviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    turn_number INTEGER NOT NULL,
                    reviewer_model TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    verified_count INTEGER NOT NULL,
                    pending_count INTEGER NOT NULL,
                    rejected_count INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS research_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    effort TEXT NOT NULL,
                    status TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    output_text TEXT NOT NULL,
                    citations_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    message TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                """
            )

    def _recover_orphaned_running_state(self) -> None:
        state = self.get_state("loop_state")
        if state and state.get("status") == "RUNNING":
            state["status"] = "PAUSED"
            if state.get("inflight_turn") or not state.get("acceptance_checks"):
                state["last_verdict"] = "RECOVERY_REQUIRED"
            state["last_message"] = "Recuperado tras reinicio: el bucle en ejecución pasó a PAUSED de forma segura."
            self.set_state("loop_state", state)
            self.log_event("STARTUP_RECOVERY", "Bucle RUNNING huérfano transicionado a PAUSED.", {"run_id": state.get("run_id")})

    def get_state(self, key: str, default: Any = None) -> Any:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value_json FROM kv_state WHERE key = ?", (key,)).fetchone()
            if not row:
                if key == "loop_state" and (conn.execute("SELECT 1 FROM loop_turns LIMIT 1").fetchone()
                        or conn.execute("SELECT 1 FROM transport_receipts LIMIT 1").fetchone()):
                    return _corrupt_loop_state()
                return default
            try:
                return _decode_state(key, row["value_json"])
            except CorruptStateError:
                if key == "loop_state":
                    return _corrupt_loop_state()
                raise

    def set_state(self, key: str, value: Any) -> None:
        serialized = safe_json(value)
        _decode_state(key, serialized)
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute("SELECT value_json FROM kv_state WHERE key = ?", (key,)).fetchone()
            if previous:
                _decode_state(key, previous["value_json"])
            elif key == "loop_state" and (conn.execute("SELECT 1 FROM loop_turns LIMIT 1").fetchone()
                    or conn.execute("SELECT 1 FROM transport_receipts LIMIT 1").fetchone()):
                raise CorruptStateError("Missing state with existing execution history")
            conn.execute(
                """
                INSERT INTO kv_state (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (key, serialized, now),
            )

    def record_transport_receipt(self, run_id: str, turn: int, result: dict[str, Any]) -> None:
        """Append a confirmed transport receipt before processing or updating loop state."""
        cost = result.get("cost")
        if type(cost) not in (int, float) or not math.isfinite(cost) or not 0 <= cost <= 1e6:
            raise ValueError("Invalid transport cost")
        receipt = (run_id, turn, redact_secrets(result["model_used"]),
                   redact_secrets(result["session_id"]), cost, redact_secrets(result["mode"]))
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT run_id, turn_number, model_used, session_id, cost, mode FROM transport_receipts WHERE run_id=? AND turn_number=?",
                (run_id, turn)).fetchone()
            if existing:
                if tuple(existing) != receipt:
                    raise CorruptStateError("Conflicting transport receipt")
                return
            conn.execute("INSERT INTO transport_receipts VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (*receipt, time.time()))

    def list_transport_receipts(self, run_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if run_id:
                rows = conn.execute("SELECT * FROM transport_receipts WHERE run_id=? ORDER BY turn_number DESC LIMIT ?",
                                    (run_id, limit)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM transport_receipts ORDER BY created_at DESC LIMIT ?",(limit,)).fetchall()
            return [dict(row) for row in reversed(rows)]

    def add_turn(
        self,
        run_id: str,
        turn_number: int,
        geo_route: str,
        geo_phase: str,
        model_used: str,
        prompt_sent: str,
        assistant_reply: str,
        auto_continue_sent: bool,
        stop_reason: str = "",
    ) -> int:
        now = time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO loop_turns (
                    run_id, turn_number, geo_route, geo_phase, model_used,
                    prompt_sent, assistant_reply, auto_continue_sent, stop_reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    turn_number,
                    geo_route,
                    geo_phase,
                    model_used,
                    redact_secrets(prompt_sent),
                    redact_secrets(assistant_reply),
                    1 if auto_continue_sent else 0,
                    stop_reason,
                    now,
                ),
            )
            return int(cur.lastrowid or 0)

    def list_turns(self, run_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if run_id:
                rows = conn.execute(
                    "SELECT * FROM loop_turns WHERE run_id = ? ORDER BY id DESC LIMIT ?",
                    (run_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM loop_turns ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in reversed(rows)]

    def add_review(
        self,
        run_id: str,
        turn_number: int,
        reviewer_model: str,
        verdict: str,
        risk_level: str,
        verified_count: int,
        pending_count: int,
        rejected_count: int,
        summary: str,
        details: dict[str, Any],
    ) -> int:
        now = time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO reviews (
                    run_id, turn_number, reviewer_model, verdict, risk_level,
                    verified_count, pending_count, rejected_count, summary, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    turn_number,
                    reviewer_model,
                    verdict,
                    risk_level,
                    verified_count,
                    pending_count,
                    rejected_count,
                    redact_secrets(summary),
                    safe_json(details),
                    now,
                ),
            )
            return int(cur.lastrowid or 0)

    def list_reviews(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM reviews ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                try:
                    d["details"] = _decode_state("details", d.pop("details_json", "{}"))
                except CorruptStateError:
                    d["details"] = None
                    d["details_status"] = "CORRUPT"
                result.append(d)
            return result

    def add_research(
        self,
        query: str,
        mode: str,
        effort: str,
        status: str,
        model_used: str,
        output_text: str,
        citations: list[dict[str, Any]],
    ) -> int:
        now = time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO research_runs (
                    query, mode, effort, status, model_used, output_text, citations_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    redact_secrets(query),
                    mode,
                    effort,
                    status,
                    model_used,
                    redact_secrets(output_text),
                    safe_json(citations),
                    now,
                ),
            )
            return int(cur.lastrowid or 0)

    def list_research(self, limit: int = 15) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM research_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["citations"] = _decode_state("citations", d.pop("citations_json", "[]"))
                except CorruptStateError:
                    d["citations"] = None
                    d["citations_status"] = "CORRUPT"
                out.append(d)
            return out

    def log_event(self, event_type: str, message: str, payload: dict[str, Any] | None = None) -> None:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO audit_events (event_type, message, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (
                    event_type,
                    redact_secrets(message),
                    safe_json(payload or {}),
                    now,
                ),
            )

    def list_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["payload"] = _decode_state("payload", d.pop("payload_json", "{}"))
                except CorruptStateError:
                    d["payload"] = None
                    d["payload_status"] = "CORRUPT"
                out.append(d)
            return out
