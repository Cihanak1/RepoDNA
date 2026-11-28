"""Persistent SQLite WAL Content-Addressable Cache for RepoDNA Performance Engine.

Guarantees:
- Pure JSON + zlib serialization with SHA-256 payload checksums (zero pickle / zero eval).
- SQLite WAL mode + BEGIN IMMEDIATE + busy_timeout for safe concurrent readers/writers.
- Atomic commits with strict schema versioning and automatic corruption self-healing.
- Configurable disk quota with LRU eviction across Layer-1 file/brain artifacts and Layer-2 snapshots.
- Stored outside analyzed repositories in user-owned application cache directory.
"""

from __future__ import annotations

import gc
import hashlib
import logging
import os
import sqlite3
import sys
import threading
import time
import zlib
from collections.abc import Iterable
from pathlib import Path
from typing import Any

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
_BUSY_TIMEOUT_MS = 5000
_SQLITE_CHUNK = 400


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


def _decompress_json(compressed: bytes, expected_sha256: str) -> str | None:
    try:
        raw_bytes = zlib.decompress(compressed)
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
    ) -> None:
        self.cache_dir = Path(cache_dir).resolve() if cache_dir is not None else get_default_cache_dir()
        self.db_path = self.cache_dir / "repodna_perf_cache.sqlite3"
        self.quota_bytes = max(1024 * 1024, int(quota_bytes))
        self._lock = threading.Lock()
        self._corrupted_recovered = 0
        self._disabled = False
        self._ensure_initialized()

    @property
    def corrupted_entries_recovered(self) -> int:
        return self._corrupted_recovered

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=_BUSY_TIMEOUT_MS / 1000.0,
            isolation_level=None,  # Explicit transaction control (BEGIN IMMEDIATE)
        )
        try:
            conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS};")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA temp_store = MEMORY;")
        except Exception:
            conn.close()
            raise
        return conn

    def _ensure_initialized(self) -> None:
        with self._lock:
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                _restrict_permissions(self.cache_dir, is_dir=True)
                self._init_schema_locked()
            except sqlite3.DatabaseError:
                self._recover_corrupted_database_locked()
            except OSError as exc:
                logger.warning("Persistent cache disabled due to filesystem error: %s", exc)
                self._disabled = True

    def _init_schema_locked(self) -> None:
        conn = self._connect()
        try:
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
        finally:
            conn.close()

    def _recover_corrupted_database_locked(self) -> None:
        """Safely rebuild a corrupted SQLite database without affecting user source files."""
        self._corrupted_recovered += 1
        logger.warning("Corrupted RepoDNA cache database detected at %s; rebuilding cleanly.", self.db_path)
        gc.collect()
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
        try:
            self._init_schema_locked()
            self._disabled = False
        except Exception as exc:
            logger.warning("Failed to rebuild cache database; disabling cache for session: %s", exc)
            self._disabled = True

    def _handle_db_error(self, exc: Exception) -> None:
        if isinstance(exc, sqlite3.DatabaseError):
            with self._lock:
                self._recover_corrupted_database_locked()
        else:
            logger.warning("Cache operation degraded gracefully: %s", exc)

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
            conn = self._connect()
            try:
                for start in range(0, len(keys), _SQLITE_CHUNK):
                    chunk = keys[start : start + _SQLITE_CHUNK]
                    placeholders = ",".join("?" for _ in chunk)
                    rows = conn.execute(
                        f"SELECT artifact_key, payload_compressed, payload_sha256 "
                        f"FROM file_artifacts WHERE artifact_key IN ({placeholders});",
                        chunk,
                    ).fetchall()
                    for akey, blob, sha in rows:
                        raw_json = _decompress_json(blob, sha)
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
            finally:
                conn.close()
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

        try:
            conn = self._connect()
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
            finally:
                conn.close()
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
            conn = self._connect()
            try:
                for start in range(0, len(keys), _SQLITE_CHUNK):
                    chunk = keys[start : start + _SQLITE_CHUNK]
                    ph = ",".join("?" for _ in chunk)
                    rows = conn.execute(
                        f"SELECT brain_key, payload_compressed, payload_sha256 "
                        f"FROM brain_artifacts WHERE brain_key IN ({ph});",
                        chunk,
                    ).fetchall()
                    for bkey, blob, sha in rows:
                        raw_json = _decompress_json(blob, sha)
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
            finally:
                conn.close()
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

        try:
            conn = self._connect()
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
            finally:
                conn.close()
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
            conn = self._connect()
            try:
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
            finally:
                conn.close()
        except Exception as exc:
            self._handle_db_error(exc)
            return None, None, True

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
            conn = self._connect()
            try:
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
            finally:
                conn.close()
        except Exception as exc:
            self._handle_db_error(exc)
            return None, None, True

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

        try:
            conn = self._connect()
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
            finally:
                conn.close()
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
    # Quota, Lifecycle, Stats & Maintenance
    # -------------------------------------------------------------------------

    def _enforce_quota_if_needed(self) -> int:
        """Evict least-recently-used entries across cache tables when total payload bytes exceed quota."""
        if self._disabled:
            return 0
        evicted = 0
        try:
            conn = self._connect()
            try:
                sizes = conn.execute(
                    """
                    SELECT
                        COALESCE((SELECT SUM(size_bytes) FROM file_artifacts), 0) +
                        COALESCE((SELECT SUM(size_bytes) FROM repo_snapshots), 0) +
                        COALESCE((SELECT SUM(size_bytes) FROM brain_artifacts), 0);
                    """
                ).fetchone()
                total_bytes = int(sizes[0]) if sizes and sizes[0] else 0
                if total_bytes <= self.quota_bytes:
                    return 0

                target_bytes = int(self.quota_bytes * 0.85)
                conn.execute("BEGIN IMMEDIATE;")
                # 1. Evict oldest snapshots first (largest single blobs)
                for snap_key, sz in conn.execute(
                    "SELECT snapshot_key, size_bytes FROM repo_snapshots ORDER BY last_accessed_at ASC;"
                ).fetchall():
                    if total_bytes <= target_bytes:
                        break
                    conn.execute("DELETE FROM repo_snapshots WHERE snapshot_key = ?;", (snap_key,))
                    total_bytes -= int(sz)
                    evicted += 1

                # 2. Evict oldest brain artifacts
                if total_bytes > target_bytes:
                    for bkey, sz in conn.execute(
                        "SELECT brain_key, size_bytes FROM brain_artifacts ORDER BY last_accessed_at ASC;"
                    ).fetchall():
                        if total_bytes <= target_bytes:
                            break
                        conn.execute("DELETE FROM brain_artifacts WHERE brain_key = ?;", (bkey,))
                        total_bytes -= int(sz)
                        evicted += 1

                # 3. Evict oldest file artifacts
                if total_bytes > target_bytes:
                    for akey, sz in conn.execute(
                        "SELECT artifact_key, size_bytes FROM file_artifacts ORDER BY last_accessed_at ASC;"
                    ).fetchall():
                        if total_bytes <= target_bytes:
                            break
                        conn.execute("DELETE FROM file_artifacts WHERE artifact_key = ?;", (akey,))
                        total_bytes -= int(sz)
                        evicted += 1

                conn.execute("COMMIT;")
            except Exception:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()
        except Exception as exc:
            self._handle_db_error(exc)
        return evicted

    def get_stats(self) -> CacheStatsReport:
        """Return comprehensive storage, workspace, and quota telemetry."""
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
                quota_bytes=self.quota_bytes,
                usage_pct=0.0,
                corrupted_entries_recovered=self._corrupted_recovered,
                workspaces=[],
            )

        try:
            conn = self._connect()
            try:
                fa_count = int(conn.execute("SELECT COUNT(*) FROM file_artifacts;").fetchone()[0])
                rs_count = int(conn.execute("SELECT COUNT(*) FROM repo_snapshots;").fetchone()[0])
                ba_count = int(conn.execute("SELECT COUNT(*) FROM brain_artifacts;").fetchone()[0])
                ws_rows = conn.execute(
                    """
                    SELECT repo_identity, MAX(repo_label), COUNT(*), SUM(size_bytes), MAX(last_accessed_at)
                    FROM repo_snapshots
                    GROUP BY repo_identity
                    ORDER BY MAX(last_accessed_at) DESC;
                    """
                ).fetchall()
            finally:
                conn.close()

            disk_bytes = 0
            for suffix in ("", "-wal", "-shm"):
                p = Path(f"{self.db_path}{suffix}")
                try:
                    if p.exists():
                        disk_bytes += p.stat().st_size
                except OSError:
                    pass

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
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                if repo_identity:
                    cur = conn.execute(
                        "DELETE FROM repo_snapshots WHERE repo_identity = ?;",
                        (repo_identity,),
                    )
                    deleted += max(0, cur.rowcount)
                else:
                    for tbl in ("repo_snapshots", "file_artifacts", "brain_artifacts"):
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
            finally:
                conn.close()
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
