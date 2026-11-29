"""Empirical Accuracy & Performance Benchmark Harness for RepoDNA v0.10.0 Deep Code Intelligence.

Measures real, unmocked performance and coverage across open-source repositories
(existing 7 v0.8/v0.9 repos + C#/Java/C/C++ OSS repos if present in benchmarks/fixtures/external)
without executing any target repository code, compilers, or build scripts.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

from repodna.core.analyzer import run_repository_analysis
from repodna.performance.cache import PersistentPerformanceCache
from repodna.quality import QualityIntelligenceEngine
from repodna.schemas.models import ScanRequest, SourceType

EXTERNAL_DIR = REPO_ROOT / "benchmarks" / "fixtures" / "external"
RESULTS_PATH = REPO_ROOT / "benchmarks" / "results" / "v010_intelligence_benchmarks.json"

NEW_OSS_CANDIDATES: list[tuple[str, str, str]] = [
    ("DapperLib/Dapper", "https://github.com/DapperLib/Dapper.git", "dapper"),
    ("google/gson", "https://github.com/google/gson.git", "gson"),
    ("jqlang/jq", "https://github.com/jqlang/jq.git", "jq"),
    ("fmtlib/fmt", "https://github.com/fmtlib/fmt.git", "fmt"),
]

EXISTING_REPOS: list[tuple[str, Path]] = [
    ("RepoDNA", REPO_ROOT),
    ("psf/requests", EXTERNAL_DIR / "requests"),
    ("pallets/flask", EXTERNAL_DIR / "flask"),
    ("colinhacks/zod", EXTERNAL_DIR / "zod"),
    ("expressjs/express", EXTERNAL_DIR / "express"),
    ("go-chi/chi", EXTERNAL_DIR / "chi"),
    ("BurntSushi/ripgrep", EXTERNAL_DIR / "ripgrep"),
]


def _get_git_sha(repo_path: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo_path), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
        return out.strip()
    except Exception:
        return "unknown"


def _ensure_new_oss_repos() -> list[tuple[str, Path]]:
    EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    ready: list[tuple[str, Path]] = []
    for label, url, folder in NEW_OSS_CANDIDATES:
        dest = EXTERNAL_DIR / folder
        if not dest.exists():
            print(f"[bench] Shallow-cloning {label} (zero-execution, symlinks=false, hooks disabled)...", flush=True)
            proc = subprocess.run(
                [
                    "git",
                    "clone",
                    "--depth",
                    "1",
                    "-c",
                    "core.symlinks=false",
                    "-c",
                    "core.hooksPath=/dev/null",
                    url,
                    str(dest),
                ],
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
            if proc.returncode != 0:
                print(f"[bench] Skipping {label} (clone failed: {proc.stderr.strip()[:120]})", flush=True)
                continue
        if dest.exists():
            ready.append((label, dest))
    return ready


def _peak_rss_mb() -> float:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        h = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            return round(pmc.PeakWorkingSetSize / (1024 * 1024), 2)
    return 0.0


def main() -> int:
    all_repos = list(EXISTING_REPOS) + _ensure_new_oss_repos()
    repo_results: dict[str, Any] = {}

    with tempfile.TemporaryDirectory(prefix="repodna_v010_bench_cache_") as cdir:
        cache = PersistentPerformanceCache(cache_dir=Path(cdir))

        for label, rpath in all_repos:
            if not rpath.exists():
                continue
            print(f"[bench] Analyzing {label}...", flush=True)
            sha = _get_git_sha(rpath)

            t0 = time.perf_counter()
            analysis = run_repository_analysis(
                ScanRequest(source_type=SourceType.LOCAL, target=str(rpath), use_cache=True),
                cache=cache,
            )
            core_ms = round((time.perf_counter() - t0) * 1000, 2)

            # Cold quality run (populates quality WAL cache)
            t1 = time.perf_counter()
            q_cold = QualityIntelligenceEngine.analyze(
                root_path=rpath, analysis=analysis, use_cache=True, cache=cache
            )
            q_cold_ms = round((time.perf_counter() - t1) * 1000, 2)

            # Warm quality run (cache hit)
            t2 = time.perf_counter()
            q_warm = QualityIntelligenceEngine.analyze(
                root_path=rpath, analysis=analysis, use_cache=True, cache=cache
            )
            q_warm_ms = round((time.perf_counter() - t2) * 1000, 2)

            repo_results[label] = {
                "git_sha": sha,
                "files": analysis.total_files,
                "loc": analysis.total_lines_code,
                "core_analysis_ms": core_ms,
                "quality_cold_ms": q_cold_ms,
                "quality_warm_ms": q_warm_ms,
                "quality_warm_cache_hit": q_warm.cache_hit,
                "phase_durations_ms": q_cold.phase_durations_ms,
                "supported_files": q_cold.supported_files_count,
                "unsupported_files": q_cold.unsupported_files_count,
                "syntax_error_files": q_cold.syntax_error_files_count,
                "complexity_symbols": len(q_cold.complexity_metrics),
                "clone_groups": q_cold.duplicates.total_clone_groups,
                "duplicates_incomplete": q_cold.duplicates.incomplete_coverage,
                "unused_candidates": len(q_cold.unused_candidates),
                "security_signals": len(q_cold.security_signals),
                "test_files_detected": q_cold.test_mapping.total_test_files,
                "test_ecosystems": q_cold.test_mapping.ecosystems_detected,
                "active_findings": len(q_cold.findings),
                "debt_index": q_cold.technical_debt.total_debt_index,
            }

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "peak_rss_mb": _peak_rss_mb(),
        "repositories_benchmarked": len(repo_results),
        "repositories": repo_results,
    }
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[bench] Wrote {len(repo_results)} repository benchmarks to {RESULTS_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
