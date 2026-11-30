"""Genuine 60-minute (3600s) Live Architecture Engine soak test for RepoDNA v1.0.1.

Measures real wall-clock CPU, RSS time series, peak RSS, threads, open handles,
atomic saves, rename/delete, pause/resume, reconciliation, SSE delivery, and clean shutdown.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from repodna import __version__
from repodna.live.models import LiveResourceLimits, LiveSessionCreateRequest
from repodna.live.session import LiveSessionManager


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def run_soak(duration_seconds: int = 3600, interval_seconds: int = 60) -> dict[str, Any]:
    proc = psutil.Process(os.getpid())
    started_at = datetime.now(UTC).isoformat()
    t_start = time.monotonic()
    cpu_start = proc.cpu_times()
    threads_baseline = proc.num_threads()
    handles_baseline = proc.num_handles() if hasattr(proc, "num_handles") else 0

    samples: list[dict[str, Any]] = []
    edits_applied = 0
    sse_events_received = 0
    pause_resume_cycles = 0
    reconciliations_triggered = 0

    with tempfile.TemporaryDirectory(prefix="repodna_v101_soak60m_") as td:
        repo = Path(td) / "soak_repo"
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "core.py").write_text("def core_fn(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
        (repo / "src" / "api.py").write_text("from src.core import core_fn\ndef handle(x: int) -> int:\n    return core_fn(x)\n", encoding="utf-8")

        mgr = LiveSessionManager()
        info = mgr.create_session(
            LiveSessionCreateRequest(
                target=str(repo),
                live_limits=LiveResourceLimits(debounce_ms=150),
            )
        )
        sid = info.session_id
        sess = mgr.get_session(sid)
        assert sess is not None

        # Subscribe a real SSE/event bus consumer
        sub_id, q = sess.event_bus.subscribe_sync()

        def _drain_events() -> None:
            nonlocal sse_events_received
            while True:
                try:
                    q.get_nowait()
                    sse_events_received += 1
                except Exception:
                    break

        step = 0
        while True:
            elapsed = time.monotonic() - t_start
            if elapsed >= duration_seconds:
                break

            step += 1
            # Alternate between atomic save, normal edit, rename/delete, pause/resume, and reconcile
            mode = step % 5
            if mode == 1:
                # Atomic save via temp file + os.replace
                tmp_f = repo / "src" / "core.py.tmp"
                tmp_f.write_text(f"def core_fn(x: int) -> int:\n    return x + {step}\n", encoding="utf-8")
                os.replace(tmp_f, repo / "src" / "core.py")
                edits_applied += 1
            elif mode == 2:
                # Add + remove transient helper module
                helper = repo / "src" / f"helper_{step}.py"
                helper.write_text(f"def h_{step}() -> int:\n    return {step}\n", encoding="utf-8")
                edits_applied += 1
                time.sleep(0.4)
                helper.unlink(missing_ok=True)
                edits_applied += 1
            elif mode == 3:
                # Pause -> edit -> resume
                sess.pause()
                (repo / "src" / "api.py").write_text(
                    f"from src.core import core_fn\ndef handle(x: int) -> int:\n    return core_fn(x) + {step % 7}\n",
                    encoding="utf-8",
                )
                edits_applied += 1
                time.sleep(0.3)
                sess.resume()
                pause_resume_cycles += 1
            elif mode == 4:
                # Explicit reconciliation
                sess.request_reconcile()
                reconciliations_triggered += 1
            else:
                (repo / "src" / "core.py").write_text(
                    f"def core_fn(x: int) -> int:\n    return x + {step}\n", encoding="utf-8"
                )
                edits_applied += 1

            time.sleep(1.2)
            _drain_events()
            cur_info = sess.get_info()
            rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
            samples.append(
                {
                    "step": step,
                    "elapsed_s": round(time.monotonic() - t_start, 2),
                    "rss_mb": rss_mb,
                    "threads": proc.num_threads(),
                    "handles": proc.num_handles() if hasattr(proc, "num_handles") else 0,
                    "freshness": cur_info.freshness.value,
                    "analyses_completed": cur_info.diagnostics.total_analyses_completed,
                    "analyses_failed": cur_info.diagnostics.total_analyses_failed,
                    "sse_events_received": sse_events_received,
                }
            )

            next_tick = step * interval_seconds
            sleep_for = min(next_tick - (time.monotonic() - t_start), duration_seconds - (time.monotonic() - t_start))
            if sleep_for > 0:
                time.sleep(sleep_for)

        sess.event_bus.unsubscribe_sync(sub_id)
        final_info = sess.get_info()
        mgr.shutdown_all(timeout_per_session=5.0)
        time.sleep(0.5)

    total_elapsed = round(time.monotonic() - t_start, 2)
    cpu_end = proc.cpu_times()
    cpu_seconds = round((cpu_end.user - cpu_start.user) + (cpu_end.system - cpu_start.system), 4)
    rss_values = [s["rss_mb"] for s in samples] or [round(proc.memory_info().rss / (1024 * 1024), 2)]

    report: dict[str, Any] = {
        "product_version": __version__,
        "commit_sha": _git_sha(),
        "started_at": started_at,
        "completed_at": datetime.now(UTC).isoformat(),
        "target_duration_seconds": duration_seconds,
        "actual_duration_seconds": total_elapsed,
        "total_process_cpu_seconds": cpu_seconds,
        "avg_cpu_pct_of_single_core": round((cpu_seconds / max(total_elapsed, 1.0)) * 100.0, 4),
        "edits_applied": edits_applied,
        "pause_resume_cycles": pause_resume_cycles,
        "reconciliations_triggered": reconciliations_triggered,
        "sse_events_received": sse_events_received,
        "analyses_completed": final_info.diagnostics.total_analyses_completed,
        "analyses_failed": final_info.diagnostics.total_analyses_failed,
        "rss_first_mb": rss_values[0],
        "rss_last_mb": rss_values[-1],
        "rss_max_mb": max(rss_values),
        "rss_growth_mb": round(rss_values[-1] - rss_values[0], 2),
        "threads_baseline": threads_baseline,
        "threads_after_stop": proc.num_threads(),
        "handles_baseline": handles_baseline,
        "handles_after_stop": proc.num_handles() if hasattr(proc, "num_handles") else 0,
        "child_processes_after_stop": len(proc.children(recursive=True)),
        "samples_count": len(samples),
        "samples": samples,
    }

    out_path = Path("benchmarks/results/v101_live_soak_60m.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Completed 60m live soak: duration={total_elapsed}s, analyses={final_info.diagnostics.total_analyses_completed}, failed={final_info.diagnostics.total_analyses_failed}, rss_max={max(rss_values)}MB")
    return report


if __name__ == "__main__":
    run_soak(duration_seconds=3600, interval_seconds=60)
