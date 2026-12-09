"""Persistencia SQLite WAL con recuperación en arranque y auditoría sin secretos."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .config import redact_secrets


class ContestadorStore:
    """Almacén persistente en SQLite (modo WAL) para estado del bucle, revisiones y Deep Research."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()
        self._recover_orphaned_running_state()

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
            state["last_message"] = "Recuperado tras reinicio: el bucle en ejecución pasó a PAUSED de forma segura."
            self.set_state("loop_state", state)
            self.log_event("STARTUP_RECOVERY", "Bucle RUNNING huérfano transicionado a PAUSED.", {"run_id": state.get("run_id")})

    def get_state(self, key: str, default: Any = None) -> Any:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value_json FROM kv_state WHERE key = ?", (key,)).fetchone()
            if not row:
                return default
            try:
                return json.loads(row["value_json"])
            except json.JSONDecodeError:
                return default

    def set_state(self, key: str, value: Any) -> None:
        serialized = redact_secrets(json.dumps(value, ensure_ascii=False))
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO kv_state (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (key, serialized, now),
            )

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
                    redact_secrets(json.dumps(details, ensure_ascii=False)),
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
                    d["details"] = json.loads(d.pop("details_json", "{}"))
                except json.JSONDecodeError:
                    d["details"] = {}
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
                    redact_secrets(json.dumps(citations, ensure_ascii=False)),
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
                    d["citations"] = json.loads(d.pop("citations_json", "[]"))
                except json.JSONDecodeError:
                    d["citations"] = []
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
                    redact_secrets(json.dumps(payload or {}, ensure_ascii=False)),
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
                    d["payload"] = json.loads(d.pop("payload_json", "{}"))
                except json.JSONDecodeError:
                    d["payload"] = {}
                out.append(d)
            return out
