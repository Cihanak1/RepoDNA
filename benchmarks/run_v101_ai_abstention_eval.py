"""Final v1.0.1 independent held-out AI retrieval & negative-task abstention evaluation.

Evaluates RepoDNA's AgentIntelligenceService on a fresh held-out task set (positive + negative tasks)
across real local repositories without executing any target repository code.
"""

from __future__ import annotations

import json
import statistics
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from repodna import __version__
from repodna.agent.service import AgentIntelligenceService
from repodna.brain.indexer import SymbolIndexer
from repodna.core.analyzer import run_repository_analysis
from repodna.schemas.models import ScanRequest, SourceType

REPO_ROOT = Path(__file__).resolve().parents[1]


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def _evaluate_repo(
    repo_name: str,
    repo_path: Path,
    positive_tasks: list[tuple[str, set[str]]],
    negative_tasks: list[str],
) -> dict[str, Any]:
    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo_path)))
    indexer = SymbolIndexer(repo_path, analysis=analysis)
    indexer.index_all()
    svc = AgentIntelligenceService(analysis=analysis, indexer=indexer, repo_root=repo_path)

    recalls: list[float] = []
    precisions: list[float] = []
    mrrs: list[float] = []
    latencies: list[float] = []
    budget_compliant = 0
    total_pos = len(positive_tasks)

    for task_text, expected_files in positive_tasks:
        t0 = time.perf_counter()
        loc = svc.localize_task(task_text=task_text)
        pack = svc.build_task_context(task_text=task_text, token_budget=2048)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        if getattr(pack.budget, "counted_tokens", 0) <= getattr(pack.budget, "token_budget", 2048):
            budget_compliant += 1
        ranked = [c.file_id for c in loc.candidates[:5]]
        hits = [f for f in ranked if any(f.endswith(exp) for exp in expected_files)]
        recalls.append(1.0 if hits else 0.0)
        precisions.append(len(hits) / max(len(ranked), 1))
        rr = 0.0
        for idx, f in enumerate(ranked, start=1):
            if any(f.endswith(exp) for exp in expected_files):
                rr = 1.0 / idx
                break
        mrrs.append(rr)

    abstain_correct = 0
    abstain_details: list[dict[str, Any]] = []
    for neg_task in negative_tasks:
        t0 = time.perf_counter()
        loc = svc.localize_task(task_text=neg_task)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        abstained = bool(loc.abstained)
        if abstained:
            abstain_correct += 1
        abstain_details.append({"task": neg_task, "abstained": abstained, "reason": loc.abstention_reason})

    return {
        "repository": repo_name,
        "positive_tasks": total_pos,
        "negative_tasks": len(negative_tasks),
        "file_recall_at_5": round(sum(recalls) / max(total_pos, 1), 4),
        "precision_at_5": round(sum(precisions) / max(total_pos, 1), 4),
        "mrr": round(sum(mrrs) / max(total_pos, 1), 4),
        "abstention_correct": abstain_correct,
        "abstention_total": len(negative_tasks),
        "abstention_accuracy": round(abstain_correct / max(len(negative_tasks), 1), 4),
        "budget_compliance": round(budget_compliant / max(total_pos, 1), 4),
        "latency_p50_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
        "latency_p95_ms": round(sorted(latencies)[int(len(latencies) * 0.95) - 1], 2) if latencies else 0.0,
        "abstention_details": abstain_details,
    }


def main() -> int:
    payflow = REPO_ROOT / "benchmarks" / "fixtures" / "payflow"
    repos = [
        (
            "RepoDNA",
            REPO_ROOT,
            [
                ("Fix workspace manifest path authorization containment", {"workspace/manifest.py"}),
                ("Harden bounded YAML loader against alias expansion", {"security/safe_yaml.py"}),
                ("Update SQLite WAL cache recovery locking", {"performance/cache.py"}),
                ("Add sensitive file blocking to historical evidence reader", {"history/evidence.py"}),
                ("Fix plugin regex ReDoS structural validator", {"plugins/validator.py"}),
                ("Inspect progressive context expansion file safety", {"agent/expansion.py"}),
                ("Check live persistence sqlite quarantine logic", {"live/history.py"}),
                ("Review MCP server tool dispatch and allowed_roots", {"mcp/server.py"}),
            ],
            [
                "Configure Kubernetes Helm chart ingress TLS certificates",
                "Optimize CUDA tensor kernel memory coalescing on Hopper GPUs",
                "Fix iOS SwiftUI CoreData migration crash in Xcode storyboard",
                "Debug Terraform AWS EKS nodegroup autoscaling IAM role",
                "Resolve Unity C# shader compilation error in URP pipeline",
                "Tune Kafka consumer partition rebalance lag in ZooKeeper",
                "Fix Android Jetpack Compose RecyclerView paging glitch",
                "Patch Solidity ERC-721 smart contract reentrancy guard",
                "Diagnose PostgreSQL pgBouncer transaction pooling deadlock",
                "Update SAP ABAP BAPI invoice posting RFC destination",
            ],
        ),
        (
            "PayFlow",
            payflow,
            [
                ("Investigate JWT handler token verification bug", {"jwt_handler.py"}),
                ("Fix double entry ledger reconciliation mismatch", {"double_entry.py", "reconciliation.py"}),
                ("Debug payment webhook signature failure", {"webhook.py", "gateway.py"}),
                ("Check subscription invoicing calculation", {"invoicing.py", "subscription.py"}),
            ],
            [
                "Configure Kubernetes Helm chart ingress TLS certificates",
                "Optimize CUDA tensor kernel memory coalescing on Hopper GPUs",
                "Fix iOS SwiftUI CoreData migration crash in Xcode storyboard",
                "Patch Solidity ERC-721 smart contract reentrancy guard",
                "Update Blender Python rigging bone constraints",
            ],
        ),
    ]

    per_repo = [_evaluate_repo(name, path, pos, neg) for name, path, pos, neg in repos]
    total_pos = sum(r["positive_tasks"] for r in per_repo)
    total_neg = sum(r["negative_tasks"] for r in per_repo)
    total_abstain = sum(r["abstention_correct"] for r in per_repo)
    weighted_recall = sum(r["file_recall_at_5"] * r["positive_tasks"] for r in per_repo) / max(total_pos, 1)
    weighted_mrr = sum(r["mrr"] * r["positive_tasks"] for r in per_repo) / max(total_pos, 1)

    report = {
        "product_version": __version__,
        "commit_sha": _git_sha(),
        "generated_at": datetime.now(UTC).isoformat(),
        "external_agent_ab_evaluation": "NOT VERIFIED — external LLM agent A/B unavailable in local autonomous run",
        "aggregate": {
            "total_positive_tasks": total_pos,
            "total_negative_tasks": total_neg,
            "file_recall_at_5": round(weighted_recall, 4),
            "mrr": round(weighted_mrr, 4),
            "abstention_correct": total_abstain,
            "abstention_total": total_neg,
            "abstention_accuracy": round(total_abstain / max(total_neg, 1), 4),
            "meets_80pct_abstention_target": (total_abstain / max(total_neg, 1)) >= 0.80,
        },
        "repositories": per_repo,
    }

    out_path = REPO_ROOT / "benchmarks" / "results" / "v101_ai_retrieval_abstention.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["aggregate"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
