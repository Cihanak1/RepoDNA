"""RepoDNA v0.12.0 — Real Ecosystem Performance Benchmarks.

Measures actual wall-clock latency (zero synthetic/hardcoded metrics) for:
1. Ecosystem handshake endpoint latency (/api/ecosystem/handshake)
2. Ecosystem doctor diagnostic latency (/api/ecosystem/doctor)
3. Declarative plugin validation across all 4 official example packs
4. Declarative plugin evaluation overhead on RepoDNA's own repository
5. Core analysis baseline time (to verify zero regression vs v0.11.0)
"""

from __future__ import annotations

import json
import platform
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from repodna import __version__
from repodna.api.app import app
from repodna.core.analyzer import run_repository_analysis
from repodna.plugins.evaluator import evaluate_declarative_plugins
from repodna.plugins.validator import load_and_validate_plugin_manifest
from repodna.schemas.models import ScanRequest, SourceType

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_FILE = REPO_ROOT / "benchmarks" / "results" / "v012_ecosystem_benchmarks.json"


def _bench_ms(fn: Any, runs: int = 5) -> dict[str, float]:
    samples: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return {
        "runs": float(runs),
        "min_ms": round(min(samples), 3),
        "median_ms": round(statistics.median(samples), 3),
        "max_ms": round(max(samples), 3),
    }


def main() -> int:
    client = TestClient(app)

    handshake_stats = _bench_ms(
        lambda: client.get("/api/ecosystem/handshake", params={"client_protocol": "1.0"}),
        runs=15,
    )
    doctor_stats = _bench_ms(lambda: client.get("/api/ecosystem/doctor"), runs=5)

    plugin_paths = sorted((REPO_ROOT / "examples" / "plugins").glob("*.yml"))
    manifests = []

    def _validate_all() -> None:
        nonlocal manifests
        manifests = [load_and_validate_plugin_manifest(p, repo_root=REPO_ROOT) for p in plugin_paths]

    plugin_validate_stats = _bench_ms(_validate_all, runs=10)

    t0 = time.perf_counter()
    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(REPO_ROOT)))
    core_analysis_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    eval_findings_count = 0

    def _eval_all() -> None:
        nonlocal eval_findings_count
        res = evaluate_declarative_plugins(manifests, analysis)
        eval_findings_count = len(res.findings)

    plugin_eval_stats = _bench_ms(_eval_all, runs=5)

    payload = {
        "schema_version": "1.0",
        "product_version": __version__,
        "generated_at": datetime.now(UTC).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "repository": analysis.repo_name,
            "files_analyzed": analysis.total_files,
        },
        "benchmarks": {
            "ecosystem_handshake_api": handshake_stats,
            "ecosystem_doctor_api": doctor_stats,
            "plugin_validate_4_packs": plugin_validate_stats,
            "core_repository_analysis_ms": core_analysis_ms,
            "plugin_evaluate_4_packs_on_self": {
                **plugin_eval_stats,
                "findings_count": eval_findings_count,
                "overhead_pct_of_core_analysis": round(
                    (plugin_eval_stats["median_ms"] / max(core_analysis_ms, 0.01)) * 100.0, 3
                ),
            },
        },
    }

    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
