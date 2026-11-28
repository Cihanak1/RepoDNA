"""Reproducible Performance Profiling Harness for RepoDNA v0.8.0 Performance Engine.

Measures phase-by-phase wall-clock time, CPU time, peak RSS, AST parsing,
import resolution, graph/SCC/cycle construction, deep symbol extraction,
cross-reference resolution, search latency (P50/P95), and JSON serialization
across real-world repositories without executing untrusted repository code.
"""

from __future__ import annotations

import argparse
import cProfile
import ctypes
import io
import json
import os
import platform
import pstats
import statistics
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from repodna import __version__
from repodna.brain.indexer import SymbolIndexer
from repodna.brain.retrieval import SmartRetrievalEngine
from repodna.core.analyzer import run_repository_analysis
from repodna.schemas.models import ScanLimits, ScanRequest, SourceType


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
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


def get_rss_mb() -> tuple[float, float]:
    """Return (current_rss_mb, peak_rss_mb)."""
    if sys.platform == "win32":
        try:
            ctypes.windll.kernel32.OpenProcess.restype = wintypes.HANDLE
            ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            counters = _PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
            handle = ctypes.windll.kernel32.OpenProcess(0x0410, False, os.getpid())
            if handle:
                try:
                    if ctypes.windll.psapi.GetProcessMemoryInfo(
                        handle, ctypes.byref(counters), counters.cb
                    ):
                        return (
                            counters.WorkingSetSize / (1024.0 * 1024.0),
                            counters.PeakWorkingSetSize / (1024.0 * 1024.0),
                        )
                finally:
                    ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            pass
    else:
        try:
            import resource

            usage = resource.getrusage(resource.RUSAGE_SELF)
            divisor = 1024.0 * 1024.0 if sys.platform == "darwin" else 1024.0
            peak = usage.ru_maxrss / divisor
            return (peak, peak)
        except Exception:
            pass
    return (0.0, 0.0)


def resolve_git_sha(repo_path: Path) -> str:
    try:
        res = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(repo_path), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except Exception:
        pass
    return "UNKNOWN"


DEFAULT_REPOS: list[dict[str, Any]] = [
    {
        "name": "RepoDNA",
        "path": ".",
        "license": "MIT",
        "language": "Python/TypeScript",
        "queries": [
            "symbol indexer cross reference resolution",
            "tarjan scc cycle finder",
            "architecture guardian pull request",
            "historical snapshot cache",
            "refactoring advisor coupling",
        ],
    },
    {
        "name": "psf/requests",
        "path": "benchmarks/fixtures/external/requests",
        "license": "Apache-2.0",
        "language": "Python",
        "queries": [
            "session send request adapter",
            "cookie jar auth digest",
            "prepared request url encode",
            "status codes exceptions",
            "http proxy poolmanager",
        ],
    },
    {
        "name": "pallets/flask",
        "path": "benchmarks/fixtures/external/flask",
        "license": "BSD-3-Clause",
        "language": "Python",
        "queries": [
            "flask app route blueprint",
            "request context session interface",
            "json provider serializer",
            "template render jinja",
            "cli command runner",
        ],
    },
    {
        "name": "colinhacks/zod",
        "path": "benchmarks/fixtures/external/zod",
        "license": "MIT",
        "language": "TypeScript",
        "queries": [
            "zod object schema parse",
            "safeParse error issue format",
            "string email url validation",
            "discriminated union transform",
            "coerce date number boolean",
        ],
    },
    {
        "name": "expressjs/express",
        "path": "benchmarks/fixtures/external/express",
        "license": "MIT",
        "language": "JavaScript",
        "queries": [
            "application listen router middleware",
            "response send json status",
            "request query params header",
            "static view engine render",
            "error handler next",
        ],
    },
    {
        "name": "go-chi/chi",
        "path": "benchmarks/fixtures/external/chi",
        "license": "MIT",
        "language": "Go",
        "queries": [
            "mux router middleware chain",
            "route context url param",
            "radix tree match",
            "throttle compress recoverer",
            "subrouter mount group",
        ],
    },
    {
        "name": "BurntSushi/ripgrep",
        "path": "benchmarks/fixtures/external/ripgrep",
        "license": "MIT/Unlicense",
        "language": "Rust",
        "queries": [
            "searcher regex matcher line",
            "ignore walk parallel gitignore",
            "printer json summary color",
            "cli args flags config",
            "grep core binary detection",
        ],
    },
]


def profile_single_repo(
    repo_spec: dict[str, Any],
    repo_root: Path,
    capture_cprofile: bool = False,
) -> dict[str, Any]:
    target_path = (repo_root / repo_spec["path"]).resolve()
    if not target_path.exists():
        return {"name": repo_spec["name"], "status": "missing", "path": str(target_path)}

    sha = resolve_git_sha(target_path)
    rss_before, _ = get_rss_mb()

    # 1. Core Static Analysis
    t0 = time.perf_counter()
    c0 = time.process_time()
    req = ScanRequest(
        source_type=SourceType.LOCAL,
        target=str(target_path),
        limits=ScanLimits(
            max_files=5000,
            max_file_size_bytes=2 * 1024 * 1024,
            timeout_seconds=300.0,
        ),
    )
    analysis = run_repository_analysis(req)
    t_scan = time.perf_counter() - t0
    c_scan = time.process_time() - c0

    # 2. Symbol Indexing (split extraction vs cross-reference resolution)
    indexer = SymbolIndexer(root_path=target_path, revision=sha, analysis=analysis)
    profiler: cProfile.Profile | None = cProfile.Profile() if capture_cprofile else None

    t1 = time.perf_counter()
    c1 = time.process_time()
    if profiler:
        profiler.enable()
    indexer._index_from_analysis(analysis)
    t_extract = time.perf_counter() - t1
    c_extract = time.process_time() - c1

    t2 = time.perf_counter()
    c2 = time.process_time()
    indexer._resolve_cross_references()
    if profiler:
        profiler.disable()
    t_resolve = time.perf_counter() - t2
    c_resolve = time.process_time() - c2

    # 3. Smart Retrieval Init + Search Latency
    t3 = time.perf_counter()
    retrieval = SmartRetrievalEngine(indexer=indexer, analysis=analysis)
    t_retrieval_init = time.perf_counter() - t3

    search_latencies_ms: list[float] = []
    for q in repo_spec["queries"]:
        qs = time.perf_counter()
        retrieval.search(q, limit=10)
        search_latencies_ms.append((time.perf_counter() - qs) * 1000.0)
    search_latencies_ms.sort()
    p50_ms = statistics.median(search_latencies_ms) if search_latencies_ms else 0.0
    p95_ms = search_latencies_ms[-1] if search_latencies_ms else 0.0

    # 4. JSON Serialization
    t4 = time.perf_counter()
    payload = analysis.model_dump_json()
    t_serialize = time.perf_counter() - t4

    rss_after, peak_rss = get_rss_mb()

    total_refs = len(indexer._raw_references)
    verified_refs = sum(1 for r in indexer._raw_references if r.is_verified)
    candidate_refs = sum(
        1 for r in indexer._raw_references if r.resolution_status.value == "candidate"
    )
    unresolved_refs = sum(
        1 for r in indexer._raw_references if r.resolution_status.value == "unresolved"
    )

    top_functions: list[str] = []
    if profiler:
        sio = io.StringIO()
        ps = pstats.Stats(profiler, stream=sio).sort_stats("cumulative")
        ps.print_stats(20)
        top_functions = sio.getvalue().splitlines()

    return {
        "name": repo_spec["name"],
        "license": repo_spec["license"],
        "language": repo_spec["language"],
        "commit_sha": sha,
        "status": "ok",
        "scale": {
            "total_files": analysis.total_files,
            "total_loc": analysis.total_lines_code,
            "graph_nodes": analysis.graph_metrics.total_nodes,
            "graph_edges": analysis.graph_metrics.total_edges,
            "scc_count": analysis.graph_metrics.scc_count,
            "cycle_count": analysis.graph_metrics.cycle_count,
            "ast_loc_coverage_pct": analysis.transparency.ast_loc_coverage_pct,
            "indexed_symbols": len(indexer._symbols_by_id),
            "total_references": total_refs,
            "verified_references": verified_refs,
            "candidate_references": candidate_refs,
            "unresolved_references": unresolved_refs,
            "json_bytes": len(payload.encode("utf-8")),
        },
        "timings_sec": {
            "core_scan_wall": round(t_scan, 4),
            "core_scan_cpu": round(c_scan, 4),
            "symbol_extract_wall": round(t_extract, 4),
            "symbol_extract_cpu": round(c_extract, 4),
            "reference_resolve_wall": round(t_resolve, 4),
            "reference_resolve_cpu": round(c_resolve, 4),
            "brain_index_total_wall": round(t_extract + t_resolve, 4),
            "end_to_end_wall": round(t_scan + t_extract + t_resolve, 4),
            "retrieval_init_wall": round(t_retrieval_init, 4),
            "json_serialize_wall": round(t_serialize, 4),
        },
        "search_latency_ms": {
            "p50": round(p50_ms, 2),
            "p95": round(p95_ms, 2),
        },
        "memory_mb": {
            "rss_before": round(rss_before, 2),
            "rss_after": round(rss_after, 2),
            "peak_rss": round(peak_rss, 2),
        },
        "cprofile_top": top_functions,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="RepoDNA Performance Engine Profiler")
    parser.add_argument(
        "--repos",
        nargs="*",
        default=None,
        help="Subset of repo names to profile (default: all 7).",
    )
    parser.add_argument(
        "--cprofile",
        action="store_true",
        help="Capture cProfile top-20 cumulative hotspots for each repo.",
    )
    parser.add_argument(
        "--output",
        default="benchmarks/results/baseline_profile.json",
        help="Output JSON file path.",
    )
    args = parser.parse_args()

    repo_root = Path.cwd().resolve()
    selected = DEFAULT_REPOS
    if args.repos:
        wanted = {r.lower() for r in args.repos}
        selected = [r for r in DEFAULT_REPOS if r["name"].lower() in wanted or r["name"].split("/")[-1].lower() in wanted]

    results: list[dict[str, Any]] = []
    for spec in selected:
        print(f"Profiling {spec['name']}...", flush=True)
        res = profile_single_repo(spec, repo_root, capture_cprofile=args.cprofile)
        results.append(res)
        if res.get("status") == "ok":
            tm = res["timings_sec"]
            sc = res["scale"]
            print(
                f"  -> {sc['total_files']} files, {sc['total_loc']} LOC, "
                f"{sc['indexed_symbols']} syms, {sc['total_references']} refs | "
                f"scan={tm['core_scan_wall']:.3f}s, extract={tm['symbol_extract_wall']:.3f}s, "
                f"resolve={tm['reference_resolve_wall']:.3f}s, total={tm['end_to_end_wall']:.3f}s, "
                f"peak_rss={res['memory_mb']['peak_rss']:.1f}MB",
                flush=True,
            )

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "repodna_version": __version__,
        "platform": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "repositories": results,
    }

    out_path = repo_root / args.output
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved profiling report to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
