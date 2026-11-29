"""Multiprocessing, SQLite lock contention, error classification, physical quota & bounded decompression tests."""

from __future__ import annotations

import hashlib
import multiprocessing
import os
import sqlite3
import time
import zlib
from pathlib import Path

import pytest

from repodna.performance.cache import (
    PersistentPerformanceCache,
    _compress_json,
    _cross_process_recovery_lock,
    _decompress_json,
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


def _hold_wal_read_transaction_worker(
    db_path_str: str,
    ready_evt: multiprocessing.synchronize.Event,
    release_evt: multiprocessing.synchronize.Event,
) -> None:
    """
    Child process holding an ACTIVE UNCOORDINATED SQLite WAL read transaction
    (does NOT acquire RepoDNA's RW lockfile). In WAL mode, BEGIN EXCLUSIVE on another
    connection still succeeds while this reader holds its WAL read mark, so only
    `PRAGMA wal_checkpoint(TRUNCATE)` busy detection catches this active WAL reader!
    """
    conn = sqlite3.connect(db_path_str, timeout=5.0, isolation_level=None)
    try:
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("BEGIN DEFERRED;")
        conn.execute("SELECT COUNT(*) FROM file_artifacts;").fetchone()
        ready_evt.set()
        release_evt.wait(timeout=15.0)
        conn.execute("ROLLBACK;")
    finally:
        conn.close()


def _hold_coordinated_shared_conn_worker(
    cache_dir_str: str,
    ready_evt: multiprocessing.synchronize.Event,
    release_evt: multiprocessing.synchronize.Event,
) -> None:
    """Child process holding a normal RepoDNA coordinated shared connection (`LOCK_SH`)."""
    cache = PersistentPerformanceCache(cache_dir=cache_dir_str, busy_timeout_ms=2000)
    with cache._open_coordinated_connection() as conn:
        conn.execute("SELECT COUNT(*) FROM file_artifacts;").fetchone()
        ready_evt.set()
        release_evt.wait(timeout=15.0)


def _attempt_normal_open_during_exclusive_recovery_worker(cache_dir_str: str) -> tuple[bool, int]:
    """Child process attempting normal cache operations while parent holds exclusive recovery lock."""
    cache = PersistentPerformanceCache(cache_dir=cache_dir_str, busy_timeout_ms=80)
    ok = cache.put_file_artifacts_many({"toctou_key": _make_artifact("toctou")})
    return ok, cache.transient_degradations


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


def test_bounded_decompression_rejects_oversized_truncated_malformed_and_checksum_mismatch(
    tmp_path: Path,
) -> None:
    # 1. Valid payload within bound succeeds
    valid_json = '{"ok": true, "items": [' + ",".join(str(i) for i in range(2000)) + "]}"
    comp, sha = _compress_json(valid_json)
    assert _decompress_json(comp, sha, max_decompressed_bytes=len(valid_json.encode()) + 64) == valid_json

    # 2. Oversized zip-bomb payload (12 MB of zeros compresses to ~12 KB) MUST be rejected under 64 KB cap!
    bomb_raw = b"0" * (12 * 1024 * 1024)
    bomb_comp = zlib.compress(bomb_raw, level=9)
    bomb_sha = hashlib.sha256(bomb_raw).hexdigest()
    assert len(bomb_comp) < 64 * 1024  # Highly compressible bomb
    assert _decompress_json(bomb_comp, bomb_sha, max_decompressed_bytes=64 * 1024) is None

    # 3. Truncated zlib stream MUST be rejected (eof=False)
    truncated = comp[:-6]
    assert _decompress_json(truncated, sha, max_decompressed_bytes=1024 * 1024) is None

    # 4. Malformed zlib bytes MUST be rejected
    assert _decompress_json(b"\x78\x9cINVALID_ZLIB_BYTES", sha, max_decompressed_bytes=1024 * 1024) is None

    # 5. Checksum mismatch MUST be rejected
    assert _decompress_json(comp, "0" * 64, max_decompressed_bytes=1024 * 1024) is None

    # 6. End-to-end: oversized blob injected into SQLite file_artifacts is rejected and purged cleanly
    cache_dir = tmp_path / "bomb_cache"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)
    assert cache.put_file_artifacts_many({"normal_k": _make_artifact("normal")}) is True
    # Craft an artifact payload > 16 MB compressed to ~20 KB and inject into SQLite
    huge_raw = b'{"x":"' + (b"a" * (17 * 1024 * 1024)) + b'"}'
    huge_comp = zlib.compress(huge_raw, level=9)
    huge_sha = hashlib.sha256(huge_raw).hexdigest()
    conn = sqlite3.connect(str(cache.db_path))
    conn.execute(
        "UPDATE file_artifacts SET payload_compressed = ?, payload_sha256 = ? WHERE artifact_key = 'normal_k';",
        (huge_comp, huge_sha),
    )
    conn.commit()
    conn.close()

    found, corrupted = cache.get_file_artifacts_many(["normal_k"])
    assert found == {}
    assert corrupted == 1
    assert cache.get_stats().total_file_artifacts == 0


def test_physical_disk_quota_enforces_physical_bounds_and_reports_logical_vs_physical(
    tmp_path: Path,
) -> None:
    cache_dir = tmp_path / "quota_small"
    # Small 128 KB physical quota for deterministic eviction + checkpoint + compaction test
    quota = 128 * 1024
    cache = PersistentPerformanceCache(cache_dir=cache_dir, quota_bytes=quota)

    # Write multiple distinct incompressible-ish artifacts so physical DB + WAL grows past 128 KB
    for batch_idx in range(16):
        # Create unique pseudo-random warning text per batch so zlib compression stays ~8-12 KB per item
        rand_text = os.urandom(9000).hex()
        art = CachedFileArtifact(
            schema_version=CACHE_SCHEMA_VERSION,
            content_sha256=f"{batch_idx:064x}",
            language="Python",
            support_level=LanguageSupportLevel.FULL_AST,
            lines_total=50,
            lines_code=40,
            lines_comment=5,
            lines_blank=5,
            raw_imports=[],
            symbols=[],
            parser_used="tree-sitter",
            secret_warnings=[rand_text],
        )
        assert cache.put_file_artifacts_many({f"quota_k_{batch_idx}": art}) is True

    stats = cache.get_stats()
    # Both physical_disk_bytes and logical_payload_bytes are honestly populated
    assert stats.physical_disk_bytes == stats.total_size_bytes
    assert stats.physical_disk_bytes > 0
    assert stats.logical_payload_bytes > 0
    assert stats.logical_payload_bytes <= quota
    # Physical disk footprint (DB + WAL + SHM) was actively bounded by eviction + checkpoint/compaction
    assert stats.total_file_artifacts < 16
    assert stats.physical_disk_bytes <= quota * 1.5  # Allows fixed SQLite header/index/SHM page overhead


def test_active_uncoordinated_wal_reader_prevents_destructive_recovery(tmp_path: Path) -> None:
    """
    In SQLite WAL mode, BEGIN EXCLUSIVE alone does NOT detect active WAL readers.
    Verify that `PRAGMA wal_checkpoint(TRUNCATE)` busy detection catches an active external
    uncoordinated WAL read transaction and aborts destructive unlink cleanly.
    """
    cache_dir = tmp_path / "wal_reader_cache"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)
    art = _make_artifact("wal_reader_safe")
    assert cache.put_file_artifacts_many({"wal_key": art}) is True

    # Force a fresh WAL frame without checkpointing so the reader holds a real WAL read mark
    conn = sqlite3.connect(str(cache.db_path), isolation_level=None)
    try:
        conn.execute("PRAGMA wal_autocheckpoint = 0;")
        conn.execute("BEGIN IMMEDIATE;")
        conn.execute("UPDATE file_artifacts SET last_accessed_at = last_accessed_at + 1.0;")
        conn.execute("COMMIT;")
    finally:
        conn.close()

    ctx = multiprocessing.get_context("spawn")
    ready_evt = ctx.Event()
    release_evt = ctx.Event()
    proc = ctx.Process(
        target=_hold_wal_read_transaction_worker,
        args=(str(cache.db_path), ready_evt, release_evt),
    )
    proc.start()
    try:
        assert ready_evt.wait(timeout=10.0), "Child failed to start active WAL read transaction"
        with cache._lock:
            verdict = cache._verify_corruption_and_no_active_users_locked()
            assert verdict == "busy_or_operational", (
                f"Active WAL reader MUST block destructive recovery (got {verdict!r})"
            )
            rebuilt = cache._recover_corrupted_database_locked()
            assert rebuilt is False
        assert cache.corrupted_entries_recovered == 0
        assert cache.db_path.exists()
    finally:
        release_evt.set()
        proc.join(timeout=10.0)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=5.0)

    # Cached data remains 100% intact after WAL reader closes
    found, corrupted = cache.get_file_artifacts_many(["wal_key"])
    assert corrupted == 0
    assert "wal_key" in found


def test_coordinated_shared_connection_allows_parallel_reads_and_blocks_recovery(tmp_path: Path) -> None:
    """
    Verify normal coordinated connections hold `LOCK_SH`:
    1. Multiple normal readers run in parallel with zero blocking.
    2. Exclusive recovery (`LOCK_EX | LOCK_NB`) immediately aborts while ANY normal connection is open.
    """
    cache_dir = tmp_path / "rw_lock_shared"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)
    art = _make_artifact("shared_rw")
    assert cache.put_file_artifacts_many({"shared_key": art}) is True

    ctx = multiprocessing.get_context("spawn")
    ready_evt = ctx.Event()
    release_evt = ctx.Event()
    proc = ctx.Process(
        target=_hold_coordinated_shared_conn_worker,
        args=(str(cache_dir), ready_evt, release_evt),
    )
    proc.start()
    try:
        assert ready_evt.wait(timeout=10.0), "Child failed to hold coordinated shared connection"

        # 1. Another normal coordinated reader succeeds concurrently under LOCK_SH!
        found, corrupted = cache.get_file_artifacts_many(["shared_key"])
        assert corrupted == 0
        assert "shared_key" in found

        # 2. Exclusive recovery MUST immediately abort because child holds LOCK_SH!
        with cache._lock:
            rebuilt = cache._recover_corrupted_database_locked()
        assert rebuilt is False
        assert cache.corrupted_entries_recovered == 0
        assert cache.db_path.exists()
    finally:
        release_evt.set()
        proc.join(timeout=10.0)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=5.0)


def test_concurrent_connection_opening_during_recovery_degrades_without_toctou_race(tmp_path: Path) -> None:
    """
    While recovery holds exclusive LOCK_EX across probe -> unlink -> rebuild, concurrent normal
    RepoDNA processes attempting to open connections wait/degrade non-destructively (SQLITE_BUSY)
    instead of racing into unlinked or half-rebuilt files.
    """
    cache_dir = tmp_path / "toctou_cache"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)
    cache.db_path.write_bytes(b"CORRUPTED_MID_RECOVERY" * 16)

    ctx = multiprocessing.get_context("spawn")
    with _cross_process_recovery_lock(cache.recovery_lock_path) as acquired:
        assert acquired is True
        with ctx.Pool(processes=1) as pool:
            ok, transient_cnt = pool.apply(_attempt_normal_open_during_exclusive_recovery_worker, (str(cache_dir),))
        assert ok is False
        assert transient_cnt > 0

    # Once exclusive recovery completes cleanly, subsequent normal operations succeed 100%
    with cache._lock:
        assert cache._recover_corrupted_database_locked() is True
    assert cache.put_file_artifacts_many({"after_rebuild": _make_artifact("after_rebuild")}) is True
    found, corrupted = cache.get_file_artifacts_many(["after_rebuild"])
    assert corrupted == 0
    assert "after_rebuild" in found

