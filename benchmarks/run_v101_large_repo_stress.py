"""Large repository stress benchmarks (1,000+ and 5,000+ files synthetic + real RepoDNA) for v1.0.1."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from repodna import __version__
from repodna.core.analyzer import run_repository_analysis
from repodna.schemas.models import ScanLimits, ScanRequest, SourceType

REPO_ROOT = Path(__file__).resolve().parents[1]


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def _build_synthetic_repo(root: Path, file_count: int) -> Path:
    src = root / "pkg"
    src.mkdir(parents=True, exist_ok=True)
    (src / "__init__.py").write_text("", encoding="utf-8")
    for idx in range(file_count - 1):
        mod_dir = src / f"grp_{idx // 50}"
        mod_dir.mkdir(exist_ok=True)
        prev_import = f"from pkg.grp_{(idx - 1) // 50}.mod_{idx - 1} import fn_{idx - 1}\n" if idx > 0 and idx % 50 != 0 else ""
        (mod_dir / f"mod_{idx}.py").write_text(
            f"{prev_import}def fn_{idx}(x: int) -> int:\n    return x + {idx}\n",
            encoding="utf-8",
        )
    return root


def _benchmark_target(label: str, repo_path: Path, *, max_files: int, kind: str) -> dict[str, Any]:
    proc = psutil.Process(os.getpid())
    limits = ScanLimits(max_files=max_files, timeout_seconds=120)

    # Cold uncached
    t0 = time.perf_counter()
    res_cold = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo_path), limits=limits, use_cache=False, analysis_mode="full")
    )
    cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    # Warm cached (prime + read)
    run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo_path), limits=limits, use_cache=True, analysis_mode="auto")
    )
    t1 = time.perf_counter()
    res_warm = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo_path), limits=limits, use_cache=True, analysis_mode="auto")
    )
    warm_ms = round((time.perf_counter() - t1) * 1000.0, 2)

    rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    return {
        "label": label,
        "kind": kind,
        "total_files": res_cold.total_files,
        "total_lines_code": res_cold.total_lines_code,
        "total_edges": len(res_cold.edges),
        "max_files_limit": max_files,
        "cold_full_ms": cold_ms,
        "warm_cached_ms": warm_ms,
        "speedup_warm_vs_cold": round(cold_ms / max(warm_ms, 0.1), 2),
        "process_rss_mb": rss_mb,
        "warm_mode_executed": getattr(res_warm.performance, "analysis_mode", "auto") if res_warm.performance else "unknown",
    }


def main() -> int:
    results: list[dict[str, Any]] = []
    # 1. Real repository (RepoDNA itself)
    results.append(_benchmark_target("RepoDNA (real)", REPO_ROOT, max_files=2500, kind="real"))

    # 2. Synthetic 1,050 files
    with tempfile.TemporaryDirectory(prefix="repodna_stress_1k_") as td1:
        r1 = _build_synthetic_repo(Path(td1) / "repo_1k", 1050)
        results.append(_benchmark_target("Synthetic 1,050 files", r1, max_files=2500, kind="synthetic"))

    # 3. Synthetic 5,050 files (tests 5,000+ scale with explicit max_files=6000)
    with tempfile.TemporaryDirectory(prefix="repodna_stress_5k_") as td5:
        r5 = _build_synthetic_repo(Path(td5) / "repo_5k", 5050)
        results.append(_benchmark_target("Synthetic 5,050 files", r5, max_files=6000, kind="synthetic"))

    report = {
        "product_version": __version__,
        "commit_sha": _git_sha(),
        "generated_at": datetime.now(UTC).isoformat(),
        "results": results,
    }
    out_path = REPO_ROOT / "benchmarks" / "results" / "v101_large_repo_stress.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
