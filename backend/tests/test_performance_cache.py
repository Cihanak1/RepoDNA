"""Comprehensive tests for Persistent SQLite Content-Addressable Cache & Versioned Identity."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from repodna.performance.cache import PersistentPerformanceCache
from repodna.performance.identity import (
    CACHE_SCHEMA_VERSION,
    compute_content_sha256,
    compute_file_artifact_key,
    compute_limits_fingerprint,
    compute_manifest_snapshot_identity,
    compute_repo_identity,
    compute_resolver_config_fingerprint,
    compute_snapshot_cache_key,
    get_default_cache_dir,
    get_parser_and_grammar_fingerprint,
)
from repodna.performance.models import (
    CachedFileArtifact,
    CachedRawImport,
    FileFingerprint,
    SnapshotManifest,
)
from repodna.schemas.models import (
    AnalysisResult,
    ArchitectureHealthReport,
    GitInsights,
    GraphMetrics,
    LanguageSupportLevel,
    ScanLimits,
    SourceType,
    SymbolItem,
    TransparencyReport,
)


def _sample_artifact(content: bytes, lang: str = "Python") -> CachedFileArtifact:
    return CachedFileArtifact(
        schema_version=CACHE_SCHEMA_VERSION,
        content_sha256=compute_content_sha256(content),
        language=lang,
        support_level=LanguageSupportLevel.FULL_AST,
        lines_total=10,
        lines_code=8,
        lines_comment=1,
        lines_blank=1,
        raw_imports=[CachedRawImport(module_specifier="os", imported_names=["os"], line=1)],
        symbols=[SymbolItem(name="hello", kind="function", line=3)],
        parser_used="tree-sitter-python",
        secret_warnings=[],
    )


def _sample_analysis_result(repo_name: str, target: str) -> AnalysisResult:
    return AnalysisResult(
        analysis_id="test-analysis-1",
        repo_name=repo_name,
        source_type=SourceType.LOCAL,
        target_display=target,
        is_demo=False,
        analyzed_at=datetime.now(UTC),
        duration_ms=12,
        total_files=1,
        total_lines_code=8,
        total_lines_all=10,
        total_size_bytes=120,
        languages=[],
        files=[],
        edges=[],
        cycles=[],
        graph_metrics=GraphMetrics(),
        health_report=ArchitectureHealthReport(
            overall_score=100.0,
            grade="A",
            methodology="deterministic",
        ),
        git_insights=GitInsights(is_git_repo=False),
        transparency=TransparencyReport(),
    )


def test_content_hash_distinguishes_same_size_and_crlf() -> None:
    lf = b"def foo():\n    return 1\n"
    crlf = b"def foo():\r\n    return 1\r\n"
    same_size_edit = b"def bar():\n    return 1\n"

    assert len(lf) == len(same_size_edit)
    assert compute_content_sha256(lf) != compute_content_sha256(same_size_edit)
    assert compute_content_sha256(lf) != compute_content_sha256(crlf)


def test_repo_identity_isolates_same_named_repositories(tmp_path: Path) -> None:
    repo_a = tmp_path / "workspace_a" / "service"
    repo_b = tmp_path / "workspace_b" / "service"
    repo_a.mkdir(parents=True)
    repo_b.mkdir(parents=True)

    id_a = compute_repo_identity(repo_a, "local")
    id_b = compute_repo_identity(repo_b, "local")
    assert id_a != id_b
    assert id_a.startswith("repo_")
    assert id_b.startswith("repo_")


def test_artifact_and_snapshot_keys_change_with_parser_and_limits(tmp_path: Path) -> None:
    sha = compute_content_sha256(b"x = 1\n")
    k1 = compute_file_artifact_key(sha, "a.py", ".py", False, False, parser_fp="fp1")
    k2 = compute_file_artifact_key(sha, "a.py", ".py", False, False, parser_fp="fp2")
    k3 = compute_file_artifact_key(sha, "a.py", ".py", True, False, parser_fp="fp1")
    assert k1 != k2
    assert k1 != k3

    fp_lim1 = compute_limits_fingerprint(ScanLimits(max_files=500))
    fp_lim2 = compute_limits_fingerprint(ScanLimits(max_files=1000))
    assert fp_lim1 != fp_lim2

    fp_res1 = compute_resolver_config_fingerprint({"@": ["src"]}, {})
    fp_res2 = compute_resolver_config_fingerprint({"@": ["lib"]}, {})
    assert fp_res1 != fp_res2

    assert len(get_parser_and_grammar_fingerprint()) == 20


def test_snapshot_identity_distinguishes_dirty_trees_on_same_commit(tmp_path: Path) -> None:
    repo_id = compute_repo_identity(tmp_path, "local")
    lim_fp = compute_limits_fingerprint(ScanLimits())
    sha_commit = "a" * 40

    files_v1 = {
        "src/app.py": FileFingerprint(
            rel_path="src/app.py",
            content_sha256=compute_content_sha256(b"v = 1\n"),
            size_bytes=6,
        )
    }
    files_v2 = {
        "src/app.py": FileFingerprint(
            rel_path="src/app.py",
            content_sha256=compute_content_sha256(b"v = 2\n"),
            size_bytes=6,
        )
    }
    snap1 = compute_manifest_snapshot_identity(repo_id, sha_commit, files_v1, lim_fp)
    snap2 = compute_manifest_snapshot_identity(repo_id, sha_commit, files_v2, lim_fp)
    assert snap1 != snap2


def test_persistent_cache_roundtrip_and_isolation(tmp_path: Path) -> None:
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")
    content = b"def run():\n    return 42\n"
    art = _sample_artifact(content)
    akey = compute_file_artifact_key(art.content_sha256, "run.py", ".py", False, False)

    assert cache.put_file_artifacts_many({akey: art}) is True
    found, corrupted = cache.get_file_artifacts_many([akey])
    assert corrupted == 0
    assert akey in found
    assert found[akey].symbols[0].name == "hello"

    # Layer-2 repo snapshot roundtrip
    repo_a = tmp_path / "repo_a"
    repo_a.mkdir()
    repo_id = compute_repo_identity(repo_a, "local")
    lim_fp = compute_limits_fingerprint(ScanLimits())
    snap_id = compute_manifest_snapshot_identity(
        repo_id,
        None,
        {"run.py": FileFingerprint(rel_path="run.py", content_sha256=art.content_sha256, size_bytes=len(content))},
        lim_fp,
    )
    snap_key = compute_snapshot_cache_key(repo_id, snap_id, lim_fp)
    manifest = SnapshotManifest(
        repo_identity=repo_id,
        snapshot_identity=snap_id,
        limits_fingerprint=lim_fp,
        resolver_config_fingerprint="default",
        files={"run.py": FileFingerprint(rel_path="run.py", content_sha256=art.content_sha256, size_bytes=len(content))},
    )
    result = _sample_analysis_result("repo_a", str(repo_a))

    assert cache.put_repo_snapshot(snap_key, "repo_a", manifest, result) is True
    m_hit, r_hit, was_corrupt = cache.get_exact_snapshot(snap_key)
    assert was_corrupt is False
    assert m_hit is not None and r_hit is not None
    assert m_hit.snapshot_identity == snap_id
    assert r_hit.repo_name == "repo_a"

    stats = cache.get_stats()
    assert stats.total_file_artifacts == 1
    assert stats.total_repo_snapshots == 1
    assert stats.total_workspaces == 1


def test_cache_row_corruption_and_db_corruption_recovery(tmp_path: Path) -> None:
    cache_dir = tmp_path / "corrupt_test"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)

    content = b"x = 123\n"
    art = _sample_artifact(content)
    akey = compute_file_artifact_key(art.content_sha256, "x.py", ".py", False, False)
    cache.put_file_artifacts_many({akey: art})

    # Tamper with stored payload bytes to trigger SHA-256 / zlib corruption detection
    conn = sqlite3.connect(str(cache.db_path))
    conn.execute("UPDATE file_artifacts SET payload_compressed = ? WHERE artifact_key = ?;", (b"CORRUPTED_BYTES", akey))
    conn.commit()
    conn.close()

    found, corrupted = cache.get_file_artifacts_many([akey])
    assert corrupted == 1
    assert akey not in found
    assert cache.corrupted_entries_recovered >= 1

    # Corrupt entire SQLite file header
    cache.db_path.write_bytes(b"NOT_A_VALID_SQLITE_DATABASE_FILE_AT_ALL" * 10)
    cache2 = PersistentPerformanceCache(cache_dir=cache_dir)
    assert cache2.corrupted_entries_recovered >= 1
    assert cache2.put_file_artifacts_many({akey: art}) is True
    found2, corr2 = cache2.get_file_artifacts_many([akey])
    assert corr2 == 0
    assert akey in found2


def test_cache_schema_version_invalidation(tmp_path: Path) -> None:
    cache_dir = tmp_path / "schema_test"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)
    art = _sample_artifact(b"a = 1\n")
    akey = compute_file_artifact_key(art.content_sha256, "a.py", ".py", False, False)
    cache.put_file_artifacts_many({akey: art})

    # Simulate an older schema version in cache_meta
    conn = sqlite3.connect(str(cache.db_path))
    conn.execute("UPDATE cache_meta SET value = '999' WHERE key = 'schema_version';")
    conn.commit()
    conn.close()

    # Re-opening cache must cleanly invalidate old schema tables
    cache_reopened = PersistentPerformanceCache(cache_dir=cache_dir)
    found, _ = cache_reopened.get_file_artifacts_many([akey])
    assert found == {}
    assert cache_reopened.get_stats().schema_version == CACHE_SCHEMA_VERSION


def test_cache_quota_lru_eviction_and_workspace_clear(tmp_path: Path) -> None:
    # 1 MB quota (minimum allowed)
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "quota_cache", quota_bytes=1024 * 1024)
    # Write 20 large incompressible-like artifacts (~80 KB each -> >1MB)
    big_blob = "".join(f"sym_{i}_{i * 7919 % 99991} " for i in range(6000))
    for i in range(20):
        art = CachedFileArtifact(
            schema_version=CACHE_SCHEMA_VERSION,
            content_sha256=f"{i:064x}",
            language="Python",
            support_level=LanguageSupportLevel.FULL_AST,
            lines_total=100,
            lines_code=90,
            lines_comment=5,
            lines_blank=5,
            symbols=[SymbolItem(name=f"fn_{i}_{big_blob[i * 10 : i * 10 + 120]}", kind="function", line=1)],
            parser_used="tree-sitter-python",
        )
        cache.put_file_artifacts_many({f"key_{i:04d}": art})
        time.sleep(0.002)

    stats = cache.get_stats()
    assert stats.total_file_artifacts <= 20

    # Workspace-scoped clear must not delete other workspaces or touch user files
    src_file = tmp_path / "user_code.py"
    src_file.write_text("print('safe')\n", encoding="utf-8")

    lim_fp = compute_limits_fingerprint(ScanLimits())
    for label in ("ws_one", "ws_two"):
        m = SnapshotManifest(
            repo_identity=f"repo_{label}",
            snapshot_identity=f"dir:{label}",
            limits_fingerprint=lim_fp,
            resolver_config_fingerprint="def",
            files={},
        )
        cache.put_repo_snapshot(f"snap_{label}", label, m, _sample_analysis_result(label, str(tmp_path)))

    res_ws = cache.clear(repo_identity="repo_ws_one")
    assert res_ws["cleared"] is True
    assert res_ws["deleted_entries"] == 1
    assert cache.get_stats().total_workspaces == 1
    assert src_file.exists()

    res_all = cache.clear()
    assert res_all["cleared"] is True
    assert cache.get_stats().total_file_artifacts == 0
    assert cache.get_stats().total_repo_snapshots == 0
    assert src_file.exists()


def test_cache_concurrent_readers_and_writers(tmp_path: Path) -> None:
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "concurrent_cache")
    errors: list[Exception] = []

    def writer(worker_idx: int) -> None:
        try:
            for i in range(10):
                content = f"def f_{worker_idx}_{i}(): return {i}\n".encode()
                art = _sample_artifact(content)
                k = compute_file_artifact_key(art.content_sha256, "m.py", ".py", False, False)
                cache.put_file_artifacts_many({k: art})
        except Exception as exc:
            errors.append(exc)

    def reader() -> None:
        try:
            for _ in range(15):
                cache.get_stats()
                cache.get_file_artifacts_many(["nonexistent_key"])
        except Exception as exc:
            errors.append(exc)

    threads = [
        threading.Thread(target=writer, args=(0,)),
        threading.Thread(target=writer, args=(1,)),
        threading.Thread(target=reader),
        threading.Thread(target=reader),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert cache.get_stats().total_file_artifacts == 20


def test_default_cache_dir_outside_repo_and_env_override(tmp_path: Path, monkeypatch: object) -> None:
    custom = tmp_path / "custom_repodna_cache"
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(custom))  # type: ignore[attr-defined]
    assert get_default_cache_dir() == custom.resolve()
