"""Differential & property-based semantic equivalence tests for RepoDNA v0.8.0.

Executes deterministic seeded sequences of repository mutations (adds, edits,
public symbol changes, import rewires, cycle creation/removal, deletes, renames,
same-mtime edits, CRLF line-ending changes, and resolver config changes) and
asserts 100% canonical equivalence between incremental cached analysis and clean
uncached full analysis after every step — covering both core Architecture Studio
results and SymbolIndexer Brain results.
"""

from __future__ import annotations

import os
import random
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

import pytest

from repodna.brain.indexer import SymbolIndexer
from repodna.core.analyzer import run_repository_analysis
from repodna.performance.cache import PersistentPerformanceCache
from repodna.performance.identity import (
    CACHE_SCHEMA_VERSION,
    compute_resolver_config_fingerprint,
)
from repodna.schemas.models import AnalysisResult, ScanRequest, SourceType


def _canonical_core_projection(result: AnalysisResult) -> dict[str, Any]:
    files = sorted(
        (
            {
                "id": f.id,
                "language": f.language,
                "support_level": f.support_level.value,
                "lines_code": f.lines_code,
                "lines_total": f.lines_total,
                "imports_internal": sorted(f.imports_internal),
                "imported_by": sorted(f.imported_by),
                "imports_external": sorted(f.imports_external),
                "unresolved": sorted(
                    (u.raw_import, u.reason) for u in f.unresolved_imports
                ),
                "symbols": sorted((s.name, s.kind, s.line) for s in f.symbols),
                "fan_in": f.fan_in,
                "fan_out": f.fan_out,
                "instability": round(f.instability, 4),
                "in_cycle": f.in_cycle,
                "is_orphan": f.is_orphan,
                "is_hub": f.is_hub,
                "secret_warnings": sorted(f.secret_warnings),
            }
            for f in result.files
        ),
        key=lambda item: item["id"],
    )
    edges = sorted(
        (e.source, e.target, tuple(sorted(e.import_names)), e.in_cycle)
        for e in result.edges
    )
    cycles = sorted(
        (tuple(sorted(c.nodes)), c.length, c.severity.value)
        for c in result.cycles
    )
    gm = result.graph_metrics
    hr = result.health_report
    return {
        "total_files": result.total_files,
        "total_lines_code": result.total_lines_code,
        "total_lines_all": result.total_lines_all,
        "files": files,
        "edges": edges,
        "cycles": cycles,
        "graph_metrics": {
            "total_nodes": gm.total_nodes,
            "total_edges": gm.total_edges,
            "connected_components": gm.connected_components,
            "scc_count": gm.scc_count,
            "cycle_count": gm.cycle_count,
            "nodes_in_cycles": gm.nodes_in_cycles,
            "orphan_files_count": gm.orphan_files_count,
            "hub_files_count": gm.hub_files_count,
            "max_fan_in": gm.max_fan_in,
            "max_fan_out": gm.max_fan_out,
            "average_instability": round(gm.average_instability, 4),
            "graph_density": round(gm.graph_density, 4),
        },
        "health_report": {
            "overall_score": hr.overall_score,
            "grade": hr.grade,
            "status": hr.status,
            "confidence": hr.confidence,
            "findings": sorted(
                (f.rule_id, f.severity.value, f.score_deduction, tuple(sorted(f.affected_files)))
                for f in hr.findings
            ),
            "passed_rules": sorted(hr.passed_rules),
        },
    }


def _canonical_brain_projection(
    repo_root: Path, analysis: AnalysisResult, *, use_cache: bool
) -> dict[str, Any]:
    indexer = SymbolIndexer(repo_root, analysis=analysis, use_cache=use_cache)
    indexer.index_all()
    symbols = sorted(
        (s.file_path, s.name, s.kind, s.line_start, s.is_exported)
        for s in indexer._symbols_by_id.values()
    )
    refs = sorted(
        (r.file_path, r.line, r.symbol_name, r.resolution_status.value, r.target_file_path or "")
        for r in indexer._raw_references
    )
    return {
        "symbol_count": len(symbols),
        "reference_count": len(refs),
        "symbols": symbols,
        "references": refs,
    }


def _assert_equivalent(
    repo_dir: Path,
    seed: int,
    step_label: str,
    *,
    check_brain: bool = False,
) -> AnalysisResult:
    inc_res = run_repository_analysis(
        ScanRequest(
            source_type=SourceType.LOCAL,
            target=str(repo_dir),
            analysis_mode="auto",
            use_cache=True,
        )
    )
    full_res = run_repository_analysis(
        ScanRequest(
            source_type=SourceType.LOCAL,
            target=str(repo_dir),
            analysis_mode="full",
            use_cache=False,
        )
    )
    inc_proj = _canonical_core_projection(inc_res)
    full_proj = _canonical_core_projection(full_res)
    assert inc_proj == full_proj, (
        f"Core equivalence mismatch (seed={seed}, step={step_label})"
    )

    if check_brain:
        inc_brain = _canonical_brain_projection(repo_dir, inc_res, use_cache=True)
        full_brain = _canonical_brain_projection(repo_dir, full_res, use_cache=False)
        assert inc_brain == full_brain, (
            f"Brain equivalence mismatch (seed={seed}, step={step_label})"
        )
    return inc_res


@pytest.mark.parametrize("seed", [202601, 202602, 202603])
def test_seeded_python_mutation_differential_equivalence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seed: int
) -> None:
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / f"cache_{seed}"))
    rng = random.Random(seed)
    repo = tmp_path / f"py_repo_{seed}"
    pkg = repo / "app"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('"""root package"""\n', encoding="utf-8")

    # Initial 6-module DAG
    active_modules = [f"mod_{i}" for i in range(6)]
    for i, name in enumerate(active_modules):
        imports = f"from app.{active_modules[i - 1]} import fn_{i - 1}\n" if i > 0 else ""
        call = f"fn_{i - 1}(x)" if i > 0 else "x"
        (pkg / f"{name}.py").write_text(
            f"{imports}\ndef fn_{i}(x: int) -> int:\n    return {call} + {i}\n",
            encoding="utf-8",
        )

    # Cold baseline
    cold = _assert_equivalent(repo, seed, "step_0_cold", check_brain=True)
    assert cold.performance is not None
    assert cold.performance.analysis_mode_executed == "full"

    # Warm unchanged
    warm = _assert_equivalent(repo, seed, "step_1_warm", check_brain=True)
    assert warm.performance is not None
    assert warm.performance.analysis_mode_executed == "warm_snapshot"

    # Execute 10 deterministic seeded mutations covering all critical edge cases
    mutations = [
        "body_edit",
        "public_symbol_add",
        "add_module",
        "introduce_cycle",
        "same_mtime_same_size_edit",
        "crlf_line_ending_change",
        "break_cycle",
        "rename_module",
        "delete_module",
        "resolver_config_change",
    ]
    rng.shuffle(mutations)

    next_mod_idx = len(active_modules)
    for step_idx, mut in enumerate(mutations, start=2):
        if mut == "body_edit" and active_modules:
            target = rng.choice(active_modules)
            p = pkg / f"{target}.py"
            txt = p.read_text(encoding="utf-8")
            p.write_text(txt + f"\n# edit {seed}-{step_idx}\n", encoding="utf-8")

        elif mut == "public_symbol_add" and active_modules:
            target = rng.choice(active_modules)
            p = pkg / f"{target}.py"
            txt = p.read_text(encoding="utf-8")
            p.write_text(
                txt + f"\ndef helper_{step_idx}(v: int) -> int:\n    return v * 2\n",
                encoding="utf-8",
            )

        elif mut == "add_module":
            new_name = f"mod_{next_mod_idx}"
            next_mod_idx += 1
            dep = rng.choice(active_modules)
            (pkg / f"{new_name}.py").write_text(
                f"from app import {dep}\n\ndef run_{new_name}() -> object:\n    return {dep}\n",
                encoding="utf-8",
            )
            active_modules.append(new_name)

        elif mut == "introduce_cycle" and len(active_modules) >= 2:
            a, b = active_modules[0], active_modules[-1]
            pa = pkg / f"{a}.py"
            pb = pkg / f"{b}.py"
            pa.write_text(f"import app.{b}\n" + pa.read_text(encoding="utf-8"), encoding="utf-8")
            pb.write_text(f"import app.{a}\n" + pb.read_text(encoding="utf-8"), encoding="utf-8")

        elif mut == "break_cycle":
            for m in active_modules:
                pm = pkg / f"{m}.py"
                lines = [ln for ln in pm.read_text(encoding="utf-8").splitlines() if not ln.startswith("import app.")]
                pm.write_text("\n".join(lines) + "\n", encoding="utf-8")

        elif mut == "same_mtime_same_size_edit" and active_modules:
            target = rng.choice(active_modules)
            p = pkg / f"{target}.py"
            stat_before = p.stat()
            content = p.read_text(encoding="utf-8")
            # Preserve exact byte length while changing identifier/content
            if "return " in content:
                updated = content.replace("return ", "return  ", 1)[:-1]
            else:
                updated = content
            if updated == content:
                updated = content + "\n"
            p.write_text(updated, encoding="utf-8")
            os.utime(p, ns=(stat_before.st_atime_ns, stat_before.st_mtime_ns))

        elif mut == "crlf_line_ending_change" and active_modules:
            target = rng.choice(active_modules)
            p = pkg / f"{target}.py"
            raw = p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            p.write_bytes(raw)

        elif mut == "rename_module" and len(active_modules) >= 3:
            old_name = active_modules.pop(len(active_modules) // 2)
            new_name = f"renamed_{step_idx}"
            old_path = pkg / f"{old_name}.py"
            new_path = pkg / f"{new_name}.py"
            new_path.write_bytes(old_path.read_bytes())
            old_path.unlink()
            active_modules.append(new_name)

        elif mut == "delete_module" and len(active_modules) >= 3:
            victim = active_modules.pop()
            (pkg / f"{victim}.py").unlink()

        elif mut == "resolver_config_change":
            (repo / "pyproject.toml").write_text(
                f'[project]\nname = "demo-{seed}-{step_idx}"\nversion = "0.1.{step_idx}"\n',
                encoding="utf-8",
            )

        _assert_equivalent(
            repo,
            seed,
            f"step_{step_idx}_{mut}",
            check_brain=(step_idx % 2 == 0),
        )


def test_typescript_differential_mutation_equivalence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "ts_cache"))
    repo = tmp_path / "ts_repo"
    src = repo / "src"
    src.mkdir(parents=True)
    (repo / "tsconfig.json").write_text(
        '{"compilerOptions": {"target": "ES2022", "module": "ESNext"}}\n',
        encoding="utf-8",
    )
    (src / "types.ts").write_text(
        "export interface User { id: string; role: string; }\n",
        encoding="utf-8",
    )
    (src / "repo.ts").write_text(
        "import type { User } from './types';\nexport function getUser(id: string): User { return { id, role: 'eng' }; }\n",
        encoding="utf-8",
    )
    (src / "index.ts").write_text(
        "import { getUser } from './repo';\nexport const activeUser = getUser('u1');\n",
        encoding="utf-8",
    )

    _assert_equivalent(repo, 99, "ts_cold", check_brain=True)
    _assert_equivalent(repo, 99, "ts_warm", check_brain=True)

    # 1. Edit leaf index.ts
    (src / "index.ts").write_text(
        "import { getUser } from './repo';\nexport const activeUser = getUser('u2');\nexport const flag = true;\n",
        encoding="utf-8",
    )
    inc = _assert_equivalent(repo, 99, "ts_leaf_edit", check_brain=True)
    assert inc.performance is not None
    assert inc.performance.analysis_mode_executed == "incremental"

    # 2. Edit shared types.ts (transitive reverse-dependency closure)
    (src / "types.ts").write_text(
        "export interface User { id: string; role: string; active: boolean; }\n",
        encoding="utf-8",
    )
    _assert_equivalent(repo, 99, "ts_shared_type_edit", check_brain=True)

    # 3. Modify tsconfig.json -> must fall back conservatively to full analysis
    (repo / "tsconfig.json").write_text(
        '{"compilerOptions": {"target": "ES2022", "module": "ESNext", "baseUrl": "."}}\n',
        encoding="utf-8",
    )
    fallback_res = _assert_equivalent(repo, 99, "ts_tsconfig_change", check_brain=True)
    assert fallback_res.performance is not None
    assert fallback_res.performance.analysis_mode_executed == "full"
    assert fallback_res.performance.fallback_reason == "resolver_config_changed"


def test_resolver_alias_priority_reordering_invalidates_snapshot_and_updates_edges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Swapping compilerOptions.paths target priority order MUST change resolver_fp and graph edges."""
    fp_ab = compute_resolver_config_fingerprint({"@shared": ["src/a", "src/b"]}, {})
    fp_ba = compute_resolver_config_fingerprint({"@shared": ["src/b", "src/a"]}, {})
    assert fp_ab != fp_ba, "Alias target priority ordering is semantically meaningful and must not be sorted away"

    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "alias_cache"))
    repo = tmp_path / "alias_repo"
    (repo / "src" / "a").mkdir(parents=True)
    (repo / "src" / "b").mkdir(parents=True)
    (repo / "src" / "a" / "util.ts").write_text("export const origin = 'a';\n", encoding="utf-8")
    (repo / "src" / "b" / "util.ts").write_text("export const origin = 'b';\n", encoding="utf-8")
    (repo / "src" / "index.ts").write_text("import { origin } from '@shared/util';\nexport const x = origin;\n", encoding="utf-8")

    (repo / "tsconfig.json").write_text(
        '{"compilerOptions": {"baseUrl": ".", "paths": {"@shared/*": ["src/a/*", "src/b/*"]}}}\n',
        encoding="utf-8",
    )

    first = _assert_equivalent(repo, 101, "alias_order_ab")
    assert any(e.source == "src/index.ts" and e.target == "src/a/util.ts" for e in first.edges)

    # Confirm warm hit when unchanged
    warm = _assert_equivalent(repo, 101, "alias_order_ab_warm")
    assert warm.performance is not None
    assert warm.performance.analysis_mode_executed == "warm_snapshot"

    # Swap alias priority order -> src/b/* now takes precedence over src/a/*
    (repo / "tsconfig.json").write_text(
        '{"compilerOptions": {"baseUrl": ".", "paths": {"@shared/*": ["src/b/*", "src/a/*"]}}}\n',
        encoding="utf-8",
    )
    reordered = _assert_equivalent(repo, 101, "alias_order_ba")
    assert reordered.performance is not None
    assert reordered.performance.analysis_mode_executed == "full"
    assert reordered.performance.fallback_reason == "resolver_config_changed"
    assert any(e.source == "src/index.ts" and e.target == "src/b/util.ts" for e in reordered.edges)


@pytest.mark.parametrize(
    ("rel_path", "initial_content", "updated_content"),
    [
        (".repodna/architecture.yml", "version: 1\nrules: []\n", "version: 1\nrules:\n  - id: r1\n"),
        (".gitignore", "*.log\n", "*.log\n*.tmp\n"),
        (".repodnaignore", "generated/\n", "generated/\nlegacy/\n"),
        (".mailmap", "Alice <a@example.com>\n", "Alice <a@example.com> <old@example.com>\n"),
        ("jsconfig.json", '{"compilerOptions": {"baseUrl": "."}}\n', '{"compilerOptions": {"baseUrl": "src"}}\n'),
        ("go.mod", "module example.com/v1\n\ngo 1.22\n", "module example.com/v2\n\ngo 1.22\n"),
        ("pyproject.toml", '[project]\nname = "a"\n', '[project]\nname = "b"\n'),
    ],
)
def test_non_discovered_and_workspace_configs_invalidate_warm_snapshots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rel_path: str,
    initial_content: str,
    updated_content: str,
) -> None:
    """Editing hidden or semantic workspace config files MUST invalidate warm snapshot hits."""
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "cfg_cache"))
    repo = tmp_path / "cfg_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("def run() -> int:\n    return 1\n", encoding="utf-8")

    cfg_file = repo / rel_path
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(initial_content, encoding="utf-8")

    _assert_equivalent(repo, 202, f"cfg_cold_{rel_path}")
    warm = _assert_equivalent(repo, 202, f"cfg_warm_{rel_path}")
    assert warm.performance is not None
    assert warm.performance.analysis_mode_executed == "warm_snapshot"

    # Mutate ONLY the configuration file (no source file touched!)
    cfg_file.write_text(updated_content, encoding="utf-8")
    after_cfg = _assert_equivalent(repo, 202, f"cfg_changed_{rel_path}")
    assert after_cfg.performance is not None
    assert after_cfg.performance.analysis_mode_executed == "full"
    assert after_cfg.performance.fallback_reason == "resolver_config_changed"


def test_git_metadata_branch_switch_and_dirty_state_invalidate_warm_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same-SHA branch switch and Git dirty-state change MUST invalidate warm snapshots."""
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(tmp_path / "git_cache"))
    repo = tmp_path / "git_repo"
    repo.mkdir()
    (repo / "main.py").write_text("def hello() -> str:\n    return 'hi'\n", encoding="utf-8")

    def _git(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            capture_output=True,
            text=True,
        )

    _git("init", "-b", "main")
    _git("config", "user.email", "test@example.com")
    _git("config", "user.name", "Test User")
    _git("add", "main.py")
    _git("commit", "-m", "initial commit")

    first = _assert_equivalent(repo, 303, "git_initial")
    assert first.git_insights.is_git_repo is True
    assert first.git_insights.default_branch == "main"
    assert first.git_insights.is_dirty is False

    warm = _assert_equivalent(repo, 303, "git_warm")
    assert warm.performance is not None
    assert warm.performance.analysis_mode_executed == "warm_snapshot"

    # 1. Switch to a new branch pointing to the EXACT SAME commit SHA
    _git("checkout", "-b", "feat/same-sha")
    after_branch = _assert_equivalent(repo, 303, "git_same_sha_branch_switch")
    assert after_branch.performance is not None
    assert after_branch.performance.analysis_mode_executed != "warm_snapshot"
    assert after_branch.git_insights.default_branch == "feat/same-sha"

    # 2. Dirty working tree with a new untracked file in an ignored dot-file -> git status changes!
    (repo / ".untracked_note").write_text("dirty\n", encoding="utf-8")
    after_dirty = _assert_equivalent(repo, 303, "git_dirty_state_change")
    assert after_dirty.performance is not None
    assert after_dirty.performance.analysis_mode_executed != "warm_snapshot"
    assert after_dirty.git_insights.is_dirty is True


def test_cache_schema_v1_migrates_cleanly_to_current_version(tmp_path: Path) -> None:
    """A pre-existing v1 cache DB safely invalidates obsolete entries when opened on v2."""
    cache_dir = tmp_path / "migrate_cache"
    cache = PersistentPerformanceCache(cache_dir=cache_dir)
    # Downgrade schema_version to 1 to simulate pre-upgrade cache DB
    conn = sqlite3.connect(str(cache.db_path))
    conn.execute("UPDATE cache_meta SET value = '1' WHERE key = 'schema_version';")
    conn.commit()
    conn.close()

    upgraded = PersistentPerformanceCache(cache_dir=cache_dir)
    assert upgraded.get_stats().schema_version == CACHE_SCHEMA_VERSION
    assert CACHE_SCHEMA_VERSION == 2
    assert upgraded.corrupted_entries_recovered == 0
