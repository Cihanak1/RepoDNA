"""COR-02 & COR-03 regression tests: Complete snapshot freshness & quality_reports cache lifecycle."""

from __future__ import annotations

import os
from pathlib import Path

from repodna.mcp.server import RepoDNAMCPServer
from repodna.performance.cache import PersistentPerformanceCache
from repodna.workspace.federation import get_workspace_orchestrator
from repodna.workspace.identity import check_workspace_freshness
from repodna.workspace.models import WorkspaceConsistencyStatus


def test_cor02_mcp_fingerprint_detects_cpp_hidden_config_and_same_size_mtime(tmp_path: Path) -> None:
    repo = tmp_path / "cpp_repo"
    (repo / "src").mkdir(parents=True)
    (repo / ".repodna").mkdir(parents=True)
    c_file = repo / "src" / "main.cpp"
    cfg_file = repo / ".repodna" / "architecture.yml"
    c_file.write_text("int compute() { return 1; }\n", encoding="utf-8")
    cfg_file.write_text("version: 1\n", encoding="utf-8")

    server = RepoDNAMCPServer(allowed_roots=[repo])
    fp1, _ = server._compute_fingerprint(repo)

    # Same-size, same-mtime edit to C++ file MUST change fingerprint
    st_before = c_file.stat()
    c_file.write_text("int compute() { return 2; }\n", encoding="utf-8")
    os.utime(c_file, ns=(st_before.st_atime_ns, st_before.st_mtime_ns))
    fp2, _ = server._compute_fingerprint(repo)
    assert fp2 != fp1, "MCP fingerprint missed same-size/same-mtime C++ edit"

    # Hidden .repodna/architecture.yml edit MUST change fingerprint
    cfg_file.write_text("version: 2\n", encoding="utf-8")
    fp3, _ = server._compute_fingerprint(repo)
    assert fp3 != fp2, "MCP fingerprint missed .repodna/architecture.yml edit"


def test_cor02_workspace_freshness_detects_non_git_content_edits(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws"
    repo_a = ws_dir / "svc_a"
    (repo_a / "src").mkdir(parents=True)
    src_file = repo_a / "src" / "app.py"
    src_file.write_text("def run() -> int:\n    return 1\n", encoding="utf-8")

    manifest = ws_dir / "repodna-workspace.yml"
    manifest.write_text(
        'schema_version: "1.0"\nworkspace_id: "ws_fresh"\nname: "Freshness"\nrepositories:\n  - alias: "svc_a"\n    path: "./svc_a"\n',
        encoding="utf-8",
    )

    res = get_workspace_orchestrator().analyze_manifest_file(manifest, authorized_roots=[ws_dir])
    assert check_workspace_freshness(res.snapshot) != WorkspaceConsistencyStatus.STALE

    # Modify file in non-Git repo -> must detect STALE
    src_file.write_text("def run() -> int:\n    return 999\n", encoding="utf-8")
    assert check_workspace_freshness(res.snapshot) == WorkspaceConsistencyStatus.STALE


def test_cor03_quality_reports_integrated_in_clear_and_quota(tmp_path: Path) -> None:
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")
    ok = cache.put_quality_report(
        quality_key="qk_1",
        repo_identity="repo_abc123456789",
        snapshot_identity="snap_1",
        ruleset_fingerprint="rs_1",
        payload_json='{"score": 95, "findings": []}',
    )
    assert ok is True
    assert cache.get_quality_report("qk_1") is not None

    # Per-repo clear removes quality_reports for that repo
    cleared = cache.clear(repo_identity="repo_abc123456789")
    assert cleared["cleared"] is True
    assert cleared["deleted_entries"] >= 1
    assert cache.get_quality_report("qk_1") is None

    # Full clear also removes quality_reports
    cache.put_quality_report(
        quality_key="qk_2",
        repo_identity="repo_def123456789",
        snapshot_identity="snap_2",
        ruleset_fingerprint="rs_1",
        payload_json='{"score": 90, "findings": []}',
    )
    full_cleared = cache.clear()
    assert full_cleared["cleared"] is True
    assert cache.get_quality_report("qk_2") is None
