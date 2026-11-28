"""Tests for Incremental Analysis Engine, Dependency Closure, Fallback, and Bounded Parallel Execution."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import pytest

from repodna.core.analyzer import ScanCancelledError, run_repository_analysis
from repodna.parsers.treesitter_parser import parse_source_file
from repodna.performance.cache import PersistentPerformanceCache
from repodna.performance.incremental import compute_snapshot_delta
from repodna.performance.models import FileFingerprint, SnapshotManifest
from repodna.schemas.models import AnalysisResult, ScanLimits, ScanRequest, SourceType


def _canonical_semantic_projection(result: AnalysisResult) -> dict[str, Any]:
    """Strip non-semantic run metadata (UUID, timestamps, duration, performance telemetry) for strict equivalence checks."""
    return {
        "repo_name": result.repo_name,
        "total_files": result.total_files,
        "total_lines_code": result.total_lines_code,
        "total_lines_all": result.total_lines_all,
        "total_size_bytes": result.total_size_bytes,
        "languages": [lg.model_dump(mode="json") for lg in result.languages],
        "files": [f.model_dump(mode="json") for f in result.files],
        "edges": [e.model_dump(mode="json") for e in result.edges],
        "cycles": [c.model_dump(mode="json") for c in result.cycles],
        "graph_metrics": result.graph_metrics.model_dump(mode="json"),
        "health_report": result.health_report.model_dump(mode="json"),
        "transparency": result.transparency.model_dump(mode="json"),
    }


def _create_sample_repo(root: Path) -> None:
    (root / "pkg").mkdir(parents=True, exist_ok=True)
    (root / "pkg" / "__init__.py").write_text("from .core import Engine\n", encoding="utf-8")
    (root / "pkg" / "core.py").write_text(
        "from .utils import helper\n\nclass Engine:\n    def run(self):\n        return helper()\n",
        encoding="utf-8",
    )
    (root / "pkg" / "utils.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (root / "pkg" / "api.py").write_text(
        "from .core import Engine\n\ndef serve():\n    return Engine().run()\n",
        encoding="utf-8",
    )


def test_warm_snapshot_and_incremental_single_edit_equivalence(tmp_path: Path) -> None:
    repo = tmp_path / "sample_repo"
    _create_sample_repo(repo)
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")

    req_auto = ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    # 1. Cold full run
    cold = run_repository_analysis(req_auto, cache=cache)
    assert cold.performance is not None
    assert cold.performance.analysis_mode_executed == "full"
    assert cold.performance.fallback_reason == "no_compatible_snapshot"
    assert cold.performance.reparsed_files == 4
    assert cold.performance.reused_files == 0

    # 2. Unchanged warm snapshot run
    warm = run_repository_analysis(req_auto, cache=cache)
    assert warm.performance is not None
    assert warm.performance.analysis_mode_executed == "warm_snapshot"
    assert warm.performance.cache_status == "hit"
    assert warm.performance.reused_files == 4
    assert warm.performance.reparsed_files == 0
    assert _canonical_semantic_projection(warm) == _canonical_semantic_projection(cold)

    # 3. Single file modification (including same-mtime modification!)
    utils_path = repo / "pkg" / "utils.py"
    orig_stat = utils_path.stat()
    utils_path.write_text("def helper():\n    return 9\n", encoding="utf-8")
    # Preserve exact same mtime & file size to verify content-hash invalidation!
    os.utime(utils_path, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))

    inc = run_repository_analysis(req_auto, cache=cache)
    assert inc.performance is not None
    assert inc.performance.analysis_mode_executed == "incremental"
    assert inc.performance.reused_files == 3
    assert inc.performance.reparsed_files == 1
    assert inc.performance.modified_files == 1
    assert inc.performance.affected_closure_files >= 3  # utils -> core -> api, __init__

    # Compare strictly against a clean no-cache full run
    clean_full = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="full", use_cache=False)
    )
    assert _canonical_semantic_projection(inc) == _canonical_semantic_projection(clean_full)


def test_incremental_cycle_introduction_resolution_and_new_file_resolving_unresolved(tmp_path: Path) -> None:
    repo = tmp_path / "cycle_repo"
    _create_sample_repo(repo)
    # Add an unresolved import in api.py targeting missing module `pkg/extra.py`
    (repo / "pkg" / "api.py").write_text(
        "from .core import Engine\nfrom .extra import extra_fn\n\ndef serve():\n    return Engine().run()\n",
        encoding="utf-8",
    )
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")
    req = ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)

    r1 = run_repository_analysis(req, cache=cache)
    assert r1.transparency.unresolved_internal_imports_count == 1
    assert r1.graph_metrics.cycle_count == 0

    # Add missing file `pkg/extra.py` -> previously unresolved import MUST now resolve!
    (repo / "pkg" / "extra.py").write_text("def extra_fn():\n    return 2\n", encoding="utf-8")
    r2_inc = run_repository_analysis(req, cache=cache)
    r2_full = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="full", use_cache=False)
    )
    assert r2_inc.transparency.unresolved_internal_imports_count == 0
    assert r2_inc.performance is not None and r2_inc.performance.added_files == 1
    assert _canonical_semantic_projection(r2_inc) == _canonical_semantic_projection(r2_full)

    # Introduce circular dependency: utils.py imports core.py
    (repo / "pkg" / "utils.py").write_text(
        "from .core import Engine\n\ndef helper():\n    return Engine\n", encoding="utf-8"
    )
    r3_inc = run_repository_analysis(req, cache=cache)
    r3_full = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="full", use_cache=False)
    )
    assert r3_inc.graph_metrics.cycle_count >= 1
    assert _canonical_semantic_projection(r3_inc) == _canonical_semantic_projection(r3_full)

    # Resolve cycle + delete extra.py
    (repo / "pkg" / "utils.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (repo / "pkg" / "extra.py").unlink()
    r4_inc = run_repository_analysis(req, cache=cache)
    r4_full = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="full", use_cache=False)
    )
    assert r4_inc.graph_metrics.cycle_count == 0
    assert r4_inc.transparency.unresolved_internal_imports_count == 1
    assert _canonical_semantic_projection(r4_inc) == _canonical_semantic_projection(r4_full)


def test_incremental_rename_detection_and_resolver_config_fallback(tmp_path: Path) -> None:
    repo = tmp_path / "ts_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tsconfig.json").write_text('{"compilerOptions": {"paths": {"@/*": ["src/*"]}}}', encoding="utf-8")
    (repo / "src" / "a.ts").write_text("import { b } from '@/b';\nexport const a = b;\n", encoding="utf-8")
    (repo / "src" / "b.ts").write_text("export const b = 42;\n", encoding="utf-8")
    (repo / "src" / "c.ts").write_text("export const c = 99;\n", encoding="utf-8")

    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")
    req = ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=True)
    run_repository_analysis(req, cache=cache)

    # Rename c.ts -> d.ts (exact same content -> Layer-1 parse cache hit!)
    (repo / "src" / "c.ts").rename(repo / "src" / "d.ts")
    r_ren = run_repository_analysis(req, cache=cache)
    assert r_ren.performance is not None
    assert r_ren.performance.analysis_mode_executed == "incremental"
    assert r_ren.performance.renamed_files == 1
    assert r_ren.performance.reused_files == 4  # All 4 file contents already in Layer-1 cache!
    assert r_ren.performance.reparsed_files == 0

    # Modify tsconfig.json -> MUST trigger conservative RESOLVER_CONFIG_CHANGED fallback!
    (repo / "tsconfig.json").write_text('{"compilerOptions": {"paths": {"~/*": ["src/*"]}}}', encoding="utf-8")
    r_cfg = run_repository_analysis(req, cache=cache)
    assert r_cfg.performance is not None
    assert r_cfg.performance.analysis_mode_executed == "full"
    assert r_cfg.performance.fallback_reason == "resolver_config_changed"


def test_explicit_modes_and_limits_change_fallback(tmp_path: Path) -> None:
    repo = tmp_path / "mode_repo"
    _create_sample_repo(repo)
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")

    run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo)), cache=cache)

    r_full = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="full", use_cache=True),
        cache=cache,
    )
    assert r_full.performance is not None
    assert r_full.performance.analysis_mode_executed == "full"
    assert r_full.performance.fallback_reason == "mode_forced_full"
    assert r_full.performance.reparsed_files == 4

    r_nocache = run_repository_analysis(
        ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="auto", use_cache=False),
        cache=cache,
    )
    assert r_nocache.performance is not None
    assert r_nocache.performance.cache_status == "bypassed"
    assert r_nocache.performance.fallback_reason == "cache_bypassed"

    r_lim = run_repository_analysis(
        ScanRequest(
            source_type=SourceType.LOCAL,
            target=str(repo),
            limits=ScanLimits(max_files=500),
        ),
        cache=cache,
    )
    assert r_lim.performance is not None
    assert r_lim.performance.analysis_mode_executed == "full"
    assert r_lim.performance.fallback_reason == "no_compatible_snapshot"


def test_parallel_worker_determinism_and_cancellation(tmp_path: Path) -> None:
    repo = tmp_path / "parallel_repo"
    repo.mkdir()
    for i in range(45):
        imp = f"from mod_{i - 1} import fn_{i - 1}\n" if i > 0 else ""
        (repo / f"mod_{i}.py").write_text(f"{imp}def fn_{i}():\n    return {i}\n", encoding="utf-8")

    results = []
    for w in (1, 2, 4):
        res = run_repository_analysis(
            ScanRequest(
                source_type=SourceType.LOCAL,
                target=str(repo),
                analysis_mode="full",
                use_cache=False,
                workers=w,
            )
        )
        results.append(_canonical_semantic_projection(res))

    assert results[0] == results[1] == results[2]

    # Cooperative cancellation must raise ScanCancelledError and NOT publish incomplete snapshot
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cancel_cache")
    with pytest.raises(ScanCancelledError):
        run_repository_analysis(
            ScanRequest(source_type=SourceType.LOCAL, target=str(repo), use_cache=True, workers=2),
            is_cancelled=lambda: True,
            cache=cache,
        )
    assert cache.get_stats().total_repo_snapshots == 0


def test_thread_safe_concurrent_treesitter_parsing() -> None:
    errors: list[Exception] = []
    code = "import os\n\ndef compute(x: int) -> int:\n    return x + 1\n"

    def worker() -> None:
        try:
            for _ in range(25):
                parsed = parse_source_file("sample.py", ".py", code)
                assert parsed.language == "Python"
                assert len(parsed.symbols) == 1
                assert parsed.symbols[0].name == "compute"
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


def test_delta_closure_unit_logic() -> None:
    prev = SnapshotManifest(
        repo_identity="repo_test",
        snapshot_identity="dir:1",
        limits_fingerprint="lim",
        resolver_config_fingerprint="res",
        files={
            "a.py": FileFingerprint(rel_path="a.py", content_sha256="111", size_bytes=10),
            "b.py": FileFingerprint(rel_path="b.py", content_sha256="222", size_bytes=10),
            "c.py": FileFingerprint(rel_path="c.py", content_sha256="333", size_bytes=10),
        },
        reverse_deps={"a.py": ["b.py"], "b.py": ["c.py"]},
        files_with_unresolved_imports=["c.py"],
    )
    curr = {
        "a.py": FileFingerprint(rel_path="a.py", content_sha256="999", size_bytes=10),
        "b.py": FileFingerprint(rel_path="b.py", content_sha256="222", size_bytes=10),
        "c.py": FileFingerprint(rel_path="c.py", content_sha256="333", size_bytes=10),
    }
    delta = compute_snapshot_delta(prev, curr)
    assert delta.modified == ["a.py"]
    assert delta.unchanged == ["b.py", "c.py"]
    assert delta.affected_closure == ["a.py", "b.py", "c.py"]
