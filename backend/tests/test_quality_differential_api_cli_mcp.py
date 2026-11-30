"""Differential equivalence, ruleset cache invalidation, live freshness, REST API, CLI, and MCP tests for v0.10.0."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from repodna.api.app import app
from repodna.cli.main import main as cli_main
from repodna.core.analyzer import run_repository_analysis
from repodna.live import FreshnessLevel, LiveResourceLimits, LiveSession
from repodna.mcp.server import RepoDNAMCPServer
from repodna.performance.cache import PersistentPerformanceCache
from repodna.quality import (
    QualityIntelligenceEngine,
    SymbolImpactChangeKind,
    compute_symbol_impact,
    export_quality_to_json,
)
from repodna.schemas.models import ScanRequest, SourceType


def _make_sample_repo(root: Path) -> None:
    (root / "core.py").write_text(
        """
def compute(x, y):
    if x > 0:
        if y > 0:
            return x + y
        return x
    return 0

def _dead_helper():
    return 42
""",
        encoding="utf-8",
    )
    (root / "test_core.py").write_text(
        "import core\ndef test_compute():\n    assert core.compute(1, 2) == 3\n",
        encoding="utf-8",
    )


def test_differential_quality_equivalence_and_ruleset_cache_invalidation(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _make_sample_repo(repo)
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")

    analysis = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), use_cache=True),
        cache=cache,
    )
    cold = QualityIntelligenceEngine.analyze(root_path=repo, analysis=analysis, use_cache=False)
    warm_miss = QualityIntelligenceEngine.analyze(root_path=repo, analysis=analysis, use_cache=True, cache=cache)
    warm_hit = QualityIntelligenceEngine.analyze(root_path=repo, analysis=analysis, use_cache=True, cache=cache)

    assert warm_miss.cache_hit is False
    assert warm_hit.cache_hit is True
    assert export_quality_to_json(cold, deterministic=True) == export_quality_to_json(warm_hit, deterministic=True)

    # Mutate .repodna/quality.yml threshold -> MUST invalidate cache (no stale ruleset hit!)
    (repo / ".repodna").mkdir()
    (repo / ".repodna" / "quality.yml").write_text(
        'version: "1"\nrules:\n  QUAL-001:\n    enabled: true\n    max_cyclomatic: 2\n',
        encoding="utf-8",
    )
    after_cfg = QualityIntelligenceEngine.analyze(root_path=repo, analysis=analysis, use_cache=True, cache=cache)
    assert after_cfg.cache_hit is False
    assert after_cfg.ruleset_fingerprint != warm_hit.ruleset_fingerprint
    assert any(f.rule_id == "QUAL-001" for f in after_cfg.findings)


def test_symbol_impact_removed_and_coverage_loss_guard(tmp_path: Path) -> None:
    repo = tmp_path / "imp"
    repo.mkdir()
    _make_sample_repo(repo)
    (repo / ".repodna").mkdir()
    (repo / ".repodna" / "quality.yml").write_text(
        'version: "1"\nrules:\n  QUAL-001:\n    max_cyclomatic: 2\n', encoding="utf-8"
    )
    from repodna.brain.indexer import SymbolIndexer

    a1 = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo), use_cache=False))
    q1 = QualityIntelligenceEngine.analyze(root_path=repo, analysis=a1, use_cache=False)
    idx1 = SymbolIndexer(repo, analysis=a1, use_cache=False)
    idx1.index_all()

    # Remove `compute` -> potential breaking change detected via BEFORE snapshot!
    (repo / "core.py").write_text("def replacement():\n    return 1\n", encoding="utf-8")
    a2 = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo), use_cache=False))
    q2 = QualityIntelligenceEngine.analyze(root_path=repo, analysis=a2, use_cache=False)
    idx2 = SymbolIndexer(repo, analysis=a2, use_cache=False)
    idx2.index_all()

    impact = compute_symbol_impact(
        before_symbols=list(idx1._symbols_by_id.values()),
        after_symbols=list(idx2._symbols_by_id.values()),
        before_findings=q1.findings,
        after_findings=q2.findings,
        coverage_loss_detected=True,
    )
    assert any(it.change_kind == SymbolImpactChangeKind.REMOVED and it.symbol_name == "compute" and it.is_potential_breaking for it in impact.items)
    # Coverage loss MUST NOT mark missing findings as resolved!
    assert not any(it.change_kind == SymbolImpactChangeKind.QUALITY_RESOLVED for it in impact.items)
    assert any(it.change_kind == SymbolImpactChangeKind.UNKNOWN_COVERAGE_LOSS for it in impact.items)


def test_live_session_independent_quality_freshness(tmp_path: Path) -> None:
    repo = tmp_path / "live_q"
    repo.mkdir()
    _make_sample_repo(repo)
    sess = LiveSession(
        root_path=repo,
        force_polling=True,
        live_limits=LiveResourceLimits(debounce_ms=60, max_batch_wait_ms=250, poll_interval_ms=100),
        persist_history=False,
    )
    sess.start(wait_initial_seconds=8.0)
    try:
        assert sess.wait_until_idle(timeout=8.0)
        rep, q_fresh = sess.get_latest_quality_report(refresh=True)
        assert rep is not None
        assert q_fresh == FreshnessLevel.VERIFIED_CURRENT
        assert sess.get_info().quality_freshness == FreshnessLevel.VERIFIED_CURRENT

        gen_before = sess.get_info().published_change_generation

        # Modify file -> core snapshot updates, quality_freshness becomes STALE until refreshed!
        import time

        (repo / "core.py").write_text("def compute(x, y):\n    return x + y\n", encoding="utf-8")
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if sess.get_info().published_change_generation > gen_before:
                break
            time.sleep(0.05)
        assert sess.wait_until_idle(timeout=8.0)
        assert sess.get_info().published_change_generation > gen_before
        assert sess.get_info().freshness == FreshnessLevel.VERIFIED_CURRENT
        assert sess.get_info().quality_freshness == FreshnessLevel.STALE

        rep2, q_fresh2 = sess.get_latest_quality_report(refresh=True)
        assert rep2 is not None
        assert q_fresh2 == FreshnessLevel.VERIFIED_CURRENT
        assert sess.get_info().quality_freshness == FreshnessLevel.VERIFIED_CURRENT
    finally:
        sess.stop(timeout=4.0)


def test_quality_api_cli_and_34_mcp_tools(tmp_path: Path, capsys: object) -> None:
    repo = tmp_path / "api_q"
    repo.mkdir()
    _make_sample_repo(repo)

    client = TestClient(app)
    cap_resp = client.get("/api/capabilities")
    assert cap_resp.status_code == 200
    assert "C#" in cap_resp.json()["parsers"]

    scan_resp = client.post(
        "/api/scan",
        json={"source_type": "local", "target": str(repo), "use_cache": False},
    )
    assert scan_resp.status_code == 200
    aid = scan_resp.json()["analysis_id"]

    assert client.get(f"/api/analyses/{aid}/quality").status_code == 200
    sarif_resp = client.get(f"/api/analyses/{aid}/quality?format=sarif")
    assert sarif_resp.status_code == 200 and sarif_resp.json()["version"] == "2.1.0"
    assert client.get(f"/api/analyses/{aid}/findings?limit=10").status_code == 200
    assert client.get(f"/api/analyses/{aid}/complexity?sort_by=cyclomatic").status_code == 200
    assert client.get(f"/api/analyses/{aid}/duplicates").status_code == 200
    assert client.get(f"/api/analyses/{aid}/unused-code").status_code == 200
    assert client.get(f"/api/analyses/{aid}/test-map").status_code == 200
    assert client.get(f"/api/analyses/{aid}/symbol-impact").status_code == 200

    # CLI clean JSON & SARIF output
    assert cli_main(["quality", str(repo), "--format", "json", "--no-cache"]) == 0
    assert cli_main(["quality", str(repo), "--format", "sarif", "--no-cache"]) == 0
    assert cli_main(["complexity", str(repo), "--format", "json"]) == 0
    assert cli_main(["duplicates", str(repo), "--format", "json"]) == 0
    assert cli_main(["unused", str(repo), "--format", "json"]) == 0
    assert cli_main(["test-map", str(repo), "--format", "json"]) == 0

    # MCP 34 tools + protocol invocation of all 7 new read-only tools
    mcp = RepoDNAMCPServer(allowed_roots=[tmp_path])
    tools = mcp.get_tools_list()
    assert len(tools) == 47
    for tname in (
        "repodna_code_quality",
        "repodna_get_quality_findings",
        "repodna_symbol_complexity",
        "repodna_find_duplicates",
        "repodna_unused_candidates",
        "repodna_test_relationships",
        "repodna_symbol_change_impact",
    ):
        res = mcp.call_tool(tname, {"target": str(repo)})
        assert not res.get("isError"), f"{tname} failed: {res}"
        parsed = json.loads(res["content"][0]["text"])
        assert isinstance(parsed, dict)
