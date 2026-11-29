"""Bounded, Optional, Cross-Process-Safe Agent Session Store for RepoDNA v0.11.0.

Architectural invariants:
- Strictly independent of v0.9.0 Live Architecture watcher sessions (never starts a watcher).
- Reuses SQLite WAL + BEGIN IMMEDIATE + classify_sqlite_error (separating corruption from operational errors).
- Privacy-preserving: persists session metadata, snapshot IDs, and known block IDs/hashes ONLY;
  never persists raw user prompts, full source code, or secrets.
- Bounded retention: enforces MAX_AGENT_SESSIONS, MAX_AGENT_SESSIONS_BYTES, TTL expiry,
  workspace isolation by repo_id, and explicit clear.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from repodna.agent.models import (
    MAX_AGENT_SESSIONS,
    MAX_AGENT_SESSIONS_BYTES,
    AgentSession,
    ChangeIntent,
    PostflightVerdict,
)
from repodna.agent.safety import sha256_short
from repodna.performance.cache import classify_sqlite_error
from repodna.performance.identity import get_default_cache_dir

_SESSION_DB_SCHEMA_VERSION = "1"
_BUSY_TIMEOUT_MS = 5000


class AgentSessionStore:
    """Bounded SQLite WAL store for optional agent sessions."""

    def __init__(
        self,
        db_path: Path | None = None,
        max_sessions: int = MAX_AGENT_SESSIONS,
        max_bytes: int = MAX_AGENT_SESSIONS_BYTES,
    ) -> None:
        base_dir = get_default_cache_dir() / "agent_sessions"
        self.db_path = (db_path or (base_dir / "sessions.sqlite3")).resolve()
        self.max_sessions = max(1, min(max_sessions, MAX_AGENT_SESSIONS))
        self.max_bytes = max(16_384, min(max_bytes, MAX_AGENT_SESSIONS_BYTES))
        self._init_db()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=_BUSY_TIMEOUT_MS / 1000.0)
        try:
            conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS};")
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS agent_sessions (
                        session_id TEXT PRIMARY KEY,
                        repo_id TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        payload_bytes INTEGER NOT NULL,
                        last_accessed_ts REAL NOT NULL,
                        expires_ts REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_agent_sessions_repo ON agent_sessions(repo_id)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_agent_sessions_lru ON agent_sessions(last_accessed_ts)"
                )
        except sqlite3.Error as exc:
            kind = classify_sqlite_error(exc)
            if kind == "corrupt":
                # Quarantine corrupt DB and remove stale WAL/SHM sidecars before recreating cleanly
                quarantine = self.db_path.with_suffix(".corrupt")
                try:
                    if self.db_path.exists():
                        self.db_path.replace(quarantine)
                    for suffix in ("-wal", "-shm"):
                        sidecar = Path(str(self.db_path) + suffix)
                        if sidecar.exists():
                            sidecar.unlink()
                except OSError:
                    pass
                with self._connect() as conn:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS agent_sessions (
                            session_id TEXT PRIMARY KEY,
                            repo_id TEXT NOT NULL,
                            payload_json TEXT NOT NULL,
                            payload_bytes INTEGER NOT NULL,
                            last_accessed_ts REAL NOT NULL,
                            expires_ts REAL NOT NULL
                        )
                        """
                    )
            else:
                raise

    def create_or_update(self, session: AgentSession) -> AgentSession:
        """Upserts an agent session and enforces TTL, count, and byte retention limits."""
        now = time.time()
        session.last_accessed_at = datetime.now(UTC)
        session.live_watcher_attached = False  # Never auto-attach live watcher
        # Bound known block maps to prevent unbounded session growth
        session.known_block_ids = session.known_block_ids[-500:]
        if len(session.known_block_hashes) > 500:
            keep = set(session.known_block_ids)
            session.known_block_hashes = {
                k: v for k, v in session.known_block_hashes.items() if k in keep
            }

        payload = session.model_dump_json()
        p_bytes = len(payload.encode("utf-8"))
        expires = now + max(60, session.ttl_seconds)

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                INSERT INTO agent_sessions (session_id, repo_id, payload_json, payload_bytes, last_accessed_ts, expires_ts)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    repo_id=excluded.repo_id,
                    payload_json=excluded.payload_json,
                    payload_bytes=excluded.payload_bytes,
                    last_accessed_ts=excluded.last_accessed_ts,
                    expires_ts=excluded.expires_ts
                """,
                (session.session_id, session.repo_id, payload, p_bytes, now, expires),
            )
            self._enforce_bounds_locked(conn, now)
            conn.commit()
        return session

    def _enforce_bounds_locked(self, conn: sqlite3.Connection, now: float) -> None:
        # 1. Evict expired sessions
        conn.execute("DELETE FROM agent_sessions WHERE expires_ts < ?", (now,))

        # 2. Evict oldest beyond max_sessions
        rows = conn.execute(
            "SELECT session_id, payload_bytes FROM agent_sessions ORDER BY last_accessed_ts DESC"
        ).fetchall()
        to_delete: list[str] = []
        running_bytes = 0
        for idx, (sid, p_bytes) in enumerate(rows):
            if idx >= self.max_sessions or (running_bytes + p_bytes > self.max_bytes and idx > 0):
                to_delete.append(sid)
            else:
                running_bytes += p_bytes
        for sid in to_delete:
            conn.execute("DELETE FROM agent_sessions WHERE session_id = ?", (sid,))

    def get(self, session_id: str, expected_repo_id: str | None = None) -> AgentSession | None:
        """Fetches a session by ID, enforcing workspace isolation if expected_repo_id is supplied."""
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT repo_id, payload_json, expires_ts FROM agent_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if row is None:
                return None
            repo_id, payload_json, expires_ts = row
            if expires_ts < now:
                conn.execute("DELETE FROM agent_sessions WHERE session_id = ?", (session_id,))
                conn.commit()
                return None
            if expected_repo_id is not None and repo_id != expected_repo_id:
                return None  # Workspace isolation
            conn.execute(
                "UPDATE agent_sessions SET last_accessed_ts = ? WHERE session_id = ?",
                (now, session_id),
            )
            conn.commit()
        return AgentSession.model_validate_json(payload_json)

    def list_sessions(self, repo_id: str | None = None) -> list[AgentSession]:
        """Lists active non-expired sessions, optionally filtered by repo_id."""
        now = time.time()
        with self._connect() as conn:
            if repo_id:
                rows = conn.execute(
                    "SELECT payload_json FROM agent_sessions WHERE repo_id = ? AND expires_ts >= ? ORDER BY last_accessed_ts DESC",
                    (repo_id, now),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM agent_sessions WHERE expires_ts >= ? ORDER BY last_accessed_ts DESC",
                    (now,),
                ).fetchall()
        return [AgentSession.model_validate_json(r[0]) for r in rows]

    def clear(self, repo_id: str | None = None) -> int:
        """Explicitly clears all sessions or sessions for a specific repo_id."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            if repo_id:
                cur = conn.execute("DELETE FROM agent_sessions WHERE repo_id = ?", (repo_id,))
            else:
                cur = conn.execute("DELETE FROM agent_sessions")
            conn.commit()
            return cur.rowcount

    def new_session(
        self,
        repo_id: str,
        repository: str,
        snapshot_id: str,
        task_id: str | None = None,
        context_profile: str = "balanced",
        preflight_intent: ChangeIntent | None = None,
        postflight_verdict: PostflightVerdict | None = None,
    ) -> AgentSession:
        """Creates and persists a fresh bounded AgentSession."""
        sid = f"ags_{sha256_short(f'{repo_id}:{snapshot_id}:{time.time_ns()}', 14)}"
        sess = AgentSession(
            session_id=sid,
            repo_id=repo_id,
            repository=repository,
            task_id=task_id,
            baseline_snapshot_id=snapshot_id,
            latest_snapshot_id=snapshot_id,
            context_profile=context_profile,
            preflight_intent=preflight_intent,
            last_postflight_verdict=postflight_verdict,
            live_watcher_attached=False,
        )
        return self.create_or_update(sess)

    def stats(self) -> dict[str, int]:
        """Returns bounded session storage stats."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(payload_bytes), 0) FROM agent_sessions"
            ).fetchone()
        count, total_bytes = (int(row[0]), int(row[1])) if row else (0, 0)
        disk_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
        return {
            "session_count": count,
            "payload_bytes": total_bytes,
            "disk_bytes": disk_bytes,
            "max_sessions": self.max_sessions,
            "max_bytes": self.max_bytes,
        }


def _safe_json(obj: object) -> str:
    return json.dumps(obj, sort_keys=True)
