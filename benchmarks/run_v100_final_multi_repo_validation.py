"""RepoDNA v1.0.0 — Expanded Real Interconnected Open-Source Multi-Repository Validation.

Validates 2 distinct, genuinely interconnected open-source Python ecosystems at pinned
immutable Git tags (zero target code execution):
  1. Pallets Stack: pallets/markupsafe@3.0.2 + pallets/jinja@3.1.5 + pallets/flask@3.1.0
  2. Encode HTTP Stack: encode/httpcore@1.0.7 + encode/httpx@0.28.1 (httpx depends on httpcore)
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
from repodna.workspace.federation import FederatedWorkspaceOrchestrator
from repodna.workspace.impact import compute_workspace_impact

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_FILE = REPO_ROOT / "benchmarks" / "results" / "v100_real_multi_repo_validation.json"

STACKS = [
    {
        "stack_id": "pallets_core",
        "name": "Pallets Core Stack (MarkupSafe + Jinja2 + Flask)",
        "repos": [
            ("markupsafe", "https://github.com/pallets/markupsafe.git", "3.0.2"),
            ("jinja", "https://github.com/pallets/jinja.git", "3.1.5"),
            ("flask", "https://github.com/pallets/flask.git", "3.1.0"),
        ],
        "expected_edges": [("flask", "jinja"), ("jinja", "markupsafe")],
        "impact_root": "markupsafe",
    },
    {
        "stack_id": "encode_http",
        "name": "Encode HTTP Stack (HTTPCore + HTTPX)",
        "repos": [
            ("httpcore", "https://github.com/encode/httpcore.git", "1.0.7"),
            ("httpx", "https://github.com/encode/httpx.git", "0.28.1"),
        ],
        "expected_edges": [("httpx", "httpcore")],
        "impact_root": "httpcore",
    },
]


def _clone_pinned(url: str, tag: str, dest: Path) -> str:
    subprocess.run(
        ["git", "clone", "--depth", "1", "--branch", tag, url, str(dest)],
        check=True,
        capture_output=True,
        text=True,
    )
    return subprocess.run(
        ["git", "-C", str(dest), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _validate_stack(stack: dict[str, object]) -> dict[str, object]:
    repos = stack["repos"]
    assert isinstance(repos, list)
    expected = set(stack["expected_edges"])  # type: ignore[arg-type]
    with tempfile.TemporaryDirectory(prefix=f"repodna_v100_{stack['stack_id']}_") as tmp:
        base = Path(tmp)
        repo_meta = []
        manifest_lines = [
            'schema_version: "1.0"',
            f"workspace_id: ws_{stack['stack_id']}",
            f"name: {stack['name']}",
            "repositories:",
        ]
        for alias, url, tag in repos:
            sha = _clone_pinned(url, tag, base / alias)
            repo_meta.append({"alias": alias, "url": url, "tag": tag, "immutable_sha": sha})
            manifest_lines.append(f"  - alias: {alias}\n    path: ./{alias}")

        manifest = base / "repodna-workspace.yml"
        manifest.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")

        orch = FederatedWorkspaceOrchestrator()
        t0 = time.perf_counter()
        cold = orch.analyze_manifest_file(manifest, use_incremental_cache=True)
        cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        t1 = time.perf_counter()
        warm = orch.analyze_manifest_file(manifest, use_incremental_cache=True)
        warm_ms = round((time.perf_counter() - t1) * 1000.0, 2)

        impact = compute_workspace_impact(cold, changed_alias=str(stack["impact_root"]))
        observed = {(e.source_alias, e.target_alias) for e in cold.topology.edges}
        tp = len(expected & observed)
        precision = round(tp / len(observed), 4) if observed else 0.0
        recall = round(tp / len(expected), 4) if expected else 0.0

        return {
            "stack_id": stack["stack_id"],
            "name": stack["name"],
            "repositories": repo_meta,
            "total_files_analyzed": sum(r.total_files for r in cold.snapshot.repositories),
            "cold_ms": cold_ms,
            "warm_ms": warm_ms,
            "warm_reused_repos": warm.reused_repositories,
            "observed_edges": sorted(list(observed)),
            "expected_edges": sorted(list(expected)),
            "precision": precision,
            "recall": recall,
            "impact_direct": sorted([i.repository_alias for i in impact.direct_impacts]),
            "impact_transitive": sorted([i.repository_alias for i in impact.transitive_impacts]),
        }


def main() -> int:
    results = [_validate_stack(s) for s in STACKS]
    payload = {
        "schema_version": "1.0",
        "product_version": __version__,
        "generated_at": datetime.now(UTC).isoformat(),
        "environment": {"python": sys.version.split()[0], "platform": platform.platform()},
        "stacks": results,
    }
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
