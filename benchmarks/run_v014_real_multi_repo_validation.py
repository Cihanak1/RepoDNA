"""RepoDNA v0.14.0 — Real Interconnected Open-Source Multi-Repository Validation.

Clones 3 genuinely related open-source Python repositories from the Pallets ecosystem
at pinned immutable Git tags/commits into a temporary directory (zero target code execution):
  - pallets/markupsafe (provides `MarkupSafe`)
  - pallets/jinja (provides `Jinja2`, explicitly depends on `MarkupSafe` in pyproject.toml)
  - pallets/flask (provides `Flask`, explicitly depends on `Jinja2` in pyproject.toml)

Measures real package resolution, verified/candidate edge extraction, cross-repository
impact propagation (`markupsafe -> jinja -> flask`), global token-budgeted agent context,
and wall-clock latency. Saves raw JSON evidence to:
  benchmarks/results/v014_real_multi_repo_validation.json
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from repodna import __version__
from repodna.workspace.context import compile_workspace_context
from repodna.workspace.federation import FederatedWorkspaceOrchestrator
from repodna.workspace.impact import compute_workspace_impact

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_FILE = REPO_ROOT / "benchmarks" / "results" / "v014_real_multi_repo_validation.json"

REAL_REPOS = [
    ("markupsafe", "https://github.com/pallets/markupsafe.git", "3.0.2"),
    ("jinja", "https://github.com/pallets/jinja.git", "3.1.5"),
    ("flask", "https://github.com/pallets/flask.git", "3.1.0"),
]


def _clone_pinned(url: str, tag: str, dest: Path) -> str:
    subprocess.run(
        ["git", "clone", "--depth", "1", "--branch", tag, url, str(dest)],
        check=True,
        capture_output=True,
        text=True,
    )
    sha = subprocess.run(
        ["git", "-C", str(dest), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return sha


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="repodna_real_multirepo_") as tmp:
        base = Path(tmp)
        pinned_shas: dict[str, str] = {}
        for alias, url, tag in REAL_REPOS:
            pinned_shas[alias] = _clone_pinned(url, tag, base / alias)

        manifest = base / "repodna-workspace.yml"
        manifest.write_text(
            """schema_version: "1.0"
workspace_id: ws_pallets_real_oss
name: Pallets Real OSS Ecosystem (MarkupSafe + Jinja2 + Flask)
repositories:
  - alias: markupsafe
    path: ./markupsafe
    role: library
  - alias: jinja
    path: ./jinja
    role: library
  - alias: flask
    path: ./flask
    role: framework
policies:
  - rule_id: NO_CIRCULAR_REPOS
    kind: no_circular_repo_dependencies
    severity: critical
    title: No circular repository dependencies in Pallets core stack
""",
            encoding="utf-8",
        )

        orch = FederatedWorkspaceOrchestrator()
        t0 = time.perf_counter()
        cold_res = orch.analyze_manifest_file(manifest, use_incremental_cache=True)
        cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        t1 = time.perf_counter()
        warm_res = orch.analyze_manifest_file(manifest, use_incremental_cache=True)
        warm_ms = round((time.perf_counter() - t1) * 1000.0, 2)

        t_imp = time.perf_counter()
        impact = compute_workspace_impact(cold_res, changed_alias="markupsafe")
        impact_ms = round((time.perf_counter() - t_imp) * 1000.0, 3)

        t_ctx = time.perf_counter()
        ctx = compile_workspace_context(
            cold_res,
            task="Trace how MarkupSafe escaping flows into Jinja2 templates and Flask responses",
            token_budget=2048,
        )
        context_ms = round((time.perf_counter() - t_ctx) * 1000.0, 3)

        expected_pairs = {("flask", "jinja"), ("jinja", "markupsafe")}
        observed_pairs = {(e.source_alias, e.target_alias) for e in cold_res.topology.edges}
        tp = len(expected_pairs & observed_pairs)
        precision = round(tp / len(observed_pairs), 4) if observed_pairs else 0.0
        recall = round(tp / len(expected_pairs), 4) if expected_pairs else 0.0

        payload = {
            "schema_version": "1.0",
            "product_version": __version__,
            "generated_at": datetime.now(UTC).isoformat(),
            "benchmark_kind": "real_interconnected_open_source_repositories",
            "environment": {
                "python": sys.version.split()[0],
                "platform": platform.platform(),
            },
            "repositories": [
                {
                    "alias": alias,
                    "repo_url": url,
                    "pinned_tag": tag,
                    "immutable_sha": pinned_shas[alias],
                }
                for alias, url, tag in REAL_REPOS
            ],
            "metrics": {
                "available_repos": cold_res.snapshot.available_count,
                "total_files_analyzed": sum(r.total_files for r in cold_res.snapshot.repositories),
                "packages_extracted": len(cold_res.packages),
                "edges_discovered": len(cold_res.topology.edges),
                "edge_pairs": sorted(list(observed_pairs)),
                "policy_verdict": cold_res.policy_report.verdict.value,
                "cold_analysis_ms": cold_ms,
                "warm_analysis_ms": warm_ms,
                "warm_reused_repos": warm_res.reused_repositories,
                "impact_from_markupsafe_ms": impact_ms,
                "impact_direct_aliases": sorted([i.repository_alias for i in impact.direct_impacts]),
                "impact_transitive_aliases": sorted([i.repository_alias for i in impact.transitive_impacts]),
                "context_compile_ms": context_ms,
                "context_used_tokens": ctx.used_tokens,
                "context_budget_compliant": ctx.used_tokens <= ctx.token_budget,
                "ground_truth_expected_edges": sorted(list(expected_pairs)),
                "true_positives": tp,
                "precision": precision,
                "recall": recall,
            },
        }

        RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        RESULTS_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
