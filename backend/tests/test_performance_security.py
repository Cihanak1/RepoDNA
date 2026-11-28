"""Adversarial security & reliability tests for RepoDNA v0.8.0 Performance Engine.

Verifies:
- Zero pickle / arbitrary-code-execution deserialization in performance modules.
- Symlink escapes outside repository root are blocked and never cached.
- Corrupted SQLite database & tampered cached JSON/zlib blobs recover cleanly.
- Cross-repository snapshot isolation (no key collision across distinct repos).
- Scan limits isolation (truncated vs full limit snapshots never bleed).
- Cooperative cancellation never commits partial/corrupt cache snapshots.
- Unwritable / read-only cache path degrades gracefully without crashing.
- Sensitive credential strings never leak into cache workspace labels or metrics.
"""

from __future__ import annotations

import ast
import os
import sqlite3
from pathlib import Path

import pytest

from repodna.core.analyzer import ScanCancelledError, run_repository_analysis
from repodna.performance.cache import PersistentPerformanceCache
from repodna.performance.identity import compute_repo_identity
from repodna.schemas.models import ScanLimits, ScanRequest, SourceType


def test_performance_package_never_imports_pickle_or_unsafe_deserializers() -> None:
    perf_dir = Path(__file__).resolve().parents[1] / "repodna" / "performance"
    forbidden = {"pickle", "cPickle", "marshal", "shelve", "dill", "yaml"}
    for py_file in perf_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden, (
                        f"Forbidden import {alias.name} in {py_file.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden, (
                    f"Forbidden import-from {node.module} in {py_file.name}"
                )


def test_symlink_escape_outside_repo_is_blocked_and_never_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "cache"))
    outside = tmp_path / "outside_secret.py"
    outside.write_text('API_SECRET = "SUPER_SECRET_DO_NOT_LEAK"\n', encoding="utf-8")

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "safe.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")

    link_path = repo / "escape.py"
    try:
        os.symlink(outside, link_path)
    except OSError:
        pytest.skip("OS policy does not permit unprivileged symlink creation")

    result = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    )
    file_ids = {f.id for f in result.files}
    assert "safe.py" in file_ids
    assert "escape.py" not in file_ids
    assert any(s.reason == "symlink_outside_root" for s in result.transparency.skipped_files)

    # Confirm second warm run also never surfaces the escaped symlink
    warm = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    )
    assert "escape.py" not in {f.id for f in warm.files}


def test_tampered_cached_blob_and_corrupted_db_recover_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(cache_dir))
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def alpha() -> int:\n    return 10\n", encoding="utf-8")
    (repo / "b.py").write_text("from a import alpha\nval = alpha()\n", encoding="utf-8")

    first = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    )
    assert first.total_files == 2

    # 1. Tamper with stored payload bytes in SQLite
    db_path = PersistentPerformanceCache(cache_dir).db_path
    conn = sqlite3.connect(str(db_path))
    conn.execute("UPDATE repo_snapshots SET result_compressed = ?", (b"corrupted-not-zlib-payload",))
    conn.execute("UPDATE file_artifacts SET payload_compressed = ?", (b"corrupted-file-artifact",))
    conn.commit()
    conn.close()

    recovered_blob = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    )
    assert recovered_blob.total_files == 2
    assert recovered_blob.graph_metrics.total_edges == first.graph_metrics.total_edges
    assert recovered_blob.performance is not None
    assert recovered_blob.performance.analysis_mode_executed == "full"

    # 2. Overwrite SQLite database header with random garbage
    db_path.write_bytes(b"NOT A VALID SQLITE DATABASE FILE" * 64)
    recovered_db = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    )
    assert recovered_db.total_files == 2
    assert recovered_db.graph_metrics.total_edges == first.graph_metrics.total_edges


def test_cross_repo_isolation_prevents_snapshot_collision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "cache"))
    repo_a = tmp_path / "project_alpha"
    repo_b = tmp_path / "project_beta"
    repo_a.mkdir()
    repo_b.mkdir()

    (repo_a / "main.py").write_text("def alpha_only() -> int:\n    return 1\n", encoding="utf-8")
    (repo_b / "main.py").write_text("def beta_only() -> int:\n    return 2\n", encoding="utf-8")

    assert compute_repo_identity(repo_a, "local", str(repo_a)) != compute_repo_identity(
        repo_b, "local", str(repo_b)
    )

    res_a = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo_a)))
    res_b = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo_b)))

    assert [s.name for s in res_a.files[0].symbols] == ["alpha_only"]
    assert [s.name for s in res_b.files[0].symbols] == ["beta_only"]
    assert res_a.repo_name == "project_alpha"
    assert res_b.repo_name == "project_beta"


def test_scan_limits_change_prevents_stale_truncated_snapshot_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "cache"))
    repo = tmp_path / "many_files"
    repo.mkdir()
    for i in range(15):
        (repo / f"m_{i}.py").write_text(f"VAL_{i} = {i}\n", encoding="utf-8")

    small_limits = ScanLimits(max_files=10)
    res_truncated = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), limits=small_limits)
    )
    assert res_truncated.total_files == 10
    assert res_truncated.transparency.truncated_by_limits is True

    full_limits = ScanLimits(max_files=100)
    res_full = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), limits=full_limits)
    )
    assert res_full.total_files == 15
    assert res_full.transparency.truncated_by_limits is False
    assert res_full.performance is not None
    assert res_full.performance.analysis_mode_executed != "warm_snapshot"


def test_cancellation_leaves_zero_partial_snapshots_in_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(cache_dir))
    repo = tmp_path / "cancel_repo"
    repo.mkdir()
    for i in range(8):
        (repo / f"f_{i}.py").write_text(f"def fn_{i}() -> int:\n    return {i}\n", encoding="utf-8")

    calls = {"count": 0}

    def cancel_after_start() -> bool:
        calls["count"] += 1
        return calls["count"] >= 2

    with pytest.raises(ScanCancelledError):
        run_repository_analysis(
            ScanRequest(source_type=SourceType.LOCAL, target=str(repo)),
            is_cancelled=cancel_after_start,
        )

    stats = PersistentPerformanceCache(cache_dir).get_stats()
    assert stats.total_repo_snapshots == 0


def test_unwritable_cache_path_degrades_gracefully_without_crashing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Point REPODNA_CACHE_DIR at a regular file so directory creation/SQLite open fails
    blocker_file = tmp_path / "not_a_directory"
    blocker_file.write_text("blocker", encoding="utf-8")
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(blocker_file))

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "mod.py").write_text("def ok() -> int:\n    return 42\n", encoding="utf-8")

    result = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    )
    assert result.total_files == 1
    assert result.files[0].id == "mod.py"


def test_cache_metadata_never_leaks_detected_secret_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(cache_dir))
    repo = tmp_path / "secret_repo"
    repo.mkdir()
    fake_token = "ghp_1234567890abcdefghijklmnopqrstuvwxyzABCD"
    (repo / "config.py").write_text(f'TOKEN = "{fake_token}"\n', encoding="utf-8")

    result = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    )
    assert result.performance is not None
    perf_json = result.performance.model_dump_json()
    assert fake_token not in perf_json

    stats_json = PersistentPerformanceCache(cache_dir).get_stats().model_dump_json()
    assert fake_token not in stats_json
