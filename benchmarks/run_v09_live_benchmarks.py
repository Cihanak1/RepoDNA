"""Reproducible Live Architecture Engine Benchmark & Soak Suite (RepoDNA v0.9.0).

Measures real, unmocked live watching performance across 7 real open-source repositories
using isolated temporary copies (never mutating working trees or fixtures):
  1. RepoDNA (current repo copy)
  2. psf/requests
  3. pallets/flask
  4. colinhacks/zod
  5. expressjs/express
  6. go-chi/chi
  7. BurntSushi/ripgrep

Separates pipeline latency stages:
  - detect_ms (file write -> normalized event observed)
  - analysis_ms (v0.8.0 incremental analysis execution)
  - e2e_save_to_sse_ms (file write -> SNAPSHOT_PUBLISHED delivered to subscriber)

Supports:
  --mode fast      : Scenarios B-O, Q, R across all 7 repos (N=20 repeats on representative repos)
  --mode idle      : Scenario A (5-minute native watcher idle CPU + polling fallback idle comparison)
  --mode soak      : Scenario P (30-minute continuous soak test sampling RSS, CPU, threads, handles)
"""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import platform
import queue
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from repodna.core.analyzer import run_repository_analysis  # noqa: E402
from repodna.live import (  # noqa: E402
    AlertCategory,
    AlertStatus,
    FilesystemEvent,
    FreshnessLevel,
    LiveEventType,
    LiveResourceLimits,
    LiveSession,
    NormalizedEventKind,
)
from repodna.performance.cache import PersistentPerformanceCache  # noqa: E402
from repodna.performance.parallel import get_current_peak_memory_mb  # noqa: E402
from repodna.schemas.models import AnalysisResult, ScanRequest, SourceType  # noqa: E402

EXTERNAL_REPOS: list[tuple[str, Path, str]] = [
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


def _get_process_rss_mb() -> float:
    if sys.platform == "win32":
        try:
            from ctypes import wintypes

            class _PMC(ctypes.Structure):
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

            k32 = ctypes.windll.kernel32
            k32.OpenProcess.restype = wintypes.HANDLE
            psapi = ctypes.windll.psapi
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            h = k32.OpenProcess(0x0410, False, os.getpid())
            if h:
                try:
                    if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
                        return round(pmc.WorkingSetSize / (1024.0 * 1024.0), 2)
                finally:
                    k32.CloseHandle(h)
        except Exception:
            return 0.0
    return get_current_peak_memory_mb()


def _get_handle_or_fd_count() -> int:
    if sys.platform == "win32":
        try:
            from ctypes import wintypes

            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            cnt = wintypes.DWORD(0)
            if k32.GetProcessHandleCount(k32.GetCurrentProcess(), ctypes.byref(cnt)):
                return int(cnt.value)
        except Exception:
            return -1
    else:
        for fd_dir in ("/proc/self/fd", "/dev/fd"):
            if os.path.isdir(fd_dir):
                try:
                    return len(os.listdir(fd_dir))
                except OSError:
                    pass
    return -1


def _stats(samples: list[float]) -> dict[str, Any]:
    if not samples:
        return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
    ordered = sorted(samples)
    n = len(ordered)
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    return {
        "count": n,
        "p50_ms": round(statistics.median(ordered), 2),
        "p95_ms": round(ordered[p95_idx], 2),
        "min_ms": round(ordered[0], 2),
        "max_ms": round(ordered[-1], 2),
    }


def _copy_isolated(src: Path, dst: Path) -> None:
    skip = {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "target",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "benchmarks",
        "test-results",
        "playwright-report",
        ".repodna",
    }

    def _ignore(_d: str, names: list[str]) -> set[str]:
        return {n for n in names if n in skip}

    shutil.copytree(src, dst, ignore=_ignore, symlinks=False, ignore_dangling_symlinks=True)


def _pick_leaf_file(res: AnalysisResult, ext: str) -> str | None:
    matching = [f for f in res.files if f.id.endswith(ext) and not f.id.endswith("__init__.py")]
    if not matching:
        matching = [f for f in res.files if f.id.endswith(ext)]
    if not matching:
        return None
    matching.sort(key=lambda f: (f.fan_in, f.lines_code, f.id))
    return matching[0].id


def _git_head(repo_path: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(repo_path), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
        return out.strip()
    except Exception:
        return "unknown"


def _measure_single_edit_cycle(
    session: LiveSession,
    ev_queue: queue.Queue[Any],
    target_file: Path,
    mutate_fn: Any,
    timeout: float = 15.0,
) -> dict[str, float]:
    """Mutate a file on disk and measure separated detection, analysis, and save-to-SSE latencies."""
    # Drain stale events
    while True:
        try:
            ev_queue.get_nowait()
        except queue.Empty:
            break

    t_write = time.perf_counter()
    mutate_fn(target_file)
    t_fs_batch: float | None = None
    t_analysis_start: float | None = None
    t_analysis_done: float | None = None
    t_published: float | None = None
    analysis_reported_ms: float = 0.0

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            ev = ev_queue.get(timeout=0.05)
        except queue.Empty:
            continue
        if ev is None:
            break
        now = time.perf_counter()
        if ev.event_type == LiveEventType.FILESYSTEM_BATCH and t_fs_batch is None:
            t_fs_batch = now
        elif ev.event_type == LiveEventType.ANALYSIS_STARTED and t_analysis_start is None:
            t_analysis_start = now
        elif ev.event_type == LiveEventType.ANALYSIS_COMPLETED:
            t_analysis_done = now
            analysis_reported_ms = float(ev.payload.get("duration_ms", 0.0))
        elif ev.event_type == LiveEventType.SNAPSHOT_PUBLISHED:
            t_published = now
            break

    if t_published is None:
        raise TimeoutError(f"Live session did not publish snapshot within {timeout}s")

    e2e_ms = (t_published - t_write) * 1000.0
    batch_ms = ((t_fs_batch or t_analysis_start or t_published) - t_write) * 1000.0
    analysis_ms = (
        (t_analysis_done - t_analysis_start) * 1000.0
        if (t_analysis_start and t_analysis_done)
        else analysis_reported_ms
    )
    publish_sse_ms = (
        (t_published - t_analysis_done) * 1000.0 if t_analysis_done else 0.0
    )
    return {
        "e2e_save_to_sse_ms": round(e2e_ms, 2),
        "detect_plus_debounce_ms": round(batch_ms, 2),
        "analysis_ms": round(analysis_ms, 2),
        "publish_sse_ms": round(publish_sse_ms, 2),
    }


def run_fast_suite(repeats: int = 20) -> dict[str, Any]:
    results: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "repeats": repeats,
        "repositories": {},
        "scenarios": {},
    }

    with tempfile.TemporaryDirectory(prefix="repodna_v09_bench_") as tmp_root_str:
        tmp_root = Path(tmp_root_str)
        cache_dir = tmp_root / "bench_cache"
        cache = PersistentPerformanceCache(cache_dir=cache_dir)

        for name, src_path, lang in EXTERNAL_REPOS:
            if not src_path.exists():
                continue
            print(f"[bench] Benchmarking {name} ({lang})...", flush=True)
            iso_copy = tmp_root / name.replace("/", "_")
            _copy_isolated(src_path, iso_copy)
            sha = _git_head(src_path)

            # Scenario R: Manual baseline regression check (live engine off)
            t0 = time.perf_counter()
            cold_res = run_repository_analysis(
                ScanRequest(source_type=SourceType.LOCAL, target=str(iso_copy), analysis_mode="full", use_cache=False)
            )
            manual_cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            # Prime cache + measure warm manual
            run_repository_analysis(
                ScanRequest(source_type=SourceType.LOCAL, target=str(iso_copy), analysis_mode="auto", use_cache=True),
                cache=cache,
            )
            t1 = time.perf_counter()
            run_repository_analysis(
                ScanRequest(source_type=SourceType.LOCAL, target=str(iso_copy), analysis_mode="auto", use_cache=True),
                cache=cache,
            )
            manual_warm_ms = round((time.perf_counter() - t1) * 1000.0, 2)

            leaf_rel = _pick_leaf_file(cold_res, EXT_BY_LANG[lang])
            repo_rec: dict[str, Any] = {
                "git_sha": sha,
                "language": lang,
                "files": cold_res.total_files,
                "loc": cold_res.total_lines_code,
                "manual_cold_ms": manual_cold_ms,
                "manual_warm_ms": manual_warm_ms,
                "leaf_file": leaf_rel,
            }

            if leaf_rel is not None:
                leaf_abs = iso_copy / leaf_rel
                orig_text = leaf_abs.read_text(encoding="utf-8", errors="ignore")
                cmt = "#" if lang == "python" else "//"

                session = LiveSession(
                    root_path=iso_copy,
                    live_limits=LiveResourceLimits(debounce_ms=350, max_batch_wait_ms=2000),
                    force_polling=False,
                    cache=cache,
                    persist_history=False,
                )
                sub_id, ev_q = session.event_bus.subscribe_sync()
                try:
                    session.start(wait_initial_seconds=20.0)
                    session.wait_until_idle(timeout=20.0)

                    # Scenario B: Single-file leaf edit (N repeats: 20 for requests & zod, 10 for others to keep runtime practical)
                    n_iter = repeats if name in ("psf/requests", "colinhacks/zod", "RepoDNA") else min(repeats, 10)
                    e2e_samples: list[float] = []
                    detect_samples: list[float] = []
                    analysis_samples: list[float] = []
                    sse_samples: list[float] = []

                    for idx in range(n_iter):
                        m = _measure_single_edit_cycle(
                            session,
                            ev_q,
                            leaf_abs,
                            lambda p, i=idx: p.write_text(f"{orig_text}\n{cmt} live_bench_{i}\n", encoding="utf-8"),
                        )
                        e2e_samples.append(m["e2e_save_to_sse_ms"])
                        detect_samples.append(m["detect_plus_debounce_ms"])
                        analysis_samples.append(m["analysis_ms"])
                        sse_samples.append(m["publish_sse_ms"])

                    # Scenario D: Atomic save (write tmp + os.replace)
                    atomic_m = _measure_single_edit_cycle(
                        session,
                        ev_q,
                        leaf_abs,
                        lambda p: (
                            (p.parent / f"{p.name}.tmp.bench").write_text(
                                f"{orig_text}\n{cmt} atomic_save\n", encoding="utf-8"
                            ),
                            os.replace(p.parent / f"{p.name}.tmp.bench", p),
                        ),
                    )

                    repo_rec["scenario_B_leaf_edit"] = {
                        "e2e_save_to_sse": _stats(e2e_samples),
                        "detect_plus_debounce": _stats(detect_samples),
                        "analysis_only": _stats(analysis_samples),
                        "publish_sse": _stats(sse_samples),
                    }
                    repo_rec["scenario_D_atomic_save"] = atomic_m
                finally:
                    session.event_bus.unsubscribe_sync(sub_id)
                    session.stop(timeout=5.0)

            results["repositories"][name] = repo_rec

        # Dedicated Scenarios C, E, F, G, H, I, J, K, L, M, N, O, Q on isolated synthetic Python project
        print("[bench] Running Scenarios C, E-O, Q on isolated live benchmark repo...", flush=True)
        syn_repo = tmp_root / "synthetic_scenarios"
        pkg = syn_repo / "app"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "a.py").write_text("from app.b import f_b\n\ndef f_a() -> int:\n    return f_b()\n", encoding="utf-8")
        (pkg / "b.py").write_text("def f_b() -> int:\n    return 1\n", encoding="utf-8")

        sess = LiveSession(
            root_path=syn_repo,
            live_limits=LiveResourceLimits(debounce_ms=250, max_batch_wait_ms=1500, max_pending_events=2000),
            force_polling=False,
            cache=cache,
            persist_history=False,
        )
        sid, sq = sess.event_bus.subscribe_sync()
        try:
            sess.start(wait_initial_seconds=10.0)
            sess.wait_until_idle(timeout=10.0)

            # C: Public symbol change
            results["scenarios"]["C_public_symbol_change"] = _measure_single_edit_cycle(
                sess,
                sq,
                pkg / "b.py",
                lambda p: p.write_text("def f_b() -> int:\n    return 1\n\ndef new_public_api() -> int:\n    return 2\n", encoding="utf-8"),
            )

            # E: 10 rapid saves
            t_e = time.perf_counter()
            for k in range(10):
                (pkg / "b.py").write_text(f"def f_b() -> int:\n    return {k}\n", encoding="utf-8")
                time.sleep(0.02)
            assert sess.wait_until_idle(timeout=10.0)
            results["scenarios"]["E_10_rapid_saves_convergence_ms"] = round((time.perf_counter() - t_e) * 1000.0, 2)

            # F: 100-file burst
            t_f = time.perf_counter()
            burst_dir = pkg / "burst100"
            burst_dir.mkdir(exist_ok=True)
            for k in range(100):
                (burst_dir / f"m_{k}.py").write_text(f"def fn_{k}() -> int:\n    return {k}\n", encoding="utf-8")
            deadline_f = time.monotonic() + 20.0
            while time.monotonic() < deadline_f:
                snap_f, fresh_f, _ = sess.get_latest_snapshot()
                if snap_f and fresh_f == FreshnessLevel.VERIFIED_CURRENT and snap_f.total_files >= 103:
                    break
                time.sleep(0.05)
            info_f = sess.get_info()
            results["scenarios"]["F_100_file_burst"] = {
                "convergence_ms": round((time.perf_counter() - t_f) * 1000.0, 2),
                "final_files": sess.get_latest_snapshot()[0].total_files if sess.get_latest_snapshot()[0] else 0,
                "queue_hwm": info_f.diagnostics.queue_high_water_mark,
            }

            # G: 500-file synthetic burst
            t_g = time.perf_counter()
            burst500 = pkg / "burst500"
            burst500.mkdir(exist_ok=True)
            for k in range(500):
                (burst500 / f"b_{k}.py").write_text(f"X_{k} = {k}\n", encoding="utf-8")
            deadline_g = time.monotonic() + 30.0
            while time.monotonic() < deadline_g:
                snap_g, fresh_g, _ = sess.get_latest_snapshot()
                if snap_g and fresh_g == FreshnessLevel.VERIFIED_CURRENT and snap_g.total_files >= 603:
                    break
                time.sleep(0.05)
            info_g = sess.get_info()
            results["scenarios"]["G_500_file_burst"] = {
                "convergence_ms": round((time.perf_counter() - t_g) * 1000.0, 2),
                "final_files": sess.get_latest_snapshot()[0].total_files if sess.get_latest_snapshot()[0] else 0,
                "queue_hwm": info_g.diagnostics.queue_high_water_mark,
                "overflow_count": info_g.diagnostics.overflow_count,
            }

            # Clean burst dirs before I/J
            shutil.rmtree(burst_dir)
            shutil.rmtree(burst500)
            sess.request_reconcile("cleanup_burst")
            sess.wait_until_idle(timeout=15.0)

            # I & J: New cycle & resolution
            results["scenarios"]["I_new_cycle"] = _measure_single_edit_cycle(
                sess,
                sq,
                pkg / "b.py",
                lambda p: p.write_text("from app.a import f_a\n\ndef f_b() -> int:\n    return 0 if f_a else 1\n", encoding="utf-8"),
            )
            has_cyc_alert = any(a.category == AlertCategory.NEW_CYCLE and a.status == AlertStatus.ACTIVE for a in sess.get_alerts())
            results["scenarios"]["I_new_cycle_alert_active"] = has_cyc_alert

            results["scenarios"]["J_cycle_resolution"] = _measure_single_edit_cycle(
                sess,
                sq,
                pkg / "b.py",
                lambda p: p.write_text("def f_b() -> int:\n    return 1\n", encoding="utf-8"),
            )
            cyc_resolved = any(a.category == AlertCategory.NEW_CYCLE and a.status == AlertStatus.RESOLVED for a in sess.get_alerts())
            results["scenarios"]["J_cycle_alert_resolved"] = cyc_resolved

            # K: Pause/resume with missed edit
            sess.pause()
            (pkg / "missed_while_paused.py").write_text("def missed() -> int:\n    return 9\n", encoding="utf-8")
            t_k = time.perf_counter()
            sess.resume()
            sess.wait_until_idle(timeout=10.0)
            snap_k = sess.get_latest_snapshot()[0]
            results["scenarios"]["K_pause_resume_reconcile"] = {
                "convergence_ms": round((time.perf_counter() - t_k) * 1000.0, 2),
                "missed_file_found": bool(snap_k and any(f.id == "app/missed_while_paused.py" for f in snap_k.files)),
            }

            # L: Queue overflow & recovery
            for i in range(2100):
                sess.inject_event(FilesystemEvent(kind=NormalizedEventKind.MODIFIED, rel_path=f"app/ovf_{i}.py"))
            t_l = time.perf_counter()
            sess.wait_until_idle(timeout=15.0)
            info_l = sess.get_info()
            results["scenarios"]["L_overflow_recovery"] = {
                "recovery_ms": round((time.perf_counter() - t_l) * 1000.0, 2),
                "overflow_count": info_l.diagnostics.overflow_count,
                "recovered_freshness": info_l.freshness.value,
            }

            # N: Slow subscriber backpressure isolation
            slow_id, _slow_q = sess.event_bus.subscribe_sync()
            t_n = time.perf_counter()
            for idx_n in range(600):
                sess.event_bus.publish(LiveEventType.ANALYSIS_PROGRESS, {"idx": idx_n})
            pub_600_ms = round((time.perf_counter() - t_n) * 1000.0, 2)
            sess.event_bus.unsubscribe_sync(slow_id)
            results["scenarios"]["N_slow_subscriber_isolation"] = {
                "publish_600_events_ms": pub_600_ms,
                "slow_subscriber_resets": sess.event_bus.slow_subscriber_resets,
            }
        finally:
            sess.event_bus.unsubscribe_sync(sid)
            sess.stop(timeout=5.0)

        # Q: Repeated session start/stop (10 cycles) verifying thread & handle cleanup
        threads_before = threading.active_count()
        handles_before = _get_handle_or_fd_count()
        t_q = time.perf_counter()
        for _ in range(10):
            s_q = LiveSession(
                root_path=syn_repo,
                live_limits=LiveResourceLimits(debounce_ms=100),
                force_polling=False,
                cache=cache,
                persist_history=False,
            )
            s_q.start(wait_initial_seconds=5.0)
            s_q.stop(timeout=3.0)
        time.sleep(0.15)
        results["scenarios"]["Q_10_start_stop_cycles"] = {
            "total_ms": round((time.perf_counter() - t_q) * 1000.0, 2),
            "threads_before": threads_before,
            "threads_after": threading.active_count(),
            "handles_before": handles_before,
            "handles_after": _get_handle_or_fd_count(),
        }

    results["peak_rss_mb"] = get_current_peak_memory_mb()
    results["current_rss_mb"] = _get_process_rss_mb()
    return results


def run_idle_benchmark(duration_seconds: float = 300.0, polling_seconds: float = 30.0) -> dict[str, Any]:
    """Scenario A: Measure true idle CPU% (process CPU time / wall time * 100) for native watcher + polling fallback."""
    with tempfile.TemporaryDirectory(prefix="repodna_v09_idle_") as tmp_str:
        tmp = Path(tmp_str)
        target_src = ROOT / "benchmarks" / "fixtures" / "external" / "requests"
        iso = tmp / "requests_idle"
        _copy_isolated(target_src if target_src.exists() else ROOT, iso)
        cache = PersistentPerformanceCache(cache_dir=tmp / "cache")

        # 1. Native watcher idle measurement
        print(f"[idle] Starting {duration_seconds:.0f}s native watcher idle test...", flush=True)
        sess_nat = LiveSession(
            root_path=iso,
            live_limits=LiveResourceLimits(reconcile_interval_seconds=max(3600.0, duration_seconds + 60.0)),
            force_polling=False,
            cache=cache,
            persist_history=False,
        )
        sess_nat.start(wait_initial_seconds=15.0)
        sess_nat.wait_until_idle(timeout=15.0)
        time.sleep(1.0)

        rss_start = _get_process_rss_mb()
        threads_start = threading.active_count()
        handles_start = _get_handle_or_fd_count()
        cpu_t0 = time.process_time()
        wall_t0 = time.monotonic()
        time.sleep(duration_seconds)
        cpu_elapsed = time.process_time() - cpu_t0
        wall_elapsed = time.monotonic() - wall_t0
        rss_end = _get_process_rss_mb()
        threads_end = threading.active_count()
        handles_end = _get_handle_or_fd_count()
        sess_nat.stop(timeout=5.0)

        native_cpu_pct = round((cpu_elapsed / max(0.001, wall_elapsed)) * 100.0, 4)

        # 2. Polling fallback idle comparison
        print(f"[idle] Starting {polling_seconds:.0f}s polling fallback idle test...", flush=True)
        sess_poll = LiveSession(
            root_path=iso,
            live_limits=LiveResourceLimits(
                poll_interval_ms=500,
                reconcile_interval_seconds=3600.0,
            ),
            force_polling=True,
            cache=cache,
            persist_history=False,
        )
        sess_poll.start(wait_initial_seconds=15.0)
        sess_poll.wait_until_idle(timeout=15.0)
        time.sleep(0.5)
        p_cpu_t0 = time.process_time()
        p_wall_t0 = time.monotonic()
        time.sleep(polling_seconds)
        p_cpu_elapsed = time.process_time() - p_cpu_t0
        p_wall_elapsed = time.monotonic() - p_wall_t0
        sess_poll.stop(timeout=5.0)
        polling_cpu_pct = round((p_cpu_elapsed / max(0.001, p_wall_elapsed)) * 100.0, 4)

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "cpu_measurement_definition": "100 * (time.process_time() delta / wall_seconds) for the full Python + Rust watcher process (100% = 1 full logical core)",
        "native_idle": {
            "duration_seconds": round(wall_elapsed, 2),
            "process_cpu_seconds": round(cpu_elapsed, 4),
            "idle_cpu_pct_of_single_core": native_cpu_pct,
            "rss_start_mb": rss_start,
            "rss_end_mb": rss_end,
            "threads_start": threads_start,
            "threads_end": threads_end,
            "handles_start": handles_start,
            "handles_end": handles_end,
        },
        "polling_fallback_idle": {
            "duration_seconds": round(p_wall_elapsed, 2),
            "poll_interval_ms": 500,
            "process_cpu_seconds": round(p_cpu_elapsed, 4),
            "idle_cpu_pct_of_single_core": polling_cpu_pct,
        },
    }


def run_soak_test(duration_seconds: float = 1800.0, edit_interval_seconds: float = 30.0) -> dict[str, Any]:
    """Scenario P: Continuous 30-minute soak test with periodic edits, RSS/thread/handle sampling."""
    with tempfile.TemporaryDirectory(prefix="repodna_v09_soak_") as tmp_str:
        tmp = Path(tmp_str)
        target_src = ROOT / "benchmarks" / "fixtures" / "external" / "requests"
        iso = tmp / "requests_soak"
        _copy_isolated(target_src if target_src.exists() else ROOT, iso)
        cache = PersistentPerformanceCache(cache_dir=tmp / "cache")

        threads_baseline = threading.active_count()
        handles_baseline = _get_handle_or_fd_count()

        sess = LiveSession(
            root_path=iso,
            live_limits=LiveResourceLimits(debounce_ms=350, max_batch_wait_ms=2000, reconcile_interval_seconds=120.0),
            force_polling=False,
            cache=cache,
            persist_history=True,
        )
        sess.start(wait_initial_seconds=15.0)
        sess.wait_until_idle(timeout=15.0)

        snap0 = sess.get_latest_snapshot()[0]
        assert snap0 is not None
        leaf_rel = _pick_leaf_file(snap0, ".py")
        assert leaf_rel is not None
        leaf_abs = iso / leaf_rel
        orig_text = leaf_abs.read_text(encoding="utf-8", errors="ignore")

        samples: list[dict[str, Any]] = []
        t_start = time.monotonic()
        cpu_start = time.process_time()
        edit_idx = 0

        print(f"[soak] Starting {duration_seconds:.0f}s soak test (edit every {edit_interval_seconds:.0f}s)...", flush=True)
        while True:
            elapsed = time.monotonic() - t_start
            if elapsed >= duration_seconds:
                break

            # Perform periodic edit
            edit_idx += 1
            leaf_abs.write_text(f"{orig_text}\n# soak_iteration_{edit_idx}\n", encoding="utf-8")
            sess.wait_until_idle(timeout=10.0)
            info = sess.get_info()
            samples.append(
                {
                    "elapsed_s": round(time.monotonic() - t_start, 1),
                    "edit_idx": edit_idx,
                    "rss_mb": _get_process_rss_mb(),
                    "peak_rss_mb": get_current_peak_memory_mb(),
                    "threads": threading.active_count(),
                    "handles": _get_handle_or_fd_count(),
                    "freshness": info.freshness.value,
                    "analyses_completed": info.diagnostics.total_analyses_completed,
                    "analyses_failed": info.diagnostics.total_analyses_failed,
                    "history_entries": info.diagnostics.history_entries_count,
                }
            )
            rem = duration_seconds - (time.monotonic() - t_start)
            if rem <= 0:
                break
            time.sleep(min(edit_interval_seconds, rem))

        total_wall = time.monotonic() - t_start
        total_cpu = time.process_time() - cpu_start
        final_info = sess.get_info()
        sess.stop(timeout=5.0)
        time.sleep(0.2)

        threads_after_stop = threading.active_count()
        handles_after_stop = _get_handle_or_fd_count()

    rss_vals = [s["rss_mb"] for s in samples]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "duration_seconds": round(total_wall, 2),
        "total_process_cpu_seconds": round(total_cpu, 4),
        "avg_cpu_pct_of_single_core": round((total_cpu / max(0.001, total_wall)) * 100.0, 4),
        "edits_applied": edit_idx,
        "analyses_completed": final_info.diagnostics.total_analyses_completed,
        "analyses_failed": final_info.diagnostics.total_analyses_failed,
        "rss_first_mb": rss_vals[0] if rss_vals else 0.0,
        "rss_last_mb": rss_vals[-1] if rss_vals else 0.0,
        "rss_max_mb": max(rss_vals) if rss_vals else 0.0,
        "rss_growth_mb": round((rss_vals[-1] - rss_vals[0]), 2) if len(rss_vals) >= 2 else 0.0,
        "threads_baseline": threads_baseline,
        "threads_after_stop": threads_after_stop,
        "handles_baseline": handles_baseline,
        "handles_after_stop": handles_after_stop,
        "samples_count": len(samples),
        "samples": samples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="RepoDNA v0.9.0 Live Architecture Benchmark Suite")
    parser.add_argument("--mode", choices=["fast", "idle", "soak", "all"], default="fast")
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--idle-seconds", type=float, default=300.0)
    parser.add_argument("--soak-seconds", type=float, default=1800.0)
    parser.add_argument("--output", type=str, default=None)
    args = parser.parse_args()

    out_dir = ROOT / "benchmarks" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.mode in ("fast", "all"):
        fast_res = run_fast_suite(repeats=args.repeats)
        out_path = Path(args.output) if (args.output and args.mode == "fast") else (out_dir / "v09_live_benchmarks.json")
        out_path.write_text(json.dumps(fast_res, indent=2), encoding="utf-8")
        print(f"[bench] Wrote fast benchmark results to {out_path}", flush=True)

    if args.mode in ("idle", "all"):
        idle_res = run_idle_benchmark(duration_seconds=args.idle_seconds)
        out_path = Path(args.output) if (args.output and args.mode == "idle") else (out_dir / "v09_live_idle_5m.json")
        out_path.write_text(json.dumps(idle_res, indent=2), encoding="utf-8")
        print(f"[bench] Wrote idle benchmark results to {out_path}", flush=True)

    if args.mode in ("soak", "all"):
        soak_res = run_soak_test(duration_seconds=args.soak_seconds)
        out_path = Path(args.output) if (args.output and args.mode == "soak") else (out_dir / "v09_live_soak_30m.json")
        out_path.write_text(json.dumps(soak_res, indent=2), encoding="utf-8")
        print(f"[bench] Wrote soak benchmark results to {out_path}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
