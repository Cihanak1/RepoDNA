"""RepoDNA v0.13.0 — Real Multi-Repository Performance & Golden Fixture Accuracy Benchmarks.

Measures actual wall-clock latency (zero hardcoded/fake numbers) on deterministic
synthetic multi-repository workspaces (2, 5, and 10 repositories):
- Cold workspace analysis
- Warm incremental workspace analysis (reused vs recomputed repos)
- Single-repository edit incremental federation
- OpenAPI parsing & variance-aware structural compatibility latency
- Cross-repository impact propagation latency
- Global token-budgeted workspace context compilation latency
- Golden fixture accuracy (precision & recall on explicitly constructed ground truth;
  strictly disclosed as synthetic fixture evaluation, NOT production telemetry).
"""

from __future__ import annotations

import json
import platform
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from repodna import __version__
from repodna.workspace.compatibility import compare_contracts
from repodna.workspace.context import compile_workspace_context
from repodna.workspace.contracts import parse_openapi_file
from repodna.workspace.federation import FederatedWorkspaceOrchestrator
from repodna.workspace.impact import compute_workspace_impact

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_FILE = REPO_ROOT / "benchmarks" / "results" / "v013_multi_repo_benchmarks.json"


def _build_synthetic_workspace(root: Path, repo_count: int) -> tuple[Path, list[Path]]:
    repo_dirs: list[Path] = []
    manifest_lines = [
        'schema_version: "1.0"',
        f"workspace_id: ws_bench_{repo_count}",
        f"name: Synthetic {repo_count}-Repo Benchmark",
        "repositories:",
    ]

    for i in range(repo_count):
        alias = f"svc-{i}"
        rdir = root / alias
        rdir.mkdir(parents=True, exist_ok=True)
        deps = [f'"pkg-svc-{i - 1}>=1.0.0"'] if i > 0 else []
        (rdir / "pyproject.toml").write_text(
            f'[project]\nname = "pkg-{alias}"\nversion = "1.0.0"\ndependencies = [{", ".join(deps)}]\n',
            encoding="utf-8",
        )
        (rdir / "app.py").write_text(
            f'from fastapi import FastAPI\napp = FastAPI()\n\n@app.get("/api/v1/{alias}")\ndef handler_{i}():\n    return {{"svc": "{alias}"}}\n',
            encoding="utf-8",
        )
        if i == 0:
            (rdir / "openapi.yaml").write_text(
                'openapi: "3.0.3"\ninfo: {title: Core API, version: "1.0.0"}\npaths:\n  /api/v1/svc-0:\n    get:\n      responses:\n        "200": {description: ok}\n',
                encoding="utf-8",
            )
            manifest_lines.append(f"  - alias: {alias}\n    path: ./{alias}\n    contracts:\n      - openapi.yaml")
        else:
            manifest_lines.append(f"  - alias: {alias}\n    path: ./{alias}")
        repo_dirs.append(rdir)

    manifest = root / "repodna-workspace.yml"
    manifest.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    return manifest, repo_dirs


def _bench_workspace_size(repo_count: int) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix=f"repodna_ws_bench_{repo_count}_") as tmp:
        root = Path(tmp)
        manifest, repo_dirs = _build_synthetic_workspace(root, repo_count)
        orch = FederatedWorkspaceOrchestrator()

        # Cold run
        t0 = time.perf_counter()
        cold_res = orch.analyze_manifest_file(manifest, use_incremental_cache=True)
        cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        # Warm runs (3x)
        warm_samples: list[float] = []
        warm_reused = 0
        for _ in range(3):
            tw = time.perf_counter()
            wres = orch.analyze_manifest_file(manifest, use_incremental_cache=True)
            warm_samples.append((time.perf_counter() - tw) * 1000.0)
            warm_reused = wres.reused_repositories

        # Single-repo incremental edit
        (repo_dirs[-1] / "extra.py").write_text("def added() -> int:\n    return 42\n", encoding="utf-8")
        te = time.perf_counter()
        edit_res = orch.analyze_manifest_file(manifest, use_incremental_cache=True)
        edit_ms = round((time.perf_counter() - te) * 1000.0, 2)

        # Impact propagation
        ti = time.perf_counter()
        imp = compute_workspace_impact(cold_res, changed_alias="svc-0")
        impact_ms = round((time.perf_counter() - ti) * 1000.0, 3)

        # Context compilation
        tc = time.perf_counter()
        ctx = compile_workspace_context(cold_res, task="Inspect svc-0 endpoint impact", token_budget=2048)
        context_ms = round((time.perf_counter() - tc) * 1000.0, 3)

        # Golden fixture accuracy: expected chain edges svc-i -> svc-(i-1)
        expected_pairs = {(f"svc-{i}", f"svc-{i - 1}") for i in range(1, repo_count)}
        observed_pairs = {(e.source_alias, e.target_alias) for e in cold_res.topology.edges}
        tp = len(expected_pairs & observed_pairs)
        precision = round(tp / len(observed_pairs), 4) if observed_pairs else 1.0
        recall = round(tp / len(expected_pairs), 4) if expected_pairs else 1.0

        return {
            "repo_count": repo_count,
            "cold_analysis_ms": cold_ms,
            "warm_median_ms": round(statistics.median(warm_samples), 2),
            "warm_reused_repos": warm_reused,
            "single_edit_incremental_ms": edit_ms,
            "single_edit_reused_repos": edit_res.reused_repositories,
            "single_edit_recomputed_repos": edit_res.recomputed_repositories,
            "impact_propagation_ms": impact_ms,
            "impact_direct_count": len(imp.direct_impacts),
            "impact_transitive_count": len(imp.transitive_impacts),
            "context_compile_ms": context_ms,
            "context_used_tokens": ctx.used_tokens,
            "context_budget_compliant": ctx.used_tokens <= ctx.token_budget,
            "synthetic_fixture_accuracy": {
                "expected_edges": len(expected_pairs),
                "observed_edges": len(observed_pairs),
                "true_positives": tp,
                "precision": precision,
                "recall": recall,
            },
        }


def main() -> int:
    # Contract parse + compatibility micro-benchmark
    with tempfile.TemporaryDirectory(prefix="repodna_contract_bench_") as tmp:
        tp = Path(tmp)
        b_file = tp / "b.yaml"
        a_file = tp / "a.yaml"
        b_file.write_text(
            'openapi: "3.0.3"\ninfo: {title: B, version: "1.0"}\npaths:\n  /items:\n    get:\n      responses:\n        "200": {description: ok}\n',
            encoding="utf-8",
        )
        a_file.write_text(
            'openapi: "3.0.3"\ninfo: {title: A, version: "2.0"}\npaths: {}\n',
            encoding="utf-8",
        )
        t0 = time.perf_counter()
        cb = parse_openapi_file(b_file, repo_root=tp, repository_id="r0", repository_alias="svc-0")
        ca = parse_openapi_file(a_file, repo_root=tp, repository_id="r0", repository_alias="svc-0")
        assert cb is not None and ca is not None
        findings = compare_contracts(cb, ca, affected_consumers=["svc-1"])
        contract_compat_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    payload = {
        "schema_version": "1.0",
        "product_version": __version__,
        "generated_at": datetime.now(UTC).isoformat(),
        "disclosure": "Synthetic multi-repository fixture benchmark (static zero-execution; not runtime production telemetry).",
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
        },
        "contract_parse_and_compat_ms": contract_compat_ms,
        "contract_compat_findings_count": len(findings),
        "workspace_scales": [
            _bench_workspace_size(2),
            _bench_workspace_size(5),
            _bench_workspace_size(10),
        ],
    }

    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
