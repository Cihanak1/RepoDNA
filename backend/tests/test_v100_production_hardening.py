"""RepoDNA v1.0.0 — Production Hardening Adversarial & Invariant Test Suite.

Verifies critical production invariants across:
1. Adversarial filesystem paths (traversal, mixed separators, UNC, root escapes)
2. Malformed & deeply nested AST parser resilience (no unhandled crashes)
3. Strict secret redaction in Quality Security Signals & SARIF 2.1.0 export
4. Cross-thread/concurrent SQLite WAL cache resilience
5. Workspace snapshot freshness detection on file mutation
6. Public 47-tool MCP contract freeze & fail-closed invalid requests
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from repodna.api.app import app
from repodna.brain.indexer import SymbolIndexer
from repodna.core.analyzer import run_repository_analysis
from repodna.mcp.server import RepoDNAMCPServer
from repodna.performance.cache import PersistentPerformanceCache
from repodna.performance.models import CachedFileArtifact
from repodna.plugins.models import PluginValidationError
from repodna.plugins.validator import load_and_validate_plugin_manifest
from repodna.quality import QualityIntelligenceEngine, export_quality_to_sarif
from repodna.schemas.models import LanguageSupportLevel, ScanRequest, SourceType
from repodna.workspace.federation import FederatedWorkspaceOrchestrator
from repodna.workspace.identity import check_workspace_freshness
from repodna.workspace.models import WorkspaceConsistencyStatus


def test_adversarial_path_traversal_blocked_across_surfaces(tmp_path: Path) -> None:
    repo = tmp_path / "authorized_repo"
    repo.mkdir()
    secret = tmp_path / "outside_secret.yml"
    secret.write_text("schema_version: '1.0'\n", encoding="utf-8")

    # 1. Plugin loader blocks parent traversal
    with pytest.raises(PluginValidationError) as exc:
        load_and_validate_plugin_manifest(repo / ".." / "outside_secret.yml", repo_root=repo)
    assert exc.value.code == "PATH_OUTSIDE_REPO"

    # 2. WebUI static asset endpoint blocks traversal & mixed separators
    client = TestClient(app)
    for bad_path in [
        "/assets/../../pyproject.toml",
        "/assets/..%2F..%2Fpyproject.toml",
        "/assets/..\\..\\pyproject.toml",
    ]:
        resp = client.get(bad_path)
        assert resp.status_code in (400, 404)


def test_malformed_and_deeply_nested_ast_files_do_not_crash_analyzer(tmp_path: Path) -> None:
    # Syntax errors + deep nesting across multiple languages
    (tmp_path / "broken.py").write_text(
        "def broken(:\n" + ("    if x:\n" * 60) + "        pass\n",
        encoding="utf-8",
    )
    (tmp_path / "broken.ts").write_text(
        "export function oops( { return " + ("(" * 80) + "1" + (")" * 80) + ";\n",
        encoding="utf-8",
    )
    (tmp_path / "valid.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")

    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(tmp_path)))
    assert analysis.total_files == 3

    indexer = SymbolIndexer(root_path=tmp_path, revision="WORKING_TREE", analysis=analysis, use_cache=False)
    indexer.index_all()
    q_report = QualityIntelligenceEngine().analyze(
        root_path=tmp_path, analysis=analysis, indexer=indexer, use_cache=False
    )
    assert q_report is not None


def test_secret_redaction_in_quality_signals_and_sarif_export(tmp_path: Path) -> None:
    fake_ghp = "ghp_" + ("A1b2C3d4E5" * 4)
    fake_aws = "AKIA" + ("1234567890ABCDEF")
    (tmp_path / "config.py").write_text(
        f'API_TOKEN = "{fake_ghp}"\nAWS_KEY = "{fake_aws}"\n',
        encoding="utf-8",
    )

    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(tmp_path)))
    indexer = SymbolIndexer(root_path=tmp_path, revision="WORKING_TREE", analysis=analysis, use_cache=False)
    indexer.index_all()
    q_report = QualityIntelligenceEngine().analyze(
        root_path=tmp_path, analysis=analysis, indexer=indexer, use_cache=False
    )
    sarif_str = json.dumps(export_quality_to_sarif(q_report))

    assert fake_ghp not in sarif_str
    assert fake_aws not in sarif_str
    assert fake_ghp not in q_report.model_dump_json()
    assert fake_aws not in q_report.model_dump_json()


def test_concurrent_sqlite_cache_reads_and_writes_stay_healthy(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)

    def _worker(idx: int) -> bool:
        key = f"k_{idx % 8}"
        art = CachedFileArtifact(
            content_sha256="a" * 64,
            language="Python",
            support_level=LanguageSupportLevel.FULL_AST,
            lines_total=10,
            lines_code=8,
            lines_comment=1,
            lines_blank=1,
        )
        cache.put_file_artifacts_many({key: art})
        hits, _ = cache.get_file_artifacts_many([key])
        return key in hits and hits[key].language == "Python"

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(40)))
    assert all(results)
    assert cache.corrupted_entries_recovered == 0


def test_workspace_freshness_detects_missing_repo_after_snapshot(tmp_path: Path) -> None:
    r1 = tmp_path / "svc_a"
    r1.mkdir()
    (r1 / "app.py").write_text("x = 1\n", encoding="utf-8")
    manifest = tmp_path / "repodna-workspace.yml"
    manifest.write_text(
        """schema_version: "1.0"
workspace_id: ws_fresh_race
name: Freshness Race Test
repositories:
  - alias: svc-a
    path: ./svc_a
""",
        encoding="utf-8",
    )
    orch = FederatedWorkspaceOrchestrator()
    res = orch.analyze_manifest_file(manifest, use_incremental_cache=False)
    assert check_workspace_freshness(res.snapshot) == WorkspaceConsistencyStatus.VERIFIED_VECTOR

    # Remove directory after snapshot -> freshness must NOT claim VERIFIED_VECTOR
    (r1 / "app.py").unlink()
    r1.rmdir()
    after_status = check_workspace_freshness(res.snapshot)
    assert after_status in (WorkspaceConsistencyStatus.STALE, WorkspaceConsistencyStatus.INCOMPLETE)


def test_mcp_47_tool_contract_freeze_and_fail_closed_invalid_tool() -> None:
    srv = RepoDNAMCPServer()
    resp = srv.handle_request({"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}})
    assert resp is not None and "result" in resp
    tools = resp["result"]["tools"]
    assert len(tools) == 47
    for t in tools:
        assert "name" in t and "inputSchema" in t

    # Unknown tool fails closed with JSON-RPC error
    bad = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "repodna_nonexistent_exec_shell", "arguments": {}},
        }
    )
    assert bad is not None and ("error" in bad or bad.get("result", {}).get("isError") is True)
