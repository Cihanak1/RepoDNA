"""Reproducible 7-Repository Scenario A-K Benchmark Suite for RepoDNA v0.8.0.

Measures real, unmocked performance across 7 real repositories:
  1. RepoDNA (self)
  2. psf/requests (Python)
  3. pallets/flask (Python)
  4. colinhacks/zod (TypeScript)
  5. expressjs/express (JavaScript)
  6. go-chi/chi (Go)
  7. BurntSushi/ripgrep (Rust)

Scenarios covered:
  A: Cold Full Analysis (Core + Brain E2E, --mode full --no-cache)
  B: Warm Unchanged Core Re-scan (--mode auto, populated SQLite WAL cache)
  C: Warm Unchanged Core + Brain E2E Re-scan (Layer-1B + Layer-2 cache)
  D: Single Leaf-File Edit (Incremental + Equivalence check vs clean full)
  E: Public Exported Symbol Edit (Incremental Closure + Equivalence check)
  F: Add New Module (Incremental + Equivalence check)
  G: Delete Module (Incremental + Equivalence check)
  H: Rename Module (Incremental + Equivalence check)
  I: Resolver Config / Branch Switch (Conservative fallback + Equivalence check)
  J: Corrupted Cache DB Recovery (Automatic self-healing + Equivalence check)
  K: Parallel Worker Scaling Comparison (workers = 1, 2, 4, auto)

All mutation scenarios (D-J) operate on isolated temporary directory copies
and NEVER mutate the repository fixtures or working tree.
"""

from __future__ import annotations

import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from repodna.brain.indexer import SymbolIndexer  # noqa: E402
from repodna.core.analyzer import run_repository_analysis  # noqa: E402
from repodna.performance.cache import PersistentPerformanceCache  # noqa: E402
from repodna.performance.parallel import get_current_peak_memory_mb  # noqa: E402
from repodna.schemas.models import AnalysisResult, ScanRequest, SourceType  # noqa: E402

REPOS: list[tuple[str, Path, str]] = [
    ("RepoDNA", ROOT, "python"),
    ("psf/requests", ROOT / "benchmarks" / "fixtures" / "external" / "requests", "python"),
    ("pallets/flask", ROOT / "benchmarks" / "fixtures" / "external" / "flask", "python"),
    ("colinhacks/zod", ROOT / "benchmarks" / "fixtures" / "external" / "zod", "typescript"),
    ("expressjs/express", ROOT / "benchmarks" / "fixtures" / "external" / "express", "javascript"),
    ("go-chi/chi", ROOT / "benchmarks" / "fixtures" / "external" / "chi", "go"),
    ("BurntSushi/ripgrep", ROOT / "benchmarks" / "fixtures" / "external" / "ripgrep", "rust"),
]

EXT_BY_LANG = {
    "python": ".py",
    "typescript": ".ts",
    "javascript": ".js",
    "go": ".go",
    "rust": ".rs",
}

CONFIG_BY_LANG = {
    "python": "pyproject.toml",
    "typescript": "tsconfig.json",
    "javascript": "package.json",
    "go": "go.mod",
    "rust": "Cargo.toml",
}


def _git_head(repo_path: Path) -> str:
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


def _stats(samples_ms: list[float]) -> dict[str, float]:
    ordered = sorted(samples_ms)
    n = len(ordered)
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    return {
        "iterations": n,
        "median_ms": round(statistics.median(ordered), 2),
        "min_ms": round(ordered[0], 2),
        "max_ms": round(ordered[-1], 2),
        "p95_ms": round(ordered[p95_idx], 2),
    }


def _canonical_summary(res: AnalysisResult) -> dict[str, Any]:
    return {
        "total_files": res.total_files,
        "total_lines_code": res.total_lines_code,
        "edges": sorted((e.source, e.target, e.in_cycle) for e in res.edges),
        "cycles": sorted((tuple(sorted(c.nodes)), c.length) for c in res.cycles),
        "overall_score": res.health_report.overall_score,
        "grade": res.health_report.grade,
        "findings": sorted(
            (f.rule_id, f.score_deduction, tuple(sorted(f.affected_files)))
            for f in res.health_report.findings
        ),
    }


def _run_core_and_brain(
    repo_path: Path,
    *,
    mode: str,
    use_cache: bool,
    workers: int | None = None,
) -> tuple[AnalysisResult, float, float, int, int]:
    t0 = time.perf_counter()
    res = run_repository_analysis(
        ScanRequest(
            source_type=SourceType.LOCAL,
            target=str(repo_path),
            analysis_mode=mode,  # type: ignore[arg-type]
            use_cache=use_cache,
            workers=workers,
        )
    )
    t1 = time.perf_counter()
    indexer = SymbolIndexer(repo_path, analysis=res, use_cache=use_cache)
    indexer.index_all()
    t2 = time.perf_counter()
    return (
        res,
        (t1 - t0) * 1000.0,
        (t2 - t1) * 1000.0,
        len(indexer._symbols_by_id),
        len(indexer._raw_references),
    )


def _copy_isolated_repo(src: Path, dst: Path) -> None:
    def _ignore(directory: str, names: list[str]) -> set[str]:
        skip = {".git", "node_modules", ".venv", "__pycache__", "dist", "target", ".pytest_cache", "benchmarks"}
        return {n for n in names if n in skip}

    shutil.copytree(src, dst, ignore=_ignore, symlinks=False, ignore_dangling_symlinks=True)


def _pick_leaf_and_hub(res: AnalysisResult, lang_ext: str) -> tuple[str | None, str | None]:
    matching = [f for f in res.files if f.id.endswith(lang_ext) and not f.id.endswith("__init__.py")]
    if not matching:
        matching = [f for f in res.files if f.id.endswith(lang_ext)]
    if not matching:
        return None, None
    leaves = sorted(matching, key=lambda f: (f.fan_in, f.lines_code, f.id))
    hubs = sorted(matching, key=lambda f: (-f.fan_in, -f.fan_out, f.id))
    return leaves[0].id, hubs[0].id


def _append_comment(path: Path, lang: str, tag: str) -> None:
    prefix = "#" if lang == "python" else "//"
    txt = path.read_text(encoding="utf-8", errors="ignore")
    path.write_text(txt + f"\n{prefix} benchmark-edit-{tag}\n", encoding="utf-8")


def _append_exported_symbol(path: Path, lang: str, tag: str) -> None:
    txt = path.read_text(encoding="utf-8", errors="ignore")
    if lang == "python":
        snippet = f"\ndef repodna_bench_export_{tag}() -> int:\n    return 1\n"
    elif lang == "typescript":
        snippet = f"\nexport function repodnaBenchExport_{tag}(): number {{ return 1; }}\n"
    elif lang == "javascript":
        snippet = f"\nfunction repodnaBenchExport_{tag}() {{ return 1; }}\n"
    elif lang == "go":
        snippet = f"\nfunc RepodnaBenchExport_{tag}() int {{ return 1 }}\n"
    else:
        snippet = f"\npub fn repodna_bench_export_{tag}() -> i32 {{ 1 }}\n"
    path.write_text(txt + snippet, encoding="utf-8")


def _benchmark_repo(
    name: str,
    repo_path: Path,
    lang: str,
    baseline_entry: dict[str, Any] | None,
) -> dict[str, Any]:
    print(f"\n=== Benchmarking {name} ({lang}) ===", flush=True)
    record: dict[str, Any] = {
        "repo": name,
        "language": lang,
        "git_head": _git_head(repo_path),
    }

    with tempfile.TemporaryDirectory(prefix="repodna_bench_cache_") as cache_tmp:
        os.environ["REPODNA_CACHE_DIR"] = cache_tmp

        # Scenario A: Cold Full Analysis (--mode full --no-cache), 3 iterations
        cold_core_ms: list[float] = []
        cold_brain_ms: list[float] = []
        cold_e2e_ms: list[float] = []
        last_res: AnalysisResult | None = None
        sym_count = 0
        ref_count = 0
        for _ in range(3):
            res, core_ms, brain_ms, sym_count, ref_count = _run_core_and_brain(
                repo_path, mode="full", use_cache=False
            )
            cold_core_ms.append(core_ms)
            cold_brain_ms.append(brain_ms)
            cold_e2e_ms.append(core_ms + brain_ms)
            last_res = res

        assert last_res is not None
        record["files"] = last_res.total_files
        record["lines_code"] = last_res.total_lines_code
        record["edges"] = last_res.graph_metrics.total_edges
        record["symbols"] = sym_count
        record["references"] = ref_count

        record["scenario_A_cold_full"] = {
            "core": _stats(cold_core_ms),
            "brain": _stats(cold_brain_ms),
            "e2e": _stats(cold_e2e_ms),
            "peak_memory_mb": round(get_current_peak_memory_mb(), 2),
        }

        # Populate cache once (cold write)
        _run_core_and_brain(repo_path, mode="auto", use_cache=True)

        # Scenario B: Warm Unchanged Core Re-scan (5 iterations)
        warm_core_ms: list[float] = []
        warm_mode = ""
        for _ in range(5):
            t0 = time.perf_counter()
            wres = run_repository_analysis(
                ScanRequest(
                    source_type=SourceType.LOCAL,
                    target=str(repo_path),
                    analysis_mode="auto",
                    use_cache=True,
                )
            )
            warm_core_ms.append((time.perf_counter() - t0) * 1000.0)
            warm_mode = wres.performance.analysis_mode_executed if wres.performance else ""

        # Scenario C: Warm Unchanged Core + Brain E2E (5 iterations)
        warm_e2e_core_ms: list[float] = []
        warm_e2e_brain_ms: list[float] = []
        warm_e2e_total_ms: list[float] = []
        for _ in range(5):
            _, c_ms, b_ms, _, _ = _run_core_and_brain(repo_path, mode="auto", use_cache=True)
            warm_e2e_core_ms.append(c_ms)
            warm_e2e_brain_ms.append(b_ms)
            warm_e2e_total_ms.append(c_ms + b_ms)

        cache_stats = PersistentPerformanceCache(cache_tmp).get_stats()
        record["scenario_B_warm_core"] = {
            "mode_executed": warm_mode,
            **_stats(warm_core_ms),
            "speedup_vs_cold_core": round(
                record["scenario_A_cold_full"]["core"]["median_ms"] / max(0.01, statistics.median(warm_core_ms)),
                2,
            ),
            "cache_size_bytes": cache_stats.total_size_bytes,
        }
        record["scenario_C_warm_e2e"] = {
            "core": _stats(warm_e2e_core_ms),
            "brain": _stats(warm_e2e_brain_ms),
            "e2e": _stats(warm_e2e_total_ms),
            "speedup_vs_cold_e2e": round(
                record["scenario_A_cold_full"]["e2e"]["median_ms"]
                / max(0.01, statistics.median(warm_e2e_total_ms)),
                2,
            ),
        }

        if baseline_entry:
            timings = baseline_entry.get("timings_sec", {})
            base_core_ms = float(timings.get("core_scan_wall", 0.0)) * 1000.0
            base_e2e_ms = float(timings.get("end_to_end_wall", 0.0)) * 1000.0
            record["vs_v07_baseline"] = {
                "baseline_core_ms": round(base_core_ms, 2),
                "baseline_e2e_ms": round(base_e2e_ms, 2),
                "cold_e2e_speedup": round(
                    base_e2e_ms / max(0.01, record["scenario_A_cold_full"]["e2e"]["median_ms"]), 2
                )
                if base_e2e_ms > 0
                else None,
                "warm_e2e_speedup": round(
                    base_e2e_ms / max(0.01, record["scenario_C_warm_e2e"]["e2e"]["median_ms"]), 2
                )
                if base_e2e_ms > 0
                else None,
                "warm_core_speedup": round(
                    base_core_ms / max(0.01, record["scenario_B_warm_core"]["median_ms"]), 2
                )
                if base_core_ms > 0
                else None,
            }

    # Scenarios D-J on an isolated temporary copy (never mutates real fixture!)
    with tempfile.TemporaryDirectory(prefix="repodna_bench_mut_") as mut_root_str:
        mut_root = Path(mut_root_str)
        work_repo = mut_root / "repo"
        mut_cache = mut_root / "cache"
        os.environ["REPODNA_CACHE_DIR"] = str(mut_cache)
        _copy_isolated_repo(repo_path, work_repo)

        base_res = run_repository_analysis(
            ScanRequest(source_type=SourceType.LOCAL, target=str(work_repo), analysis_mode="auto", use_cache=True)
        )
        ext = EXT_BY_LANG[lang]
        leaf_id, hub_id = _pick_leaf_and_hub(base_res, ext)

        def _measure_mutation(label: str) -> dict[str, Any]:
            t0 = time.perf_counter()
            inc_r = run_repository_analysis(
                ScanRequest(source_type=SourceType.LOCAL, target=str(work_repo), analysis_mode="auto", use_cache=True)
            )
            inc_ms = (time.perf_counter() - t0) * 1000.0

            t1 = time.perf_counter()
            full_r = run_repository_analysis(
                ScanRequest(source_type=SourceType.LOCAL, target=str(work_repo), analysis_mode="full", use_cache=False)
            )
            full_ms = (time.perf_counter() - t1) * 1000.0

            equivalent = _canonical_summary(inc_r) == _canonical_summary(full_r)
            perf = inc_r.performance
            return {
                "scenario": label,
                "mode_executed": perf.analysis_mode_executed if perf else "unknown",
                "cache_status": perf.cache_status if perf else "unknown",
                "fallback_reason": perf.fallback_reason if perf else None,
                "reused_files": perf.reused_files if perf else 0,
                "reparsed_files": perf.reparsed_files if perf else 0,
                "incremental_ms": round(inc_ms, 2),
                "clean_full_ms": round(full_ms, 2),
                "speedup_vs_full": round(full_ms / max(0.01, inc_ms), 2),
                "equivalent_to_full": equivalent,
            }

        # D: Single leaf edit
        if leaf_id:
            _append_comment(work_repo / leaf_id, lang, "leaf")
        record["scenario_D_single_leaf_edit"] = _measure_mutation("single_leaf_edit")

        # E: Public exported symbol edit on hub
        if hub_id:
            _append_exported_symbol(work_repo / hub_id, lang, "hub")
        record["scenario_E_public_symbol_edit"] = _measure_mutation("public_symbol_edit")

        # F: Add new module
        added_rel = f"repodna_bench_added_module{ext}"
        added_path = work_repo / added_rel
        added_path.write_text("", encoding="utf-8")
        _append_exported_symbol(added_path, lang, "added")
        record["scenario_F_add_module"] = _measure_mutation("add_module")

        # H: Rename added module
        renamed_path = work_repo / f"repodna_bench_renamed_module{ext}"
        added_path.rename(renamed_path)
        record["scenario_H_rename_module"] = _measure_mutation("rename_module")

        # G: Delete renamed module
        renamed_path.unlink()
        record["scenario_G_delete_module"] = _measure_mutation("delete_module")

        # I: Resolver config change -> conservative full fallback
        cfg_name = CONFIG_BY_LANG[lang]
        cfg_path = work_repo / cfg_name
        existing_cfg = cfg_path.read_text(encoding="utf-8", errors="ignore") if cfg_path.exists() else ""
        if cfg_name.endswith(".json"):
            cfg_path.write_text(existing_cfg + "\n", encoding="utf-8")
        else:
            cfg_path.write_text(existing_cfg + "\n# repodna-config-change\n", encoding="utf-8")
        record["scenario_I_resolver_config_switch"] = _measure_mutation("resolver_config_switch")

        # J: Corrupted SQLite DB recovery
        db_path = PersistentPerformanceCache(mut_cache).db_path
        db_path.write_bytes(b"CORRUPTED_SQLITE_BENCHMARK_HEADER" * 64)
        record["scenario_J_corruption_recovery"] = _measure_mutation("corruption_recovery")

    print(
        f"  {name}: files={record['files']} cold_e2e={record['scenario_A_cold_full']['e2e']['median_ms']}ms "
        f"warm_core={record['scenario_B_warm_core']['median_ms']}ms "
        f"warm_e2e={record['scenario_C_warm_e2e']['e2e']['median_ms']}ms "
        f"inc_leaf={record['scenario_D_single_leaf_edit']['incremental_ms']}ms "
        f"(equiv={all(record[k]['equivalent_to_full'] for k in ['scenario_D_single_leaf_edit','scenario_E_public_symbol_edit','scenario_F_add_module','scenario_G_delete_module','scenario_H_rename_module','scenario_I_resolver_config_switch','scenario_J_corruption_recovery'])})",
        flush=True,
    )
    return record


def _benchmark_worker_scaling() -> dict[str, Any]:
    print("\n=== Scenario K: Parallel Worker Scaling ===", flush=True)
    targets = [
        ("colinhacks/zod", ROOT / "benchmarks" / "fixtures" / "external" / "zod"),
        ("RepoDNA", ROOT),
    ]
    scaling: dict[str, Any] = {}
    for name, repo_path in targets:
        if not repo_path.exists():
            continue
        rows: list[dict[str, Any]] = []
        for w in [1, 2, 4, None]:
            samples: list[float] = []
            mode_used = ""
            workers_used = 1
            for _ in range(3):
                t0 = time.perf_counter()
                res = run_repository_analysis(
                    ScanRequest(
                        source_type=SourceType.LOCAL,
                        target=str(repo_path),
                        analysis_mode="full",
                        use_cache=False,
                        workers=w,
                    )
                )
                samples.append((time.perf_counter() - t0) * 1000.0)
                if res.performance:
                    mode_used = res.performance.parallel_mode
                    workers_used = res.performance.workers_used
            rows.append(
                {
                    "workers_requested": "auto" if w is None else w,
                    "workers_used": workers_used,
                    "parallel_mode": mode_used,
                    **_stats(samples),
                }
            )
        scaling[name] = rows
        print(f"  {name}: " + ", ".join(f"w={r['workers_requested']}:{r['median_ms']}ms" for r in rows), flush=True)
    return scaling


def main() -> int:
    baseline_path = ROOT / "benchmarks" / "results" / "baseline_profile.json"
    baseline_by_repo: dict[str, dict[str, Any]] = {}
    if baseline_path.exists():
        raw_base = json.loads(baseline_path.read_text(encoding="utf-8"))
        for item in raw_base.get("repositories", []):
            baseline_by_repo[item["name"]] = item

    repo_results: list[dict[str, Any]] = []
    for name, path, lang in REPOS:
        if not path.exists():
            print(f"WARNING: Fixture missing for {name}: {path}", flush=True)
            continue
        # Match baseline key (e.g., "RepoDNA", "requests", "flask", "zod", "express", "chi", "ripgrep")
        short_key = name.split("/")[-1]
        base_entry = baseline_by_repo.get(name) or baseline_by_repo.get(short_key)
        repo_results.append(_benchmark_repo(name, path, lang, base_entry))

    worker_scaling = _benchmark_worker_scaling()

    output = {
        "benchmark_version": "0.8.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "machine": platform.machine(),
        },
        "repositories": repo_results,
        "scenario_K_worker_scaling": worker_scaling,
        "all_equivalence_checks_passed": all(
            r[k]["equivalent_to_full"]
            for r in repo_results
            for k in [
                "scenario_D_single_leaf_edit",
                "scenario_E_public_symbol_edit",
                "scenario_F_add_module",
                "scenario_G_delete_module",
                "scenario_H_rename_module",
                "scenario_I_resolver_config_switch",
                "scenario_J_corruption_recovery",
            ]
        ),
    }

    out_path = ROOT / "benchmarks" / "results" / "v08_performance_benchmarks.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"\nSaved verified benchmark results to {out_path}")
    print(f"All equivalence checks passed: {output['all_equivalence_checks_passed']}")
    return 0 if output["all_equivalence_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
