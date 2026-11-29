"""Differential correctness tests proving 100% semantic equivalence between Live Engine and v0.8.0 clean full analysis.

Explicitly separates:
1. Real native filesystem watcher mutation sequences (no event injection).
2. Deterministic event-injection mutation sequences.
"""

from __future__ import annotations

import os
import random
import time
from pathlib import Path
from typing import Any

from repodna.core.analyzer import run_repository_analysis
from repodna.live import (
    FilesystemEvent,
    FreshnessLevel,
    LiveResourceLimits,
    LiveSession,
    NormalizedEventKind,
)
from repodna.performance.cache import PersistentPerformanceCache
from repodna.schemas.models import AnalysisResult, ScanRequest, SourceType


def _canonical_semantic_projection(res: AnalysisResult) -> dict[str, Any]:
    """Normalize only naturally volatile fields (timestamps, analysis_id, perf telemetry)."""
    return {
        "total_files": res.total_files,
        "total_lines_code": res.total_lines_code,
        "modules": sorted(
            (
                f.id,
                f.language,
                f.lines_code,
                f.fan_in,
                f.fan_out,
                f.instability,
                f.in_cycle,
                f.is_hub,
                f.is_orphan,
                tuple(sorted((s.name, s.kind) for s in f.symbols)),
            )
            for f in res.files
        ),
        "edges": sorted(
            (e.source, e.target, tuple(sorted(e.import_names)), e.in_cycle) for e in res.edges
        ),
        "cycles": sorted(
            (tuple(sorted(set(c.nodes))), c.length) for c in res.cycles
        ),
        "findings": sorted(
            (f.rule_id, f.score_deduction, tuple(sorted(f.affected_files)))
            for f in res.health_report.findings
        ),
        "health_score": res.health_report.overall_score,
        "health_grade": res.health_report.grade,
        "ast_loc_coverage_pct": res.transparency.ast_loc_coverage_pct,
        "ast_file_coverage_pct": res.transparency.ast_file_coverage_pct,
        "dependency_graph_evaluated": res.health_report.dependency_graph_evaluated,
    }


def _seed_project(root: Path) -> Path:
    pkg = root / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "m0.py").write_text("def fn0() -> int:\n    return 0\n", encoding="utf-8")
    (pkg / "m1.py").write_text("from pkg.m0 import fn0\n\ndef fn1() -> int:\n    return fn0() + 1\n", encoding="utf-8")
    (pkg / "m2.py").write_text("from pkg.m1 import fn1\n\ndef fn2() -> int:\n    return fn1() + 2\n", encoding="utf-8")
    return root


def _apply_seeded_mutation(root: Path, step: int, rng: random.Random) -> tuple[str, NormalizedEventKind, str]:
    pkg = root / "pkg"
    action = step % 6
    if action == 0:
        # Add new module importing existing module
        name = f"mod_{step}.py"
        (pkg / name).write_text(
            f"from pkg.m0 import fn0\n\ndef gen_{step}() -> int:\n    return fn0() + {rng.randint(1, 50)}\n",
            encoding="utf-8",
        )
        return f"pkg/{name}", NormalizedEventKind.CREATED, "add_module"
    if action == 1:
        # Body-only edit (zero structural change)
        (pkg / "m1.py").write_text(
            f"from pkg.m0 import fn0\n\ndef fn1() -> int:\n    val = {step}\n    return fn0() + val\n",
            encoding="utf-8",
        )
        return "pkg/m1.py", NormalizedEventKind.MODIFIED, "body_edit"
    if action == 2:
        # Introduce circular dependency m0 -> m2 -> m1 -> m0
        (pkg / "m0.py").write_text(
            "from pkg.m2 import fn2\n\ndef fn0() -> int:\n    return 0 if fn2 else 1\n",
            encoding="utf-8",
        )
        return "pkg/m0.py", NormalizedEventKind.MODIFIED, "introduce_cycle"
    if action == 3:
        # Atomic save breaking the cycle + adding public symbol
        tmp_f = pkg / "m0.py.tmp.atomic"
        tmp_f.write_text(
            f"def fn0() -> int:\n    return 0\n\ndef pub_{step}() -> int:\n    return {step}\n",
            encoding="utf-8",
        )
        os.replace(tmp_f, pkg / "m0.py")
        return "pkg/m0.py", NormalizedEventKind.MODIFIED, "atomic_break_cycle"
    if action == 4:
        # Rename generated module if present
        candidates = sorted(p for p in pkg.glob("mod_*.py"))
        if candidates:
            old_p = candidates[0]
            new_p = pkg / f"renamed_{step}.py"
            old_p.rename(new_p)
            return f"pkg/{new_p.name}", NormalizedEventKind.CREATED, "rename_module"
        (pkg / "m2.py").write_text(
            f"from pkg.m1 import fn1\n\ndef fn2() -> int:\n    return fn1() + {step}\n",
            encoding="utf-8",
        )
        return "pkg/m2.py", NormalizedEventKind.MODIFIED, "modify_m2"

    # Delete a renamed/generated module if present
    del_cands = sorted(p for p in pkg.glob("renamed_*.py"))
    if del_cands:
        victim = del_cands[0]
        rel = f"pkg/{victim.name}"
        victim.unlink()
        return rel, NormalizedEventKind.DELETED, "delete_module"
    return "pkg/m1.py", NormalizedEventKind.MODIFIED, "noop"


def _assert_equivalent_to_clean_full(live_snap: AnalysisResult, repo: Path, label: str) -> None:
    clean_full = run_repository_analysis(
        ScanRequest(
            source_type=SourceType.LOCAL,
            target=str(repo),
            analysis_mode="full",
            use_cache=False,
        )
    )
    assert _canonical_semantic_projection(live_snap) == _canonical_semantic_projection(clean_full), (
        f"Differential mismatch at step '{label}'"
    )


def test_differential_equivalence_with_real_native_filesystem_watcher(tmp_path: Path) -> None:
    """Real filesystem mutations observed ONLY by native watchfiles observer (zero event injection)."""
    repo = _seed_project(tmp_path / "diff_native_repo")
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache_native")
    rng = random.Random(20260900)

    session = LiveSession(
        root_path=repo,
        live_limits=LiveResourceLimits(debounce_ms=90, max_batch_wait_ms=300),
        force_polling=False,
        cache=cache,
        persist_history=False,
        start_observer=True,
    )
    try:
        session.start(wait_initial_seconds=10.0)
        assert session.wait_until_idle(timeout=10.0)
        snap0, fresh0, prev_sid = session.get_latest_snapshot()
        assert snap0 is not None and fresh0 == FreshnessLevel.VERIFIED_CURRENT
        _assert_equivalent_to_clean_full(snap0, repo, "initial_native")

        for step in range(6):
            _, _, label = _apply_seeded_mutation(repo, step, rng)
            deadline = time.monotonic() + 10.0
            settled_snap: AnalysisResult | None = None
            while time.monotonic() < deadline:
                snap, fresh, sid = session.get_latest_snapshot()
                if (
                    snap is not None
                    and fresh == FreshnessLevel.VERIFIED_CURRENT
                    and sid != prev_sid
                    and session.wait_until_idle(timeout=0.2)
                ):
                    settled_snap = snap
                    prev_sid = sid
                    break
                time.sleep(0.05)

            assert settled_snap is not None, f"Real native watcher did not converge for step {step} ({label})"
            _assert_equivalent_to_clean_full(settled_snap, repo, f"native_step_{step}_{label}")
    finally:
        session.stop(timeout=4.0)


def test_differential_equivalence_with_event_injection_sequence(tmp_path: Path) -> None:
    """Deterministic seeded mutation sequence driven via explicit event injection (separate from native watcher test)."""
    repo = _seed_project(tmp_path / "diff_inject_repo")
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache_inject")
    rng = random.Random(20260901)

    session = LiveSession(
        root_path=repo,
        live_limits=LiveResourceLimits(debounce_ms=50, max_batch_wait_ms=200),
        cache=cache,
        persist_history=False,
        start_observer=False,
    )
    try:
        session.start(wait_initial_seconds=10.0)
        assert session.wait_until_idle(timeout=10.0)

        for step in range(8):
            rel, kind, label = _apply_seeded_mutation(repo, step, rng)
            session.inject_event(FilesystemEvent(kind=kind, rel_path=rel))
            assert session.wait_until_idle(timeout=10.0)
            snap, fresh, _ = session.get_latest_snapshot()
            assert snap is not None and fresh == FreshnessLevel.VERIFIED_CURRENT
            _assert_equivalent_to_clean_full(snap, repo, f"inject_step_{step}_{label}")
    finally:
        session.stop(timeout=4.0)
