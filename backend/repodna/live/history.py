"""Bounded Live Change Timeline store and cross-process SQLite WAL live state registry."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import sqlite3
import sys
import threading
import time
from collections import deque
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from repodna.live.models import (
    LIVE_STATE_SCHEMA_VERSION,
    LiveAlert,
    LiveHistoryEntry,
    LiveSessionInfo,
    LiveSessionState,
)
from repodna.performance.cache import (
    PersistentPerformanceCache,
    _cross_process_rw_lock,
    _restrict_permissions,
    classify_sqlite_error,
)
from repodna.performance.identity import get_default_cache_dir

logger = logging.getLogger("repodna.live.history")

_LIVE_DB_FILENAME = "repodna_live_state.sqlite3"
_LIVE_LOCK_FILENAME = "repodna_live_state.lock"
_BUSY_TIMEOUT_MS = 3000


def is_pid_alive(pid: int | None) -> bool:
    """Cross-platform check whether an OS process ID is still running."""
    if pid is None or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            SYNCHRONIZE = 0x00100000
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            kernel32.GetExitCodeProcess.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            handle = kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, int(pid)
            )
            if not handle:
                return False
            try:
                exit_code = wintypes.DWORD(0)
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return int(exit_code.value) == STILL_ACTIVE
                return False
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    else:
        try:
            os.kill(int(pid), 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            # Process exists but belongs to another user
            return True
        except OSError:
            return False


class LiveStatePersistence:
    """
    Dedicated local SQLite WAL database (`repodna_live_state.sqlite3` inside RepoDNA user cache dir)
    storing:
    1. Bounded live timeline metadata & architectural deltas (never raw source or secrets).
    2. Cross-process live session state & alert summaries for read-only MCP queries.

    Reuses v0.8.0 SQLite WAL concurrency safety: `_cross_process_rw_lock`, `classify_sqlite_error`,
    `BEGIN IMMEDIATE`, `PRAGMA busy_timeout`, and owner-only POSIX file permissions.
    """

    def __init__(
        self,
        state_dir: Path | str | None = None,
        *,
        max_entries_per_session: int = 200,
        max_total_bytes: int = 8 * 1024 * 1024,
    ) -> None:
        self.state_dir = (
            Path(state_dir).resolve() if state_dir is not None else get_default_cache_dir()
        )
        self.db_path = self.state_dir / _LIVE_DB_FILENAME
        self.lock_path = self.state_dir / _LIVE_LOCK_FILENAME
        self.max_entries_per_session = max(10, int(max_entries_per_session))
        self.max_total_bytes = max(65536, int(max_total_bytes))
        self._lock = threading.Lock()
        self._disabled = False
        self._ensure_initialized()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=_BUSY_TIMEOUT_MS / 1000.0,
            isolation_level=None,
        )
        try:
            conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS};")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA temp_store = MEMORY;")
        except Exception:
            conn.close()
            raise
        return conn

    @contextlib.contextmanager
    def _coordinated_conn(self) -> Iterator[sqlite3.Connection]:
        with _cross_process_rw_lock(self.lock_path, exclusive=False, timeout_s=1.0) as acquired:
            if not acquired:
                exc = sqlite3.OperationalError("live state lock busy")
                exc.sqlite_errorcode = getattr(sqlite3, "SQLITE_BUSY", 5)  # type: ignore[attr-defined]
                raise exc
            conn = self._connect()
            try:
                yield conn
            finally:
                conn.close()

    def _quarantine_and_rebuild_corrupt_db(self) -> bool:
        """Safely revalidates, quarantines, and rebuilds a corrupted live state SQLite DB under exclusive lock.

        SEC-09 invariants:
        - Non-blocking exclusive lock acquisition (never waits 2s and double-quarantines a rebuilt DB).
        - Post-lock `PRAGMA quick_check(1)` revalidation: if another process already rebuilt a healthy DB,
          returns True immediately without quarantining.
        - Schema creation executes BEFORE releasing the exclusive lock.
        """
        try:
            with _cross_process_rw_lock(self.lock_path, exclusive=True, timeout_s=0.0) as acquired:
                if not acquired:
                    return False
                # Re-check whether the DB is genuinely corrupt now that we hold exclusive ownership
                if self.db_path.exists():
                    try:
                        probe = self._connect()
                        try:
                            probe.execute("PRAGMA wal_checkpoint(TRUNCATE);").fetchall()
                            chk = probe.execute("PRAGMA quick_check(1);").fetchone()
                            if chk and str(chk[0]).lower() == "ok":
                                self._create_schema(probe)
                                _restrict_permissions(self.db_path, is_dir=False)
                                return True
                        finally:
                            probe.close()
                    except sqlite3.Error as probe_exc:
                        if classify_sqlite_error(probe_exc) != "corrupt":
                            # Transient/busy error — NEVER quarantine a healthy DB
                            return False

                ts = int(time.time())
                for suffix in ("", "-wal", "-shm"):
                    p = Path(f"{self.db_path}{suffix}")
                    if p.exists():
                        quarantined = Path(f"{self.db_path}.corrupt.{ts}{suffix}")
                        try:
                            p.replace(quarantined)
                        except OSError:
                            p.unlink(missing_ok=True)

                # Rebuild fresh schema while STILL holding exclusive lock
                rebuilt = self._connect()
                try:
                    self._create_schema(rebuilt)
                    _restrict_permissions(self.db_path, is_dir=False)
                finally:
                    rebuilt.close()
            return True
        except (OSError, sqlite3.Error) as exc:
            logger.warning("Live state exclusive recovery failed: %s", exc)
            return False

    def _quarantine_corrupt_db(self) -> bool:
        """Backward-compatible alias delegating to exclusive revalidate-quarantine-rebuild."""
        return self._quarantine_and_rebuild_corrupt_db()

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS live_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT OR REPLACE INTO live_meta (key, value) VALUES ('schema_version', ?);",
            (str(LIVE_STATE_SCHEMA_VERSION),),
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS live_sessions (
                session_id TEXT PRIMARY KEY,
                workspace_identity TEXT NOT NULL,
                canonical_root TEXT NOT NULL,
                owner_pid INTEGER NOT NULL,
                state TEXT NOT NULL,
                freshness TEXT NOT NULL,
                session_json TEXT NOT NULL,
                alerts_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            );
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_live_sessions_workspace ON live_sessions (workspace_identity, updated_at DESC);"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS live_history (
                entry_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                workspace_identity TEXT NOT NULL,
                timestamp_epoch REAL NOT NULL,
                size_bytes INTEGER NOT NULL,
                entry_json TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_live_history_session ON live_history (session_id, timestamp_epoch DESC);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_live_history_workspace ON live_history (workspace_identity, timestamp_epoch DESC);"
        )
        conn.execute("COMMIT;")

    def _ensure_initialized(self) -> None:
        with self._lock:
            try:
                self.state_dir.mkdir(parents=True, exist_ok=True)
                _restrict_permissions(self.state_dir, is_dir=True)
                with self._coordinated_conn() as conn:
                    self._create_schema(conn)
                    _restrict_permissions(self.db_path, is_dir=False)
            except sqlite3.Error as exc:
                kind = classify_sqlite_error(exc)
                logger.warning("Live state SQLite initialization issue (%s): %s", kind, exc)
                if kind == "corrupt":
                    if self._quarantine_and_rebuild_corrupt_db():
                        return
                    self._disabled = True
                elif kind == "transient":
                    # Transient contention — do NOT permanently disable persistence or delete DB
                    return
                else:
                    self._disabled = True
            except OSError as exc:
                logger.warning("Live state persistence disabled due to OS error: %s", exc)
                self._disabled = True

    def upsert_session_state(
        self,
        info: LiveSessionInfo,
        alerts: list[LiveAlert],
    ) -> bool:
        """Persist current live session status and alerts for cross-process read-only MCP access."""
        if self._disabled:
            return False
        now = time.time()
        pid = info.owner_pid or os.getpid()
        sess_json = info.model_dump_json()
        alerts_json = json.dumps([a.model_dump(mode="json") for a in alerts[:200]])
        try:
            with self._coordinated_conn() as conn:
                conn.execute("BEGIN IMMEDIATE;")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO live_sessions (
                        session_id, workspace_identity, canonical_root, owner_pid,
                        state, freshness, session_json, alerts_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        info.session_id,
                        info.workspace_identity,
                        info.canonical_root,
                        pid,
                        info.state.value,
                        info.freshness.value,
                        sess_json,
                        alerts_json,
                        now,
                    ),
                )
                conn.execute("COMMIT;")
            return True
        except Exception as exc:
            logger.debug("Failed to persist live session state: %s", exc)
            return False

    def append_history_entry(
        self,
        workspace_identity: str,
        entry: LiveHistoryEntry,
    ) -> bool:
        """Persist a bounded live history entry and enforce per-session and total disk byte caps."""
        if self._disabled:
            return False
        entry_json = entry.model_dump_json()
        size_bytes = len(entry_json.encode("utf-8"))
        ts = entry.timestamp.timestamp()
        try:
            with self._coordinated_conn() as conn:
                conn.execute("BEGIN IMMEDIATE;")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO live_history (
                        entry_id, session_id, workspace_identity, timestamp_epoch, size_bytes, entry_json
                    ) VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (entry.entry_id, entry.session_id, workspace_identity, ts, size_bytes, entry_json),
                )
                # Enforce per-session max entries
                conn.execute(
                    """
                    DELETE FROM live_history
                    WHERE session_id = ?
                      AND entry_id NOT IN (
                          SELECT entry_id FROM live_history
                          WHERE session_id = ?
                          ORDER BY timestamp_epoch DESC
                          LIMIT ?
                      );
                    """,
                    (entry.session_id, entry.session_id, self.max_entries_per_session),
                )
                # Enforce total byte cap across live_history
                total_row = conn.execute("SELECT COALESCE(SUM(size_bytes), 0) FROM live_history;").fetchone()
                total_bytes = int(total_row[0]) if total_row else 0
                if total_bytes > self.max_total_bytes:
                    excess = total_bytes - int(self.max_total_bytes * 0.85)
                    rows = conn.execute(
                        "SELECT entry_id, size_bytes FROM live_history ORDER BY timestamp_epoch ASC;"
                    ).fetchall()
                    to_del: list[str] = []
                    reclaimed = 0
                    for eid, sz in rows:
                        to_del.append(eid)
                        reclaimed += int(sz)
                        if reclaimed >= excess:
                            break
                    if to_del:
                        ph = ",".join("?" for _ in to_del)
                        conn.execute(f"DELETE FROM live_history WHERE entry_id IN ({ph});", to_del)
                conn.execute("COMMIT;")
            return True
        except Exception as exc:
            logger.debug("Failed to persist live history entry: %s", exc)
            return False

    def clear_session_history(self, session_id: str) -> int:
        if self._disabled:
            return 0
        try:
            with self._coordinated_conn() as conn:
                conn.execute("BEGIN IMMEDIATE;")
                cur = conn.execute("DELETE FROM live_history WHERE session_id = ?;", (session_id,))
                deleted = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
                conn.execute("COMMIT;")
                return deleted
        except Exception:
            return 0

    def delete_session(self, session_id: str) -> None:
        if self._disabled:
            return
        try:
            with self._coordinated_conn() as conn:
                conn.execute("BEGIN IMMEDIATE;")
                conn.execute("DELETE FROM live_sessions WHERE session_id = ?;", (session_id,))
                conn.execute("DELETE FROM live_history WHERE session_id = ?;", (session_id,))
                conn.execute("COMMIT;")
        except Exception:
            pass

    def read_latest_workspace_session(
        self,
        workspace_identity: str,
        *,
        stale_heartbeat_seconds: float = 120.0,
    ) -> tuple[LiveSessionInfo | None, list[LiveAlert], bool]:
        """
        Read the latest live session state for `workspace_identity` from SQLite WAL.

        Honesty invariant:
        - Checks OS PID liveness (`is_pid_alive(owner_pid)`) AND heartbeat recency.
        - Never claims a crashed/dead process session is actively watching.
        Returns `(session_info_or_none, alerts, is_owner_alive)`.
        """
        if self._disabled or not self.db_path.exists():
            return None, [], False
        try:
            with self._coordinated_conn() as conn:
                row = conn.execute(
                    """
                    SELECT owner_pid, state, session_json, alerts_json, updated_at
                    FROM live_sessions
                    WHERE workspace_identity = ?
                    ORDER BY updated_at DESC
                    LIMIT 1;
                    """,
                    (workspace_identity,),
                ).fetchone()
            if row is None:
                return None, [], False
            owner_pid, state_val, sess_json, alerts_json, updated_at = row
            info = LiveSessionInfo.model_validate_json(sess_json)
            raw_alerts = json.loads(alerts_json)
            alerts = [LiveAlert.model_validate(a) for a in raw_alerts] if isinstance(raw_alerts, list) else []

            age_s = max(0.0, time.time() - float(updated_at))
            alive = (
                state_val not in (LiveSessionState.STOPPED.value, LiveSessionState.FAILED.value)
                and is_pid_alive(int(owner_pid))
                and age_s <= stale_heartbeat_seconds
            )
            if not alive and info.state not in (LiveSessionState.STOPPED, LiveSessionState.FAILED):
                # Process died or heartbeat expired -> disclose honestly as STOPPED / STALE
                info = info.model_copy(
                    update={
                        "state": LiveSessionState.STOPPED,
                        "health_status": "stopped",
                        "analysis_in_progress": False,
                    }
                )
            return info, alerts, alive
        except Exception as exc:
            logger.debug("Failed reading cross-process live session state: %s", exc)
            return None, [], False

    def read_workspace_history(
        self,
        workspace_identity: str,
        *,
        session_id: str | None = None,
        limit: int = 50,
    ) -> list[LiveHistoryEntry]:
        if self._disabled or not self.db_path.exists():
            return []
        try:
            with self._coordinated_conn() as conn:
                if session_id:
                    rows = conn.execute(
                        """
                        SELECT entry_json FROM live_history
                        WHERE workspace_identity = ? AND session_id = ?
                        ORDER BY timestamp_epoch DESC
                        LIMIT ?;
                        """,
                        (workspace_identity, session_id, max(1, min(200, int(limit)))),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT entry_json FROM live_history
                        WHERE workspace_identity = ?
                        ORDER BY timestamp_epoch DESC
                        LIMIT ?;
                        """,
                        (workspace_identity, max(1, min(200, int(limit)))),
                    ).fetchall()
            out: list[LiveHistoryEntry] = []
            for (raw,) in rows:
                try:
                    out.append(LiveHistoryEntry.model_validate_json(raw))
                except Exception:
                    continue
            return out
        except Exception:
            return []


class LiveHistoryStore:
    """
    Per-session bounded working-tree change timeline (distinct from Git Time Machine).

    - Enforces both `max_entries` and `max_bytes` retention caps.
    - Stores metadata & architectural deltas only (never raw source code or secrets).
    - Safely reports evicted cache snapshots as `snapshot_available=False`.
    """

    def __init__(
        self,
        *,
        session_id: str,
        workspace_identity: str,
        max_entries: int = 200,
        max_bytes: int = 8 * 1024 * 1024,
        persistence: LiveStatePersistence | None = None,
        perf_cache: PersistentPerformanceCache | None = None,
    ) -> None:
        self.session_id = session_id
        self.workspace_identity = workspace_identity
        self.max_entries = max(10, int(max_entries))
        self.max_bytes = max(65536, int(max_bytes))
        self._persistence = persistence
        self._perf_cache = perf_cache

        self._lock = threading.Lock()
        self._entries: deque[tuple[LiveHistoryEntry, int]] = deque()
        self._estimated_bytes = 0

    def append(self, entry: LiveHistoryEntry) -> LiveHistoryEntry:
        """Append a bounded history entry, evicting oldest entries when count or byte limits are reached."""
        encoded_size = len(entry.model_dump_json().encode("utf-8"))
        with self._lock:
            self._entries.append((entry, encoded_size))
            self._estimated_bytes += encoded_size

            while len(self._entries) > self.max_entries or (
                self._estimated_bytes > self.max_bytes and len(self._entries) > 1
            ):
                _, dropped_sz = self._entries.popleft()
                self._estimated_bytes = max(0, self._estimated_bytes - dropped_sz)

        if self._persistence is not None:
            self._persistence.append_history_entry(self.workspace_identity, entry)

        return entry

    def list_entries(
        self,
        limit: int = 50,
        *,
        available_snapshot_ids: set[str] | None = None,
    ) -> list[LiveHistoryEntry]:
        """Return newest-first history entries with honest snapshot availability flags."""
        with self._lock:
            raw = list(reversed(self._entries))[: max(1, min(self.max_entries, int(limit)))]

        out: list[LiveHistoryEntry] = []
        for entry, _ in raw:
            snap_ok = entry.snapshot_available
            if entry.snapshot_identity and available_snapshot_ids is not None:
                snap_ok = entry.snapshot_identity in available_snapshot_ids
            if snap_ok != entry.snapshot_available:
                out.append(entry.model_copy(update={"snapshot_available": snap_ok}))
            else:
                out.append(entry.model_copy())
        return out

    def stats(self) -> tuple[int, int]:
        """Return `(entries_count, estimated_bytes)`."""
        with self._lock:
            return len(self._entries), self._estimated_bytes

    def clear(self) -> int:
        """User-controlled clear of this session's live change history."""
        with self._lock:
            cleared = len(self._entries)
            self._entries.clear()
            self._estimated_bytes = 0
        if self._persistence is not None:
            self._persistence.clear_session_history(self.session_id)
        return cleared


def _now_utc() -> datetime:
    return datetime.now(UTC)


def summarize_live_state_for_mcp(
    workspace_identity: str,
    *,
    persistence: LiveStatePersistence | None = None,
    in_process_info: LiveSessionInfo | None = None,
    in_process_alerts: list[LiveAlert] | None = None,
    in_process_history: list[LiveHistoryEntry] | None = None,
) -> dict[str, Any]:
    """
    Assemble honest cross-process live session metadata for read-only MCP tools.
    Prefers verified in-process session if present, else queries local SQLite WAL with PID check.
    """
    if in_process_info is not None:
        return {
            "session_available": in_process_info.state
            not in (LiveSessionState.STOPPED, LiveSessionState.FAILED),
            "source": "in_process",
            "session": in_process_info.model_dump(mode="json"),
            "alerts": [a.model_dump(mode="json") for a in (in_process_alerts or [])],
            "recent_history": [h.model_dump(mode="json") for h in (in_process_history or [])],
            "checked_at": _now_utc().isoformat(),
        }

    store = persistence or LiveStatePersistence()
    info, alerts, owner_alive = store.read_latest_workspace_session(workspace_identity)
    if info is None:
        return {
            "session_available": False,
            "source": "persisted_wal",
            "reason": "No active or recent live monitoring session found for this workspace.",
            "session": None,
            "alerts": [],
            "recent_history": [],
            "checked_at": _now_utc().isoformat(),
        }

    history = store.read_workspace_history(workspace_identity, session_id=info.session_id, limit=20)
    return {
        "session_available": owner_alive,
        "source": "persisted_wal",
        "owner_alive": owner_alive,
        "session": info.model_dump(mode="json"),
        "alerts": [a.model_dump(mode="json") for a in alerts],
        "recent_history": [h.model_dump(mode="json") for h in history],
        "checked_at": _now_utc().isoformat(),
    }
