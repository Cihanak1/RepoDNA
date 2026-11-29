"""Integration tests for Performance Engine CLI, REST API, Async Job Lifecycle, and MCP Freshness."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from repodna.api.app import app
from repodna.cli.main import main as cli_main
from repodna.mcp.server import RepoDNAMCPServer

client = TestClient(app)


def _make_repo(root: Path) -> Path:
    proj = root / "perf_proj"
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "a.py").write_text("from b import greet\n\ndef main():\n    return greet()\n", encoding="utf-8")
    (proj / "b.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    return proj


def test_api_performance_endpoints_and_cache_clear(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "api_cache"))
    proj = _make_repo(tmp_path)

    # 1. Cold scan via /api/scan
    r1 = client.post(
        "/api/scan",
        json={"source_type": "local", "target": str(proj), "analysis_mode": "auto", "use_cache": True},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["performance"]["analysis_mode_executed"] == "full"
    analysis_id = d1["analysis_id"]

    # 2. Warm scan via /api/jobs
    j_resp = client.post(
        "/api/jobs",
        json={"source_type": "local", "target": str(proj), "analysis_mode": "auto", "use_cache": True},
    )
    assert j_resp.status_code == 202
    job_id = j_resp.json()["job_id"]
    for _ in range(40):
        st = client.get(f"/api/jobs/{job_id}").json()
        if st["status"] == "completed":
            break
        time.sleep(0.03)
    assert st["status"] == "completed"
    assert st["cache_status"] == "hit"
    assert st["reused_files"] == 2
    assert st["reparsed_files"] == 0

    # 3. GET /api/analyses/{id}/performance
    perf_resp = client.get(f"/api/analyses/{analysis_id}/performance")
    assert perf_resp.status_code == 200
    pdata = perf_resp.json()
    assert pdata["analysis_id"] == analysis_id
    assert pdata["cache_stats"]["total_repo_snapshots"] >= 1

    # 4. GET /api/cache/stats & POST /api/cache/clear
    stats_resp = client.get("/api/cache/stats")
    assert stats_resp.status_code == 200
    assert stats_resp.json()["total_file_artifacts"] >= 2

    # Reject invalid repo_identity format
    bad_clear = client.post("/api/cache/clear", json={"repo_identity": "../../../etc"})
    assert bad_clear.status_code == 400

    clear_resp = client.post("/api/cache/clear", json={})
    assert clear_resp.status_code == 200
    assert clear_resp.json()["cleared"] is True
    assert client.get("/api/cache/stats").json()["total_repo_snapshots"] == 0


def test_cli_analyze_modes_cache_and_performance_report(
    tmp_path: Path, monkeypatch: Any, capsys: Any
) -> None:
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "cli_cache"))
    proj = _make_repo(tmp_path)

    # Pure JSON stdout check for analyze --mode full --workers 1
    rc = cli_main(["analyze", str(proj), "--mode", "full", "--workers", "1", "--format", "json"])
    assert rc == 0
    out_full = json.loads(capsys.readouterr().out)
    assert out_full["performance"]["analysis_mode_executed"] == "full"
    assert out_full["performance"]["fallback_reason"] == "mode_forced_full"

    # Second run with --mode auto -> warm_snapshot hit
    rc2 = cli_main(["analyze", str(proj), "--mode", "auto", "--format", "json"])
    assert rc2 == 0
    out_warm = json.loads(capsys.readouterr().out)
    assert out_warm["performance"]["analysis_mode_executed"] == "warm_snapshot"
    assert out_warm["performance"]["cache_status"] == "hit"

    # --no-cache bypass
    rc3 = cli_main(["analyze", str(proj), "--no-cache", "--format", "json"])
    assert rc3 == 0
    out_nc = json.loads(capsys.readouterr().out)
    assert out_nc["performance"]["cache_status"] == "bypassed"

    # repodna cache stats --format json
    rc4 = cli_main(["cache", "stats", "--format", "json"])
    assert rc4 == 0
    stats_json = json.loads(capsys.readouterr().out)
    assert stats_json["total_repo_snapshots"] >= 1

    # repodna performance report --format json
    rc5 = cli_main(["performance", "report", str(proj), "--format", "json"])
    assert rc5 == 0
    perf_json = json.loads(capsys.readouterr().out)
    assert perf_json["performance"]["cache_status"] == "hit"

    # repodna cache clear --format json
    rc6 = cli_main(["cache", "clear", "--format", "json"])
    assert rc6 == 0
    clear_json = json.loads(capsys.readouterr().out)
    assert clear_json["cleared"] is True


def test_mcp_exposes_snapshot_freshness_and_keeps_23_tools(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "mcp_cache"))
    proj = _make_repo(tmp_path)

    server = RepoDNAMCPServer(allowed_roots=[proj])
    tool_names = {t["name"] for t in server.get_tools_list()}
    assert len(tool_names) == 27
    assert {"repodna_live_status", "repodna_live_changes", "repodna_live_alerts", "repodna_live_context"}.issubset(tool_names)

    ov_raw = server.tool_repository_overview(target=str(proj), format="json")
    ov_data = json.loads(ov_raw)
    assert "snapshot_freshness" in ov_data
    assert ov_data["snapshot_freshness"]["snapshot_identity"] is not None
    assert ov_data["snapshot_freshness"]["freshness_status"] in (
        "fresh_full",
        "fresh_persistent_cache",
        "fresh_memory_cache",
        "fresh_incremental",
    )

    # Second query hits memory cache
    ov_raw2 = server.tool_repository_overview(target=str(proj), format="json")
    ov_data2 = json.loads(ov_raw2)
    assert ov_data2["snapshot_freshness"]["cache_hit"] is True
    assert ov_data2["snapshot_freshness"]["freshness_status"] == "fresh_memory_cache"
