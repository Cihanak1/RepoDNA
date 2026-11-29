"""Multiprocessing, SQLite lock contention, error classification, physical quota & bounded decompression tests."""

from __future__ import annotations

import multiprocessing
import os
import sqlite3
import time
from pathlib import Path

import pytest

from repodna.performance.cache import (
    PersistentPerformanceCache,
    _cross_process_recovery_lock,
    classify_sqlite_error,
)
from repodna.performance.identity import CACHE_SCHEMA_VERSION
from repodna.performance.models import CachedFileArtifact
from repodna.schemas.models import LanguageSupportLevel


def _make_artifact(seed: str, payload_pad: int = 0) -> CachedFileArtifact:
    warnings = [f"pad_{seed}_{i}" * 4 for i in range(payload_pad)]
    return CachedFileArtifact(
        schema_version=CACHE_SCHEMA_VERSION,
        content_sha256=f"sha_{seed}".ljust(64, "0")[:64],
        language="Python",
        support_level=LanguageSupportLevel.FULL_AST,
        lines_total=10,
        lines_code=8,
        lines_comment=1,
        lines_blank=1,
        raw_imports=[],
        symbols=[],
        parser_used="tree-sitter",
        secret_warnings=warnings,
    )


def _hold_exclusive_lock_worker(
    db_path_str: str,
    ready_evt: multiprocessing.synchronize.Event,
    release_evt: multiprocessing.synchronize.Event,
) -> None:
    """Child process that holds a real SQLite EXCLUSIVE lock until signaled."""
    conn = sqlite3.connect(db_path_str, timeout=5.0, isolation_level=None)
    try:
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("BEGIN EXCLUSIVE;")
        ready_evt.set()
        release_evt.wait(timeout=15.0)
        conn.execute("ROLLBACK;")
    finally:
        conn.close()


def _hold_recovery_lock_worker(
    lock_path_str: str,
    ready_evt: multiprocessing.synchronize.Event,
    release_evt: multiprocessing.synchronize.Event,
) -> None:
    """Child process holding the cross-process recovery advisory lock."""
    with _cross_process_recovery_lock(Path(lock_path_str)) as acquired:
        assert acquired is True
        ready_evt.set()
        release_evt.wait(timeout=15.0)


def _concurrent_rw_worker(cache_dir_str: str, worker_id: int, count: int) -> tuple[int, int]:
    """Child process performing concurrent writes and reads against shared SQLite WAL cache."""
    cache = PersistentPerformanceCache(cache_dir=cache_dir_str, busy_timeout_ms=3000)
    written = 0
    read_hits = 0
    for i in range(count):
        key = f"mp_w{worker_id}_k{i}"
        art = _make_artifact(f"w{worker_id}_{i}")
        if cache.put_file_artifacts_many({key: art}):
            written += 1
        found, corrupted = cache.get_file_artifacts_many([key])
        assert corrupted == 0
        if key in found:
            read_hits += 1
    return written, read_hits


def _make_sqlite_exc(errorcode: int, message: str = "sqlite error") -> sqlite3.OperationalError:
    exc = sqlite3.OperationalError(message)
    exc.sqlite_errorcode = errorcode  # type: ignore[attr-defined]
    return exc


def test_sqlite_error_classification_distinguishes_corrupt_transient_and_operational() -> None:
    # Verified corruption (primary + extended codes)
    assert classify_sqlite_error(_make_sqlite_exc(11, "malformed")) == "corrupt"  # SQLITE_CORRUPT
    assert classify_sqlite_error(_make_sqlite_exc(11 | (1 << 8), "corrupt vtab")) == "corrupt"  # SQLITE_CORRUPT_VTAB
    assert classify_sqlite_error(_make_sqlite_exc(26, "not a db")) == "corrupt"  # SQLITE_NOTADB

    # Transient lock contention (primary + extended codes) — MUST NEVER trigger unlink!
    assert classify_sqlite_error(_make_sqlite_exc(5, "database is locked")) == "transient"  # SQLITE_BUSY
    assert classify_sqlite_error(_make_sqlite_exc(5 | (2 << 8), "busy snapshot")) == "transient"  # SQLITE_BUSY_SNAPSHOT
    assert classify_sqlite_error(_make_sqlite_exc(6, "table locked")) == "transient"  # SQLITE_LOCKED
    assert classify_sqlite_error(_make_sqlite_exc(15, "protocol")) == "transient"  # SQLITE_PROTOCOL

    # Operational non-corruption errors — MUST NEVER trigger unlink!
    assert classify_sqlite_error(_make_sqlite_exc(8, "readonly")) == "operational"  # SQLITE_READONLY
    assert classify_sqlite_error(_make_sqlite_exc(13, "disk full")) == "operational"  # SQLITE_FULL
    assert classify_sqlite_error(_make_sqlite_exc(10, "ioerr")) == "operational"  # SQLITE_IOERR
    assert classify_sqlite_error(_make_sqlite_exc(10 | (2 << 8), "ioerr short read")) == "operational"
    assert classify_sqlite_error(_make_sqlite_exc(14, "cantopen")) == "operational"  # SQLITE_CANTOPEN


def test_non_corruption_operational_errors_never_delete_healthy_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)
    art = _make_artifact("healthy_keep")
    assert cache.put_file_artifacts_many({"keep_key": art}) is True

    # Simulate SQLITE_BUSY, SQLITE_FULL, SQLITE_READONLY, SQLITE_IOERR, SQLITE_CANTOPEN
    for code, label in [
        (5, "SQLITE_BUSY"),
        (6, "SQLITE_LOCKED"),
        (8, "SQLITE_READONLY"),
        (10, "SQLITE_IOERR"),
        (13, "SQLITE_FULL"),
        (14, "SQLITE_CANTOPEN"),
    ]:
        is_corrupt = cache._handle_db_error(_make_sqlite_exc(code, label))
        assert is_corrupt is False, f"{label} must never be classified as corruption"

    assert cache.corrupted_entries_recovered == 0
    assert cache.db_path.exists()
    found, corrupted = cache.get_file_artifacts_many(["keep_key"])
    assert corrupted == 0
    assert "keep_key" in found
    assert found["keep_key"].content_sha256 == art.content_sha256


def test_real_multiprocessing_exclusive_lock_contention_preserves_healthy_cache(tmp_path: Path) -> None:
    cache_dir = tmp_path / "mp_lock_cache"
    cache = PersistentPerformanceCache(cache_dir=cache_dir, busy_timeout_ms=500)
    art = _make_artifact("before_lock")
    assert cache.put_file_artifacts_many({"stable_key": art}) is True
    inode_before = cache.db_path.stat().st_ino

    ctx = multiprocessing.get_context("spawn")
    ready_evt = ctx.Event()
    release_evt = ctx.Event()
    proc = ctx.Process(
        target=_hold_exclusive_lock_worker,
        args=(str(cache.db_path), ready_evt, release_evt),
    )
    proc.start()
    try:
        assert ready_evt.wait(timeout=10.0), "Child worker failed to acquire SQLite EXCLUSIVE lock"

        # Another cache handle with tight busy timeout experiences real SQLITE_BUSY contention
        contended = PersistentPerformanceCache(cache_dir=cache_dir, busy_timeout_ms=60)
        ok_write = contended.put_file_artifacts_many({"blocked_key": _make_artifact("blocked")})
        assert ok_write is False
        assert contended.corrupted_entries_recovered == 0
        assert contended.transient_degradations > 0
        assert cache.db_path.exists()
        # Even direct recovery attempt MUST abort while another process holds an active SQLite lock!
        with contended._lock:
            assert contended._recover_corrupted_database_locked() is False
        assert cache.db_path.exists()
    finally:
        release_evt.set()
        proc.join(timeout=10.0)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=5.0)

    # After lock release, the healthy DB file must be completely intact (same file, zero data loss!)
    assert cache.db_path.exists()
    if os.name != "nt":
        assert cache.db_path.stat().st_ino == inode_before
    found, corrupted = cache.get_file_artifacts_many(["stable_key"])
    assert corrupted == 0
    assert "stable_key" in found
    assert found["stable_key"].content_sha256 == art.content_sha256


def test_cross_process_recovery_lock_prevents_concurrent_unlink(tmp_path: Path) -> None:
    cache_dir = tmp_path / "mp_rec_lock"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)
    # Corrupt the DB header
    cache.db_path.write_bytes(b"NOT_A_SQLITE_DB" * 32)

    ctx = multiprocessing.get_context("spawn")
    ready_evt = ctx.Event()
    release_evt = ctx.Event()
    proc = ctx.Process(
        target=_hold_recovery_lock_worker,
        args=(str(cache.recovery_lock_path), ready_evt, release_evt),
    )
    proc.start()
    try:
        assert ready_evt.wait(timeout=10.0), "Child failed to acquire cross-process recovery lock"
        # Parent MUST skip unlink while child holds the recovery lock
        with cache._lock:
            rebuilt = cache._recover_corrupted_database_locked()
        assert rebuilt is False
        assert cache.db_path.exists()
    finally:
        release_evt.set()
        proc.join(timeout=10.0)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=5.0)

    # Once recovery lock is released, recovery succeeds cleanly
    with cache._lock:
        rebuilt_after = cache._recover_corrupted_database_locked()
    assert rebuilt_after is True
    assert cache.corrupted_entries_recovered == 1
    assert cache.put_file_artifacts_many({"post_rec": _make_artifact("post_rec")}) is True


def test_real_multiprocessing_concurrent_readers_and_writers_integrity(tmp_path: Path) -> None:
    cache_dir = tmp_path / "mp_stress"
    # Pre-initialize schema once
    PersistentPerformanceCache(cache_dir=cache_dir)

    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(processes=3) as pool:
        results = pool.starmap(
            _concurrent_rw_worker,
            [(str(cache_dir), wid, 10) for wid in range(3)],
        )

    for written, read_hits in results:
        assert written == 10
        assert read_hits == 10

    final_cache = PersistentPerformanceCache(cache_dir=cache_dir)
    assert final_cache.corrupted_entries_recovered == 0
    stats = final_cache.get_stats()
    assert stats.total_file_artifacts == 30
    time.sleep(0.01)
