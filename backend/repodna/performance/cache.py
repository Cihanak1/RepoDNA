"""Persistent SQLite WAL Content-Addressable Cache for RepoDNA Performance Engine.

Guarantees:
- Pure JSON + zlib serialization with SHA-256 payload checksums (zero pickle / zero eval).
- SQLite WAL mode + BEGIN IMMEDIATE + busy_timeout for safe concurrent readers/writers.
- Atomic commits with strict schema versioning and automatic corruption self-healing.
- Configurable disk quota with LRU eviction across Layer-1 file/brain artifacts and Layer-2 snapshots.
- Stored outside analyzed repositories in user-owned application cache directory.
"""

from __future__ import annotations

import contextlib
import gc
import hashlib
import logging
import os
import sqlite3
import sys
import threading
import time
import zlib
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any, TypeVar

from repodna.performance.identity import (
    CACHE_SCHEMA_VERSION,
    get_default_cache_dir,
)
from repodna.performance.models import (
    CachedBrainFileArtifact,
    CachedFileArtifact,
    CacheStatsReport,
    SnapshotManifest,
    WorkspaceCacheSummary,
)
from repodna.schemas.models import AnalysisResult

logger = logging.getLogger("repodna.performance.cache")

DEFAULT_QUOTA_BYTES = 512 * 1024 * 1024  # 512 MB
MIN_QUOTA_BYTES = 64 * 1024  # 64 KB floor (allows deterministic small-quota testing)
_BUSY_TIMEOUT_MS = 5000
_TRANSIENT_RETRY_ATTEMPTS = 3
_SQLITE_CHUNK = 400

# Bounded decompression limits (prevents zip-bomb RAM exhaustion while supporting large valid artifacts)
MAX_FILE_ARTIFACT_DECOMPRESSED_BYTES = 16 * 1024 * 1024  # 16 MB
MAX_BRAIN_ARTIFACT_DECOMPRESSED_BYTES = 32 * 1024 * 1024  # 32 MB
MAX_SNAPSHOT_DECOMPRESSED_BYTES = 128 * 1024 * 1024  # 128 MB

_T = TypeVar("_T")

# Primary SQLite error codes (extended codes mask to primary via `code & 0xFF`)
_SQLITE_CORRUPT_PRIMARY = frozenset(
    {
        getattr(sqlite3, "SQLITE_CORRUPT", 11),
        getattr(sqlite3, "SQLITE_NOTADB", 26),
    }
)
_SQLITE_TRANSIENT_PRIMARY = frozenset(
    {
        getattr(sqlite3, "SQLITE_BUSY", 5),
        getattr(sqlite3, "SQLITE_LOCKED", 6),
        getattr(sqlite3, "SQLITE_PROTOCOL", 15),
    }
)


def classify_sqlite_error(exc: Exception) -> str:
    """
    Classify a database exception into one of three disjoint operational categories:
    - "corrupt": Verified SQLite corruption or non-database file (SQLITE_CORRUPT, SQLITE_NOTADB).
    - "transient": Temporary contention / lock conflict (SQLITE_BUSY, SQLITE_LOCKED, SQLITE_PROTOCOL).
    - "operational": Non-corruption I/O, permission, disk-full, read-only, or other errors
      (SQLITE_READONLY, SQLITE_FULL, SQLITE_IOERR, SQLITE_CANTOPEN, etc.).

    Never classifies transient or operational errors as corruption.
    """
    if not isinstance(exc, sqlite3.Error):
        return "operational"

    raw_code = getattr(exc, "sqlite_errorcode", None)
    if isinstance(raw_code, int):
        primary_code = raw_code & 0xFF
        if primary_code in _SQLITE_CORRUPT_PRIMARY:
            return "corrupt"
        if primary_code in _SQLITE_TRANSIENT_PRIMARY:
            return "transient"
        return "operational"

    msg = str(exc).lower()
    if "file is not a database" in msg or "database disk image is malformed" in msg or "malformed" in msg:
        return "corrupt"
    if "database is locked" in msg or "database table is locked" in msg or "database schema is locked" in msg:
        return "transient"
    return "operational"


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _WIN_OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    _WIN_LOCKFILE_FAIL_IMMEDIATELY = 0x00000001
    _WIN_LOCKFILE_EXCLUSIVE_LOCK = 0x00000002
    _win_k32 = ctypes.windll.kernel32
    _win_k32.LockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_WIN_OVERLAPPED),
    ]
    _win_k32.LockFileEx.restype = wintypes.BOOL
    _win_k32.UnlockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_WIN_OVERLAPPED),
    ]
    _win_k32.UnlockFileEx.restype = wintypes.BOOL


@contextlib.contextmanager
def _cross_process_rw_lock(
    lock_path: Path,
    *,
    exclusive: bool,
    timeout_s: float = 0.0,
) -> Iterator[bool]:
    """
    Cross-process reader/writer advisory lock coordinating ALL normal cache connections
    (shared lock) with destructive corruption recovery (exclusive lock).

    - Shared lock (`exclusive=False`): unlimited concurrent normal SQLite connections
      can run in parallel, while preventing recovery from unlinking files under active users.
    - Exclusive lock (`exclusive=True`): succeeds ONLY when ZERO coordinated connections
      (readers or writers) and ZERO other recovery processes hold the lock, and is held
      continuously across probe -> unlink -> schema rebuild to eliminate TOCTOU races.
    """
    fd: int | None = None
    locked = False
    win_handle: int | None = None
    win_ov: Any = None

    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        deadline = time.monotonic() + max(0.0, timeout_s)

        if sys.platform == "win32":
            import msvcrt

            win_handle = msvcrt.get_osfhandle(fd)
            flags = _WIN_LOCKFILE_FAIL_IMMEDIATELY | (
                _WIN_LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0
            )
            while True:
                win_ov = _WIN_OVERLAPPED()
                if _win_k32.LockFileEx(win_handle, flags, 0, 1, 0, ctypes.byref(win_ov)) != 0:
                    locked = True
                    break
                if time.monotonic() >= deadline:
                    locked = False
                    break
                time.sleep(0.01)
        else:
            import fcntl

            op = (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB
            while True:
                try:
                    fcntl.flock(fd, op)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        locked = False
                        break
                    time.sleep(0.01)

        yield locked
    except OSError:
        yield False
    finally:
        if fd is not None:
            if locked:
                try:
                    if sys.platform == "win32":
                        if win_handle is not None and win_ov is not None:
                            _win_k32.UnlockFileEx(win_handle, 0, 1, 0, ctypes.byref(win_ov))
                    else:
                        import fcntl

                        fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
            try:
                os.close(fd)
            except OSError:
                pass


@contextlib.contextmanager
def _cross_process_recovery_lock(lock_path: Path) -> Iterator[bool]:
    """Acquire a non-blocking exclusive cross-process recovery lock."""
    with _cross_process_rw_lock(lock_path, exclusive=True, timeout_s=0.0) as acquired:
        yield acquired


def _restrict_permissions(path: Path, is_dir: bool = False) -> None:
    """Restrict permissions on POSIX so cached metadata from private repos is owner-only."""
    if sys.platform == "win32":
        return
    try:
        os.chmod(path, 0o700 if is_dir else 0o600)
    except OSError:
        pass


def _compress_json(payload_json: str) -> tuple[bytes, str]:
    raw_bytes = payload_json.encode("utf-8")
    digest = hashlib.sha256(raw_bytes).hexdigest()
    compressed = zlib.compress(raw_bytes, level=6)
    return compressed, digest


def _decompress_json(
    compressed: bytes,
    expected_sha256: str,
    max_decompressed_bytes: int = MAX_SNAPSHOT_DECOMPRESSED_BYTES,
) -> str | None:
    """
    Safely decompress a zlib JSON payload with strict upper-bound memory protection.

    Rejects:
    - Oversized outputs (zip bombs / manipulated streams exceeding `max_decompressed_bytes`)
    - Truncated zlib streams (`not decompressor.eof`)
    - Malformed zlib streams (`zlib.error`)
    - SHA-256 checksum mismatches
    - Invalid UTF-8 sequences
    """
    if not isinstance(compressed, (bytes, bytearray, memoryview)) or not compressed:
        return None
    limit = max(1, int(max_decompressed_bytes))
    try:
        decomp = zlib.decompressobj()
        chunk = decomp.decompress(compressed, limit + 1)
        if len(chunk) > limit or decomp.unconsumed_tail:
            return None
        remaining = limit - len(chunk)
        tail = decomp.flush(remaining + 1)
        if len(chunk) + len(tail) > limit:
            return None
        if not decomp.eof:
            return None
        raw_bytes = chunk + tail if tail else chunk
    except zlib.error:
        return None
    if hashlib.sha256(raw_bytes).hexdigest() != expected_sha256:
        return None
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return None


class PersistentPerformanceCache:
    """Thread-safe, multi-process-safe SQLite WAL content-addressable artifact cache."""

    def __init__(
        self,
        cache_dir: Path | str | None = None,
        quota_bytes: int = DEFAULT_QUOTA_BYTES,
        busy_timeout_ms: int = _BUSY_TIMEOUT_MS,
    ) -> None:
        self.cache_dir = Path(cache_dir).resolve() if cache_dir is not None else get_default_cache_dir()
        self.db_path = self.cache_dir / "repodna_perf_cache.sqlite3"
        self.recovery_lock_path = self.cache_dir / "repodna_perf_cache.recovery.lock"
        self.quota_bytes = max(MIN_QUOTA_BYTES, int(quota_bytes))
        self.busy_timeout_ms = max(25, int(busy_timeout_ms))
        self._lock = threading.Lock()
        self._corrupted_recovered = 0
        self._transient_degradations = 0
        self._disabled = False
        self._last_compaction_at = 0.0
        self._ensure_initialized()

    @property
    def corrupted_entries_recovered(self) -> int:
        return self._corrupted_recovered

    @property
    def transient_degradations(self) -> int:
        return self._transient_degradations

    def _connect(self, *, timeout_ms: int | None = None) -> sqlite3.Connection:
        eff_timeout_ms = self.busy_timeout_ms if timeout_ms is None else max(10, int(timeout_ms))
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=eff_timeout_ms / 1000.0,
            isolation_level=None,  # Explicit transaction control (BEGIN IMMEDIATE)
        )
        try:
            conn.execute(f"PRAGMA busy_timeout = {eff_timeout_ms};")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA temp_store = MEMORY;")
        except Exception:
            conn.close()
            raise
        return conn

    @contextlib.contextmanager
    def _open_coordinated_connection(
        self, *, timeout_ms: int | None = None
    ) -> Iterator[sqlite3.Connection]:
        """
        Open a normal SQLite cache connection while holding the shared cross-process RW lock.

        Ensures recovery (`LOCK_EX`) can never unlink files while ANY coordinated RepoDNA
        connection is open or opening, and normal connections never race mid-recovery.
        """
        eff_timeout_ms = self.busy_timeout_ms if timeout_ms is None else max(10, int(timeout_ms))
        lock_wait_s = min(1.0, eff_timeout_ms / 1000.0)
        with _cross_process_rw_lock(
            self.recovery_lock_path, exclusive=False, timeout_s=lock_wait_s
        ) as acquired:
            if not acquired:
                busy_exc = sqlite3.OperationalError("cache recovery in progress (shared lock busy)")
                busy_exc.sqlite_errorcode = getattr(sqlite3, "SQLITE_BUSY", 5)  # type: ignore[attr-defined]
                raise busy_exc
            conn = self._connect(timeout_ms=eff_timeout_ms)
            try:
                yield conn
            finally:
                conn.close()

    def _run_with_transient_retry(self, operation: Callable[[], _T]) -> _T:
        """Execute a SQLite operation with bounded backoff retries on transient lock contention."""
        delay = 0.02
        for attempt in range(_TRANSIENT_RETRY_ATTEMPTS):
            try:
                return operation()
            except sqlite3.Error as exc:
                if classify_sqlite_error(exc) == "transient" and attempt < _TRANSIENT_RETRY_ATTEMPTS - 1:
                    time.sleep(delay)
                    delay = min(0.15, delay * 2.0)
                    continue
                raise
        raise RuntimeError("Unreachable retry loop exit")

    def _ensure_initialized(self) -> None:
        with self._lock:
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                _restrict_permissions(self.cache_dir, is_dir=True)
                self._run_with_transient_retry(self._init_schema_coordinated_locked)
            except sqlite3.Error as exc:
                kind = classify_sqlite_error(exc)
                if kind == "corrupt":
                    self._recover_corrupted_database_locked()
                elif kind == "transient":
                    # Healthy DB is actively locked by another process: NEVER delete it!
                    self._transient_degradations += 1
                    logger.warning(
                        "Persistent cache initialization deferred due to active SQLite contention (%s); "
                        "preserving existing database.",
                        getattr(exc, "sqlite_errorname", exc),
                    )
                else:
                    logger.warning(
                        "Persistent cache disabled due to non-corruption SQLite operational error (%s): %s",
                        getattr(exc, "sqlite_errorname", type(exc).__name__),
                        exc,
                    )
                    self._disabled = True
            except OSError as exc:
                logger.warning("Persistent cache disabled due to filesystem error: %s", exc)
                self._disabled = True

    def _init_schema_coordinated_locked(self) -> None:
        with self._open_coordinated_connection() as conn:
            self._init_schema_on_connection(conn)

    def _init_schema_locked(self) -> None:
        """Initialize schema directly (caller MUST already hold exclusive cross-process recovery lock)."""
        conn = self._connect()
        try:
            self._init_schema_on_connection(conn)
        finally:
            conn.close()

    def _init_schema_on_connection(self, conn: sqlite3.Connection) -> None:
        try:
            # Enable incremental auto-vacuum on brand-new databases so freed pages can be reclaimed without full VACUUM
            page_count_row = conn.execute("PRAGMA page_count;").fetchone()
            if page_count_row and int(page_count_row[0]) == 0:
                try:
                    conn.execute("PRAGMA auto_vacuum = INCREMENTAL;")
                except sqlite3.Error:
                    pass
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cache_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            row = conn.execute(
                "SELECT value FROM cache_meta WHERE key = 'schema_version';"
            ).fetchone()

            if row is not None and str(row[0]) != str(CACHE_SCHEMA_VERSION):
                # Explicit schema migration / safe invalidation on version mismatch
                conn.execute("DROP TABLE IF EXISTS file_artifacts;")
                conn.execute("DROP TABLE IF EXISTS repo_snapshots;")
                conn.execute("DROP TABLE IF EXISTS brain_artifacts;")
                conn.execute("DROP TABLE IF EXISTS quality_reports;")
                conn.execute(
                    "INSERT OR REPLACE INTO cache_meta (key, value) VALUES ('schema_version', ?);",
                    (str(CACHE_SCHEMA_VERSION),),
                )
            elif row is None:
                conn.execute(
                    "INSERT OR REPLACE INTO cache_meta (key, value) VALUES ('schema_version', ?);",
                    (str(CACHE_SCHEMA_VERSION),),
                )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS file_artifacts (
                    artifact_key TEXT PRIMARY KEY,
                    content_sha256 TEXT NOT NULL,
                    language TEXT NOT NULL,
                    payload_compressed BLOB NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    last_accessed_at REAL NOT NULL
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_file_artifacts_lru ON file_artifacts (last_accessed_at ASC);"
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS repo_snapshots (
                    snapshot_key TEXT PRIMARY KEY,
                    repo_identity TEXT NOT NULL,
                    repo_label TEXT NOT NULL,
                    snapshot_identity TEXT NOT NULL,
                    limits_fp TEXT NOT NULL,
                    resolver_fp TEXT NOT NULL,
                    manifest_compressed BLOB NOT NULL,
                    manifest_sha256 TEXT NOT NULL,
                    result_compressed BLOB NOT NULL,
                    result_sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    last_accessed_at REAL NOT NULL
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_repo_snapshots_lookup ON repo_snapshots (repo_identity, limits_fp, last_accessed_at DESC);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_repo_snapshots_lru ON repo_snapshots (last_accessed_at ASC);"
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS brain_artifacts (
                    brain_key TEXT PRIMARY KEY,
                    content_sha256 TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    payload_compressed BLOB NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    last_accessed_at REAL NOT NULL
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_brain_artifacts_lru ON brain_artifacts (last_accessed_at ASC);"
            )

            conn.execute("COMMIT;")
            _restrict_permissions(self.db_path, is_dir=False)
        except Exception:
            try:
                conn.execute("ROLLBACK;")
            except sqlite3.Error:
                pass
            raise

    def _verify_corruption_and_no_active_users_locked(self) -> str:
        """
        Re-verify database integrity AND check for active external WAL readers/writers
        while the caller already holds the exclusive cross-process RW lock (`LOCK_EX`).

        Important SQLite WAL invariant:
        In WAL mode, `BEGIN EXCLUSIVE` alone does NOT guarantee no active WAL readers exist.
        Therefore we ALSO run `PRAGMA wal_checkpoint(TRUNCATE)`, which returns `(busy, log, checkpointed)`
        with `busy != 0` whenever ANY active WAL reader or writer (even an external uncoordinated
        process not using our lockfile) holds a WAL read mark.

        Returns:
          - "corrupt_idle": Confirmed SQLite corruption/NOTADB and zero active WAL readers/writers.
          - "healthy": Database is healthy (e.g., already recovered by another process).
          - "busy_or_operational": Active WAL reader/writer or non-corruption operational error; MUST NOT unlink.
        """
        if not self.db_path.exists():
            return "healthy"
        try:
            if self.db_path.stat().st_size == 0:
                return "healthy"
        except OSError:
            return "busy_or_operational"

        probe_conn: sqlite3.Connection | None = None
        try:
            probe_conn = sqlite3.connect(
                str(self.db_path),
                timeout=0.05,
                isolation_level=None,
            )
            probe_conn.execute("PRAGMA busy_timeout = 50;")

            # 1. Detect active external WAL readers/writers BEFORE any destructive decision.
            #    In WAL mode, `BEGIN EXCLUSIVE` alone does NOT block active WAL readers, and
            #    `wal_checkpoint(TRUNCATE)` returns busy=0 when the WAL is empty!
            #    Combining `PRAGMA wal_checkpoint(TRUNCATE)` + `PRAGMA locking_mode = EXCLUSIVE`
            #    + `BEGIN EXCLUSIVE` acquires ALL WAL read-mark slots exclusively and immediately
            #    raises SQLITE_BUSY (5) if ANY external WAL reader or writer is active.
            ckpt_row = probe_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);").fetchone()
            if ckpt_row is not None and int(ckpt_row[0]) != 0:
                return "busy_or_operational"

            # 2. Acquire full exclusive SQLite WAL lock (blocks on ANY active reader or writer!)
            probe_conn.execute("PRAGMA locking_mode = EXCLUSIVE;")
            probe_conn.execute("BEGIN EXCLUSIVE;")
            rows = probe_conn.execute("PRAGMA quick_check(1);").fetchall()
            try:
                probe_conn.execute("ROLLBACK;")
                probe_conn.execute("PRAGMA locking_mode = NORMAL;")
            except sqlite3.Error:
                pass
            if rows and len(rows) == 1 and str(rows[0][0]).lower() == "ok":
                return "healthy"
            return "corrupt_idle"
        except sqlite3.Error as exc:
            kind = classify_sqlite_error(exc)
            if kind == "corrupt":
                # Even if quick_check raised SQLITE_CORRUPT, check whether WAL checkpoint saw an active reader
                if probe_conn is not None:
                    try:
                        ckpt_after = probe_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);").fetchone()
                        if ckpt_after is not None and int(ckpt_after[0]) != 0:
                            return "busy_or_operational"
                    except sqlite3.Error as ckpt_exc:
                        if classify_sqlite_error(ckpt_exc) != "corrupt":
                            return "busy_or_operational"
                return "corrupt_idle"
            # SQLITE_BUSY / SQLITE_LOCKED / SQLITE_READONLY / SQLITE_IOERR -> NEVER unlink!
            return "busy_or_operational"
        except OSError:
            return "busy_or_operational"
        finally:
            if probe_conn is not None:
                try:
                    probe_conn.close()
                except sqlite3.Error:
                    pass

    def _recover_corrupted_database_locked(self) -> bool:
        """
        Safely rebuild a verified-corrupted SQLite database under cross-process lock coordination.
        Never unlinks files if another process holds the recovery lock or an active SQLite lock.
        Returns True if corruption recovery actually rebuilt the database, False otherwise.
        """
        with _cross_process_recovery_lock(self.recovery_lock_path) as acquired:
            if not acquired:
                self._transient_degradations += 1
                logger.warning(
                    "Skipping cache recovery at %s because another process holds the recovery lock.",
                    self.db_path,
                )
                return False

            verdict = self._verify_corruption_and_no_active_users_locked()
            if verdict == "healthy":
                try:
                    self._init_schema_locked()
                    self._disabled = False
                except Exception as exc:
                    logger.warning("Cache schema check after concurrent recovery degraded: %s", exc)
                return False
            if verdict != "corrupt_idle":
                self._transient_degradations += 1
                logger.warning(
                    "Aborting cache unlink at %s: database is actively in use or hit non-corruption error.",
                    self.db_path,
                )
                return False

            logger.warning("Verified corrupted RepoDNA cache database at %s; rebuilding cleanly.", self.db_path)
            gc.collect()
            unlink_failed = False
            for suffix in ("", "-wal", "-shm"):
                p = Path(f"{self.db_path}{suffix}")
                for attempt in range(3):
                    try:
                        if p.exists():
                            p.unlink()
                        break
                    except OSError:
                        if attempt < 2:
                            time.sleep(0.02 * (attempt + 1))
                        else:
                            unlink_failed = True

            if unlink_failed:
                self._transient_degradations += 1
                logger.warning(
                    "Unable to unlink locked cache files at %s; degrading non-destructively.",
                    self.db_path,
                )
                return False

            try:
                self._init_schema_locked()
                self._corrupted_recovered += 1
                self._disabled = False
                return True
            except Exception as exc:
                logger.warning("Failed to rebuild cache database; disabling cache for session: %s", exc)
                self._disabled = True
                return False

    def _handle_db_error(self, exc: Exception) -> bool:
        """
        Classify and handle a database error safely.
        Returns True ONLY if the error was verified corruption (NOT transient/operational).
        """
        kind = classify_sqlite_error(exc)
        if kind == "corrupt":
            with self._lock:
                self._recover_corrupted_database_locked()
            return True
        if kind == "transient":
            self._transient_degradations += 1
            logger.warning(
                "Cache operation degraded gracefully due to SQLite lock contention (%s); preserving database.",
                getattr(exc, "sqlite_errorname", exc),
            )
            return False

        logger.warning(
            "Cache operation degraded gracefully due to operational error (%s): %s",
            getattr(exc, "sqlite_errorname", type(exc).__name__),
            exc,
        )
        return False

    # -------------------------------------------------------------------------
    # Layer 1: Content-Addressable File Parse Artifacts
    # -------------------------------------------------------------------------

    def get_file_artifacts_many(
        self, artifact_keys: Iterable[str]
    ) -> tuple[dict[str, CachedFileArtifact], int]:
        """
        Batch-fetch Layer-1 file artifacts by key.
        Returns (valid_artifacts_by_key, corrupted_count_purged).
        """
        keys = list(dict.fromkeys(artifact_keys))
        if self._disabled or not keys:
            return {}, 0

        found: dict[str, CachedFileArtifact] = {}
        corrupted_keys: list[str] = []
        hit_keys: list[str] = []

        try:
            with self._open_coordinated_connection() as conn:
                for start in range(0, len(keys), _SQLITE_CHUNK):
                    chunk = keys[start : start + _SQLITE_CHUNK]
                    placeholders = ",".join("?" for _ in chunk)
                    rows = conn.execute(
                        f"SELECT artifact_key, payload_compressed, payload_sha256 "
                        f"FROM file_artifacts WHERE artifact_key IN ({placeholders});",
                        chunk,
                    ).fetchall()
                    for akey, blob, sha in rows:
                        raw_json = _decompress_json(
                            blob, sha, max_decompressed_bytes=MAX_FILE_ARTIFACT_DECOMPRESSED_BYTES
                        )
                        if raw_json is None:
                            corrupted_keys.append(akey)
                            continue
                        try:
                            artifact = CachedFileArtifact.model_validate_json(raw_json)
                            if artifact.schema_version != CACHE_SCHEMA_VERSION:
                                corrupted_keys.append(akey)
                                continue
                            found[akey] = artifact
                            hit_keys.append(akey)
                        except Exception:
                            corrupted_keys.append(akey)

                if corrupted_keys or hit_keys:
                    now = time.time()
                    try:
                        conn.execute("BEGIN IMMEDIATE;")
                        if corrupted_keys:
                            for start in range(0, len(corrupted_keys), _SQLITE_CHUNK):
                                c_chunk = corrupted_keys[start : start + _SQLITE_CHUNK]
                                ph = ",".join("?" for _ in c_chunk)
                                conn.execute(
                                    f"DELETE FROM file_artifacts WHERE artifact_key IN ({ph});",
                                    c_chunk,
                                )
                        if hit_keys:
                            for start in range(0, len(hit_keys), _SQLITE_CHUNK):
                                h_chunk = hit_keys[start : start + _SQLITE_CHUNK]
                                ph = ",".join("?" for _ in h_chunk)
                                conn.execute(
                                    f"UPDATE file_artifacts SET last_accessed_at = ? WHERE artifact_key IN ({ph});",
                                    [now, *h_chunk],
                                )
                        conn.execute("COMMIT;")
                    except sqlite3.Error:
                        try:
                            conn.execute("ROLLBACK;")
                        except sqlite3.Error:
                            pass
        except Exception as exc:
            self._handle_db_error(exc)
            return {}, len(corrupted_keys)

        if corrupted_keys:
            self._corrupted_recovered += len(corrupted_keys)
        return found, len(corrupted_keys)

    def put_file_artifacts_many(self, items: dict[str, CachedFileArtifact]) -> bool:
        """Atomically persist a batch of Layer-1 file artifacts."""
        if self._disabled or not items:
            return False

        now = time.time()
        rows: list[tuple[str, str, str, bytes, str, int, float, float]] = []
        for akey, artifact in items.items():
            payload_json = artifact.model_dump_json()
            comp, digest = _compress_json(payload_json)
            rows.append(
                (
                    akey,
                    artifact.content_sha256,
                    artifact.language,
                    comp,
                    digest,
                    len(comp),
                    now,
                    now,
                )
            )

        def _do_put() -> None:
            with self._open_coordinated_connection() as conn:
                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO file_artifacts (
                            artifact_key, content_sha256, language,
                            payload_compressed, payload_sha256, size_bytes,
                            created_at, last_accessed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        rows,
                    )
                    conn.execute("COMMIT;")
                except Exception:
                    try:
                        conn.execute("ROLLBACK;")
                    except sqlite3.Error:
                        pass
                    raise

        try:
            self._run_with_transient_retry(_do_put)
            self._enforce_quota_if_needed()
            return True
        except Exception as exc:
            self._handle_db_error(exc)
            return False

    # -------------------------------------------------------------------------
    # Layer 1B: Content-Addressable Deep Brain Extraction Artifacts
    # -------------------------------------------------------------------------

    def get_brain_artifacts_many(
        self, brain_keys: Iterable[str]
    ) -> tuple[dict[str, CachedBrainFileArtifact], int]:
        keys = list(dict.fromkeys(brain_keys))
        if self._disabled or not keys:
            return {}, 0

        found: dict[str, CachedBrainFileArtifact] = {}
        corrupted_keys: list[str] = []
        hit_keys: list[str] = []

        try:
            with self._open_coordinated_connection() as conn:
                for start in range(0, len(keys), _SQLITE_CHUNK):
                    chunk = keys[start : start + _SQLITE_CHUNK]
                    ph = ",".join("?" for _ in chunk)
                    rows = conn.execute(
                        f"SELECT brain_key, payload_compressed, payload_sha256 "
                        f"FROM brain_artifacts WHERE brain_key IN ({ph});",
                        chunk,
                    ).fetchall()
                    for bkey, blob, sha in rows:
                        raw_json = _decompress_json(
                            blob, sha, max_decompressed_bytes=MAX_BRAIN_ARTIFACT_DECOMPRESSED_BYTES
                        )
                        if raw_json is None:
                            corrupted_keys.append(bkey)
                            continue
                        try:
                            art = CachedBrainFileArtifact.model_validate_json(raw_json)
                            if art.schema_version != CACHE_SCHEMA_VERSION:
                                corrupted_keys.append(bkey)
                                continue
                            found[bkey] = art
                            hit_keys.append(bkey)
                        except Exception:
                            corrupted_keys.append(bkey)

                if corrupted_keys or hit_keys:
                    now = time.time()
                    try:
                        conn.execute("BEGIN IMMEDIATE;")
                        if corrupted_keys:
                            for start in range(0, len(corrupted_keys), _SQLITE_CHUNK):
                                c_chunk = corrupted_keys[start : start + _SQLITE_CHUNK]
                                ph = ",".join("?" for _ in c_chunk)
                                conn.execute(
                                    f"DELETE FROM brain_artifacts WHERE brain_key IN ({ph});",
                                    c_chunk,
                                )
                        if hit_keys:
                            for start in range(0, len(hit_keys), _SQLITE_CHUNK):
                                h_chunk = hit_keys[start : start + _SQLITE_CHUNK]
                                ph = ",".join("?" for _ in h_chunk)
                                conn.execute(
                                    f"UPDATE brain_artifacts SET last_accessed_at = ? WHERE brain_key IN ({ph});",
                                    [now, *h_chunk],
                                )
                        conn.execute("COMMIT;")
                    except sqlite3.Error:
                        try:
                            conn.execute("ROLLBACK;")
                        except sqlite3.Error:
                            pass
        except Exception as exc:
            self._handle_db_error(exc)
            return {}, len(corrupted_keys)

        if corrupted_keys:
            self._corrupted_recovered += len(corrupted_keys)
        return found, len(corrupted_keys)

    def put_brain_artifacts_many(self, items: dict[str, CachedBrainFileArtifact]) -> bool:
        if self._disabled or not items:
            return False

        now = time.time()
        rows: list[tuple[str, str, str, bytes, str, int, float, float]] = []
        for bkey, art in items.items():
            comp, digest = _compress_json(art.model_dump_json())
            rows.append(
                (
                    bkey,
                    art.content_sha256,
                    art.file_path,
                    comp,
                    digest,
                    len(comp),
                    now,
                    now,
                )
            )

        def _do_put_brain() -> None:
            with self._open_coordinated_connection() as conn:
                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO brain_artifacts (
                            brain_key, content_sha256, rel_path,
                            payload_compressed, payload_sha256, size_bytes,
                            created_at, last_accessed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        rows,
                    )
                    conn.execute("COMMIT;")
                except Exception:
                    try:
                        conn.execute("ROLLBACK;")
                    except sqlite3.Error:
                        pass
                    raise

        try:
            self._run_with_transient_retry(_do_put_brain)
            self._enforce_quota_if_needed()
            return True
        except Exception as exc:
            self._handle_db_error(exc)
            return False

    # -------------------------------------------------------------------------
    # Layer 2: Repository Snapshots & Manifests
    # -------------------------------------------------------------------------

    def get_exact_snapshot(
        self, snapshot_key: str
    ) -> tuple[SnapshotManifest | None, AnalysisResult | None, bool]:
        """
        Lookup an exact repository snapshot by key.
        Returns (manifest, analysis_result, was_corrupted).
        """
        if self._disabled:
            return None, None, False

        try:
            with self._open_coordinated_connection() as conn:
                row = conn.execute(
                    """
                    SELECT manifest_compressed, manifest_sha256, result_compressed, result_sha256
                    FROM repo_snapshots
                    WHERE snapshot_key = ?;
                    """,
                    (snapshot_key,),
                ).fetchone()
                if row is None:
                    return None, None, False

                m_blob, m_sha, r_blob, r_sha = row
                m_json = _decompress_json(m_blob, m_sha)
                r_json = _decompress_json(r_blob, r_sha)
                if m_json is None or r_json is None:
                    self._delete_corrupted_snapshot(conn, snapshot_key)
                    return None, None, True

                try:
                    manifest = SnapshotManifest.model_validate_json(m_json)
                    result = AnalysisResult.model_validate_json(r_json)
                    if manifest.schema_version != CACHE_SCHEMA_VERSION:
                        self._delete_corrupted_snapshot(conn, snapshot_key)
                        return None, None, True
                except Exception:
                    self._delete_corrupted_snapshot(conn, snapshot_key)
                    return None, None, True

                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    conn.execute(
                        "UPDATE repo_snapshots SET last_accessed_at = ? WHERE snapshot_key = ?;",
                        (time.time(), snapshot_key),
                    )
                    conn.execute("COMMIT;")
                except sqlite3.Error:
                    try:
                        conn.execute("ROLLBACK;")
                    except sqlite3.Error:
                        pass

                return manifest, result, False
        except Exception as exc:
            is_corrupt = self._handle_db_error(exc)
            return None, None, is_corrupt

    def get_latest_repo_snapshot(
        self, repo_identity: str, limits_fp: str
    ) -> tuple[SnapshotManifest | None, AnalysisResult | None, bool]:
        """
        Fetch the most recently accessed valid snapshot for a repository + limits fingerprint.
        Used as the base snapshot for incremental delta analysis.
        """
        if self._disabled:
            return None, None, False

        was_corrupted = False
        try:
            with self._open_coordinated_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT snapshot_key, manifest_compressed, manifest_sha256, result_compressed, result_sha256
                    FROM repo_snapshots
                    WHERE repo_identity = ? AND limits_fp = ?
                    ORDER BY last_accessed_at DESC
                    LIMIT 3;
                    """,
                    (repo_identity, limits_fp),
                ).fetchall()

                for snap_key, m_blob, m_sha, r_blob, r_sha in rows:
                    m_json = _decompress_json(m_blob, m_sha)
                    r_json = _decompress_json(r_blob, r_sha)
                    if m_json is None or r_json is None:
                        self._delete_corrupted_snapshot(conn, snap_key)
                        was_corrupted = True
                        continue
                    try:
                        manifest = SnapshotManifest.model_validate_json(m_json)
                        result = AnalysisResult.model_validate_json(r_json)
                        if manifest.schema_version != CACHE_SCHEMA_VERSION:
                            self._delete_corrupted_snapshot(conn, snap_key)
                            was_corrupted = True
                            continue
                        return manifest, result, was_corrupted
                    except Exception:
                        self._delete_corrupted_snapshot(conn, snap_key)
                        was_corrupted = True
                        continue
        except Exception as exc:
            is_corrupt = self._handle_db_error(exc)
            return None, None, is_corrupt

        return None, None, was_corrupted

    def put_repo_snapshot(
        self,
        snapshot_key: str,
        repo_label: str,
        manifest: SnapshotManifest,
        result: AnalysisResult,
    ) -> bool:
        """Atomically persist a repository snapshot manifest and derived AnalysisResult."""
        if self._disabled:
            return False

        now = time.time()
        m_comp, m_sha = _compress_json(manifest.model_dump_json())
        r_comp, r_sha = _compress_json(result.model_dump_json())
        total_size = len(m_comp) + len(r_comp)

        def _do_put_snap() -> None:
            with self._open_coordinated_connection() as conn:
                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO repo_snapshots (
                            snapshot_key, repo_identity, repo_label, snapshot_identity,
                            limits_fp, resolver_fp,
                            manifest_compressed, manifest_sha256,
                            result_compressed, result_sha256,
                            size_bytes, created_at, last_accessed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            snapshot_key,
                            manifest.repo_identity,
                            repo_label,
                            manifest.snapshot_identity,
                            manifest.limits_fingerprint,
                            manifest.resolver_config_fingerprint,
                            m_comp,
                            m_sha,
                            r_comp,
                            r_sha,
                            total_size,
                            now,
                            now,
                        ),
                    )
                    conn.execute("COMMIT;")
                except Exception:
                    try:
                        conn.execute("ROLLBACK;")
                    except sqlite3.Error:
                        pass
                    raise

        try:
            self._run_with_transient_retry(_do_put_snap)
            self._enforce_quota_if_needed()
            return True
        except Exception as exc:
            self._handle_db_error(exc)
            return False

    def _delete_corrupted_snapshot(self, conn: sqlite3.Connection, snapshot_key: str) -> None:
        self._corrupted_recovered += 1
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute("DELETE FROM repo_snapshots WHERE snapshot_key = ?;", (snapshot_key,))
            conn.execute("COMMIT;")
        except sqlite3.Error:
            try:
                conn.execute("ROLLBACK;")
            except sqlite3.Error:
                pass

    # -------------------------------------------------------------------------
    # Layer 2B: Deep Code Intelligence Quality Reports (v0.10.0)
    # -------------------------------------------------------------------------

    def _ensure_quality_table(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS quality_reports (
                quality_key TEXT PRIMARY KEY,
                repo_identity TEXT NOT NULL,
                snapshot_identity TEXT NOT NULL,
                ruleset_fingerprint TEXT NOT NULL,
                payload_compressed BLOB NOT NULL,
                payload_sha256 TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                last_accessed REAL NOT NULL
            );
            """
        )

    def get_quality_report(self, quality_key: str) -> str | None:
        """Lookup a cached serialized QualityReport JSON with bounded zlib + SHA-256 verification."""
        if self._disabled:
            return None
        try:
            with self._open_coordinated_connection() as conn:
                self._ensure_quality_table(conn)
                row = conn.execute(
                    "SELECT payload_compressed, payload_sha256 FROM quality_reports WHERE quality_key = ?;",
                    (quality_key,),
                ).fetchone()
                if row is None:
                    return None
                blob, expected_sha = row
                decoded = _decompress_json(
                    blob, expected_sha, max_decompressed_bytes=MAX_BRAIN_ARTIFACT_DECOMPRESSED_BYTES
                )
                if decoded is None:
                    conn.execute("BEGIN IMMEDIATE;")
                    conn.execute("DELETE FROM quality_reports WHERE quality_key = ?;", (quality_key,))
                    conn.execute("COMMIT;")
                    self._corrupted_recovered += 1
                    return None
                return decoded
        except Exception as exc:
            self._handle_db_error(exc)
            return None

    def put_quality_report(
        self,
        *,
        quality_key: str,
        repo_identity: str,
        snapshot_identity: str,
        ruleset_fingerprint: str,
        payload_json: str,
    ) -> bool:
        """Persist a compressed QualityReport JSON keyed by snapshot + grammar + ruleset fingerprint."""
        if self._disabled:
            return False
        try:
            compressed, sha256 = _compress_json(payload_json)
            now = time.time()
            with self._open_coordinated_connection() as conn:
                conn.execute("BEGIN IMMEDIATE;")
                self._ensure_quality_table(conn)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO quality_reports (
                        quality_key, repo_identity, snapshot_identity, ruleset_fingerprint,
                        payload_compressed, payload_sha256, size_bytes, last_accessed
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        quality_key,
                        repo_identity,
                        snapshot_identity,
                        ruleset_fingerprint,
                        compressed,
                        sha256,
                        len(compressed),
                        now,
                    ),
                )
                # Keep bounded quality report history (max 64 cached quality reports)
                conn.execute(
                    """
                    DELETE FROM quality_reports
                    WHERE quality_key NOT IN (
                        SELECT quality_key FROM quality_reports
                        ORDER BY last_accessed DESC
                        LIMIT 64
                    );
                    """
                )
                conn.execute("COMMIT;")
            self._enforce_quota_if_needed()
            return True
        except Exception as exc:
            self._handle_db_error(exc)
            return False

    # -------------------------------------------------------------------------
    # Quota, Lifecycle, Stats & Maintenance
    # -------------------------------------------------------------------------

    def _measure_physical_disk_bytes(self) -> tuple[int, int]:
        """Return (total_physical_bytes_across_db_wal_shm, wal_bytes)."""
        total = 0
        wal_bytes = 0
        for suffix in ("", "-wal", "-shm"):
            p = Path(f"{self.db_path}{suffix}")
            try:
                if p.exists():
                    sz = p.stat().st_size
                    total += sz
                    if suffix == "-wal":
                        wal_bytes = sz
            except OSError:
                pass
        return total, wal_bytes

    def _measure_free_pages_bytes(self, conn: sqlite3.Connection) -> int:
        try:
            page_sz = int(conn.execute("PRAGMA page_size;").fetchone()[0])
            free_cnt = int(conn.execute("PRAGMA freelist_count;").fetchone()[0])
            return max(0, page_sz * free_cnt)
        except sqlite3.Error:
            return 0

    def _try_checkpoint_and_reclaim(self, conn: sqlite3.Connection, *, allow_vacuum: bool = False) -> None:
        """
        Safely checkpoint WAL and reclaim freed pages without disrupting concurrent readers.
        Never runs VACUUM unconditionally; only runs bounded VACUUM when explicitly permitted,
        freelist waste is significant, and no lock contention exists.
        """
        try:
            conn.execute("PRAGMA incremental_vacuum;")
        except sqlite3.Error:
            pass
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        except sqlite3.Error:
            pass

        if not allow_vacuum:
            return

        phys_now, _ = self._measure_physical_disk_bytes()
        if phys_now <= self.quota_bytes:
            return

        free_bytes = self._measure_free_pages_bytes(conn)
        min_waste = max(32 * 1024, int(self.quota_bytes * 0.15))
        cooldown_ok = (time.monotonic() - self._last_compaction_at >= 5.0) or (
            self.quota_bytes <= 4 * 1024 * 1024
        )
        if free_bytes >= min_waste and cooldown_ok:
            try:
                conn.execute("VACUUM;")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                self._last_compaction_at = time.monotonic()
            except sqlite3.Error:
                # Concurrent reader/writer active: skip compaction safely without failing!
                pass

    def _enforce_quota_if_needed(self) -> int:
        """
        Enforce cache storage quota against BOTH physical disk usage (DB + WAL + SHM)
        and logical payload bytes. Uses WAL checkpointing, LRU eviction, incremental vacuum,
        and controlled compaction (never VACUUM on every write).
        """
        if self._disabled:
            return 0
        evicted = 0
        try:
            with self._open_coordinated_connection() as conn:
                try:
                    self._ensure_quality_table(conn)
                    sizes = conn.execute(
                        """
                        SELECT
                            COALESCE((SELECT SUM(size_bytes) FROM file_artifacts), 0) +
                            COALESCE((SELECT SUM(size_bytes) FROM repo_snapshots), 0) +
                            COALESCE((SELECT SUM(size_bytes) FROM brain_artifacts), 0) +
                            COALESCE((SELECT SUM(size_bytes) FROM quality_reports), 0);
                        """
                    ).fetchone()
                    logical_bytes = int(sizes[0]) if sizes and sizes[0] else 0
                    physical_bytes, wal_bytes = self._measure_physical_disk_bytes()

                    if logical_bytes <= self.quota_bytes and physical_bytes <= self.quota_bytes:
                        return 0

                    # Step 1: If WAL growth alone caused physical usage to exceed quota, checkpoint first
                    if physical_bytes > self.quota_bytes and wal_bytes > 0:
                        try:
                            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                        except sqlite3.Error:
                            pass
                        physical_bytes, _ = self._measure_physical_disk_bytes()
                        if logical_bytes <= self.quota_bytes and physical_bytes <= self.quota_bytes:
                            return 0

                    # Step 2: Evict LRU rows to bring logical and physical footprint cleanly below target
                    target_logical = int(self.quota_bytes * 0.75)
                    excess_to_free = max(
                        logical_bytes - target_logical,
                        physical_bytes - target_logical,
                        0,
                    )
                    freed_logical = 0

                    if excess_to_free > 0:
                        conn.execute("BEGIN IMMEDIATE;")
                        # 1. Evict oldest snapshots first (largest single blobs)
                        snap_rows = conn.execute(
                            "SELECT snapshot_key, size_bytes FROM repo_snapshots ORDER BY last_accessed_at ASC;"
                        ).fetchall()
                        for idx, (snap_key, sz) in enumerate(snap_rows):
                            if freed_logical >= excess_to_free and logical_bytes <= target_logical:
                                break
                            if idx == len(snap_rows) - 1 and int(sz) <= target_logical and logical_bytes <= target_logical:
                                break
                            conn.execute("DELETE FROM repo_snapshots WHERE snapshot_key = ?;", (snap_key,))
                            logical_bytes = max(0, logical_bytes - int(sz))
                            freed_logical += int(sz)
                            evicted += 1

                        # 2. Evict oldest brain artifacts
                        if freed_logical < excess_to_free or logical_bytes > target_logical:
                            brain_rows = conn.execute(
                                "SELECT brain_key, size_bytes FROM brain_artifacts ORDER BY last_accessed_at ASC;"
                            ).fetchall()
                            for idx, (bkey, sz) in enumerate(brain_rows):
                                if freed_logical >= excess_to_free and logical_bytes <= target_logical:
                                    break
                                if idx == len(brain_rows) - 1 and int(sz) <= target_logical and logical_bytes <= target_logical:
                                    break
                                conn.execute("DELETE FROM brain_artifacts WHERE brain_key = ?;", (bkey,))
                                logical_bytes = max(0, logical_bytes - int(sz))
                                freed_logical += int(sz)
                                evicted += 1

                        # 3. Evict oldest file artifacts (preserving the newest entry if it fits within target)
                        if freed_logical < excess_to_free or logical_bytes > target_logical:
                            file_rows = conn.execute(
                                "SELECT artifact_key, size_bytes FROM file_artifacts ORDER BY last_accessed_at ASC;"
                            ).fetchall()
                            for idx, (akey, sz) in enumerate(file_rows):
                                if freed_logical >= excess_to_free and logical_bytes <= target_logical:
                                    break
                                if idx == len(file_rows) - 1 and int(sz) <= target_logical and logical_bytes <= target_logical:
                                    break
                                conn.execute("DELETE FROM file_artifacts WHERE artifact_key = ?;", (akey,))
                                logical_bytes = max(0, logical_bytes - int(sz))
                                freed_logical += int(sz)
                                evicted += 1

                        # 4. Evict oldest quality reports if still over quota
                        if freed_logical < excess_to_free or logical_bytes > target_logical:
                            q_rows = conn.execute(
                                "SELECT quality_key, size_bytes FROM quality_reports ORDER BY last_accessed ASC;"
                            ).fetchall()
                            for qkey, sz in q_rows:
                                if freed_logical >= excess_to_free and logical_bytes <= target_logical:
                                    break
                                conn.execute("DELETE FROM quality_reports WHERE quality_key = ?;", (qkey,))
                                logical_bytes = max(0, logical_bytes - int(sz))
                                freed_logical += int(sz)
                                evicted += 1

                        conn.execute("COMMIT;")

                    # Step 3: Reclaim freed pages and truncate WAL (controlled compaction only if still over quota)
                    self._try_checkpoint_and_reclaim(conn, allow_vacuum=True)
                except Exception:
                    try:
                        conn.execute("ROLLBACK;")
                    except sqlite3.Error:
                        pass
                    raise
        except Exception as exc:
            self._handle_db_error(exc)
        return evicted

    def get_stats(self) -> CacheStatsReport:
        """Return comprehensive physical disk, logical payload, workspace, and quota telemetry."""
        if self._disabled or not self.db_path.exists():
            return CacheStatsReport(
                cache_dir=str(self.cache_dir),
                db_path=str(self.db_path),
                schema_version=CACHE_SCHEMA_VERSION,
                total_file_artifacts=0,
                total_repo_snapshots=0,
                total_brain_artifacts=0,
                total_workspaces=0,
                total_size_bytes=0,
                physical_disk_bytes=0,
                logical_payload_bytes=0,
                wal_size_bytes=0,
                free_pages_bytes=0,
                quota_bytes=self.quota_bytes,
                usage_pct=0.0,
                corrupted_entries_recovered=self._corrupted_recovered,
                workspaces=[],
            )

        try:
            with self._open_coordinated_connection() as conn:
                fa_count = int(conn.execute("SELECT COUNT(*) FROM file_artifacts;").fetchone()[0])
                rs_count = int(conn.execute("SELECT COUNT(*) FROM repo_snapshots;").fetchone()[0])
                ba_count = int(conn.execute("SELECT COUNT(*) FROM brain_artifacts;").fetchone()[0])
                self._ensure_quality_table(conn)
                logical_row = conn.execute(
                    """
                    SELECT
                        COALESCE((SELECT SUM(size_bytes) FROM file_artifacts), 0) +
                        COALESCE((SELECT SUM(size_bytes) FROM repo_snapshots), 0) +
                        COALESCE((SELECT SUM(size_bytes) FROM brain_artifacts), 0) +
                        COALESCE((SELECT SUM(size_bytes) FROM quality_reports), 0);
                    """
                ).fetchone()
                logical_bytes = int(logical_row[0]) if logical_row and logical_row[0] else 0
                free_pages_bytes = self._measure_free_pages_bytes(conn)
                ws_rows = conn.execute(
                    """
                    SELECT repo_identity, MAX(repo_label), COUNT(*), SUM(size_bytes), MAX(last_accessed_at)
                    FROM repo_snapshots
                    GROUP BY repo_identity
                    ORDER BY MAX(last_accessed_at) DESC;
                    """
                ).fetchall()

            disk_bytes, wal_bytes = self._measure_physical_disk_bytes()

            workspaces = [
                WorkspaceCacheSummary(
                    repo_identity=str(r[0]),
                    repo_label=str(r[1]),
                    snapshot_count=int(r[2]),
                    total_size_bytes=int(r[3] or 0),
                    last_accessed_at=float(r[4] or 0.0),
                )
                for r in ws_rows
            ]

            usage_pct = round((disk_bytes / self.quota_bytes) * 100.0, 2) if self.quota_bytes > 0 else 0.0
            return CacheStatsReport(
                cache_dir=str(self.cache_dir),
                db_path=str(self.db_path),
                schema_version=CACHE_SCHEMA_VERSION,
                total_file_artifacts=fa_count,
                total_repo_snapshots=rs_count,
                total_brain_artifacts=ba_count,
                total_workspaces=len(workspaces),
                total_size_bytes=disk_bytes,
                physical_disk_bytes=disk_bytes,
                logical_payload_bytes=logical_bytes,
                wal_size_bytes=wal_bytes,
                free_pages_bytes=free_pages_bytes,
                quota_bytes=self.quota_bytes,
                usage_pct=min(100.0, usage_pct),
                corrupted_entries_recovered=self._corrupted_recovered,
                workspaces=workspaces,
            )
        except Exception as exc:
            self._handle_db_error(exc)
            return CacheStatsReport(
                cache_dir=str(self.cache_dir),
                db_path=str(self.db_path),
                schema_version=CACHE_SCHEMA_VERSION,
                total_file_artifacts=0,
                total_repo_snapshots=0,
                total_brain_artifacts=0,
                total_workspaces=0,
                total_size_bytes=0,
                physical_disk_bytes=0,
                logical_payload_bytes=0,
                wal_size_bytes=0,
                free_pages_bytes=0,
                quota_bytes=self.quota_bytes,
                usage_pct=0.0,
                corrupted_entries_recovered=self._corrupted_recovered,
                workspaces=[],
            )

    def clear(self, repo_identity: str | None = None) -> dict[str, Any]:
        """
        Safely clear cache entries.
        - If `repo_identity` is provided: deletes only snapshots belonging to that workspace.
        - Otherwise: purges all file_artifacts, brain_artifacts, and repo_snapshots and checkpoints WAL.
        Never touches user source files.
        """
        if self._disabled or not self.db_path.exists():
            return {"cleared": True, "scope": repo_identity or "all", "deleted_entries": 0}

        deleted = 0
        try:
            with self._open_coordinated_connection() as conn:
                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    self._ensure_quality_table(conn)
                    if repo_identity:
                        cur = conn.execute(
                            "DELETE FROM repo_snapshots WHERE repo_identity = ?;",
                            (repo_identity,),
                        )
                        deleted += max(0, cur.rowcount)
                        cur_q = conn.execute(
                            "DELETE FROM quality_reports WHERE repo_identity = ?;",
                            (repo_identity,),
                        )
                        deleted += max(0, cur_q.rowcount)
                    else:
                        for tbl in ("repo_snapshots", "file_artifacts", "brain_artifacts", "quality_reports"):
                            cur = conn.execute(f"DELETE FROM {tbl};")
                            deleted += max(0, cur.rowcount)
                    conn.execute("COMMIT;")
                    if not repo_identity:
                        try:
                            conn.execute("VACUUM;")
                            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                        except sqlite3.Error:
                            pass
                except Exception:
                    try:
                        conn.execute("ROLLBACK;")
                    except sqlite3.Error:
                        pass
                    raise
        except Exception as exc:
            self._handle_db_error(exc)
            return {"cleared": False, "scope": repo_identity or "all", "deleted_entries": deleted, "error": str(exc)}

        return {"cleared": True, "scope": repo_identity or "all", "deleted_entries": deleted}


_DEFAULT_CACHE_LOCK = threading.Lock()
_DEFAULT_CACHE_INSTANCE: PersistentPerformanceCache | None = None
_DEFAULT_CACHE_DIR_SNAPSHOT: Path | None = None


def get_performance_cache(cache_dir: Path | str | None = None) -> PersistentPerformanceCache:
    """Return a shared PersistentPerformanceCache instance (respecting REPODNA_CACHE_DIR changes)."""
    global _DEFAULT_CACHE_INSTANCE, _DEFAULT_CACHE_DIR_SNAPSHOT
    if cache_dir is not None:
        return PersistentPerformanceCache(cache_dir=cache_dir)

    target_dir = get_default_cache_dir()
    with _DEFAULT_CACHE_LOCK:
        if _DEFAULT_CACHE_INSTANCE is None or _DEFAULT_CACHE_DIR_SNAPSHOT != target_dir:
            _DEFAULT_CACHE_INSTANCE = PersistentPerformanceCache(cache_dir=target_dir)
            _DEFAULT_CACHE_DIR_SNAPSHOT = target_dir
        return _DEFAULT_CACHE_INSTANCE
