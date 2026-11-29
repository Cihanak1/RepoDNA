"""Comparative Retrieval, Token Efficiency, and Latency Benchmark for RepoDNA v0.11.0.

Compares 4 fair, reproducible baselines on the exact same repositories, SHAs, and tasks:
  A. Naive repository file-order baseline
  B. Realistic lexical search baseline (token overlap over paths + symbol names)
  C. Existing v0.10.0 AgentContextBuilder (focused mode via SmartRetrievalEngine)
  D. v0.11.0 AgentIntelligenceService (hybrid BM25 + bounded PPR + token-budgeted compiler)

Reports dev and strictly held-out metrics separately, plus multi-budget compliance
(512, 1024, 2048, 4096, 8192), delta context savings, latency P50/P95, and peak RSS.
"""

from __future__ import annotations

import ctypes
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any


def _get_peak_rss_mb() -> float:
    if sys.platform == "win32":
        class _PMC(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        pmc = _PMC()
        pmc.cb = ctypes.sizeof(_PMC)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
            return round(pmc.PeakWorkingSetSize / (1024 * 1024), 2)
    return 0.0

from repodna.agent.deltas import build_delta_pack
from repodna.agent.models import ContextDeltaRequest
from repodna.agent.service import AgentIntelligenceService
from repodna.agent.task import split_code_tokens
from repodna.agent.token_budget import TokenCounter
from repodna.context.builder import AgentContextBuilder

ROOT = Path(__file__).resolve().parent.parent.parent
EXT_DIR = ROOT / "benchmarks" / "fixtures" / "external"
DATA_DIR = Path(__file__).resolve().parent
RESULTS_PATH = ROOT / "benchmarks" / "results" / "v011_agent_intelligence_benchmarks.json"


def _repo_path(name: str) -> Path:
    return ROOT if name == "repodna" else EXT_DIR / name


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _dcg(relevances: list[int]) -> float:
    return sum(rel / math.log2(idx + 2) for idx, rel in enumerate(relevances))


def _evaluate_ranking(
    predicted_files: list[str],
    required_files: list[str],
    k: int = 5,
) -> tuple[float, float, float, float]:
    """Returns (recall@k, precision@k, mrr, ndcg@k)."""
    if not required_files:
        return 1.0, 1.0, 1.0, 1.0
    req_set = {f.replace("\\", "/") for f in required_files}
    top_k = [f.replace("\\", "/") for f in predicted_files[:k]]
    hits = [1 if f in req_set else 0 for f in top_k]
    recall = sum(hits) / len(req_set)
    precision = sum(hits) / max(1, len(top_k))
    mrr = 0.0
    for idx, h in enumerate(hits, 1):
        if h:
            mrr = 1.0 / idx
            break
    ideal = [1] * min(len(req_set), k)
    ndcg = _dcg(hits) / max(1e-9, _dcg(ideal))
    return recall, precision, mrr, ndcg


def _baseline_naive(svc: AgentIntelligenceService, k: int = 5) -> list[str]:
    return sorted(f.id for f in svc.analysis.files)[:k]


def _baseline_lexical(svc: AgentIntelligenceService, task_text: str, k: int = 5) -> list[str]:
    q_toks = set(split_code_tokens(task_text))
    scored: list[tuple[int, str]] = []
    for f in svc.analysis.files:
        f_toks = set(split_code_tokens(f.id))
        for s in svc.indexer.find_by_file(f.id):
            f_toks.update(split_code_tokens(s.name))
        overlap = len(q_toks & f_toks)
        if overlap > 0:
            scored.append((overlap, f.id))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [fid for _, fid in scored[:k]]


def _baseline_v010(svc: AgentIntelligenceService, task_text: str, budget: int = 2048) -> tuple[list[str], int, int]:
    resp = AgentContextBuilder.build_context(
        analysis=svc.analysis,
        mode="focused",
        query=task_text,
        max_tokens=budget,
        indexer=svc.indexer,
    )
    files = [str(m.get("id", "")) for m in resp.relevant_modules]
    md = resp.as_markdown()
    toks = TokenCounter.count(md, target_model="generic").tokens
    return files, len(md.encode("utf-8")), toks


def _evaluate_split(
    tasks: list[dict[str, Any]],
    services: dict[str, AgentIntelligenceService],
) -> dict[str, Any]:
    metrics: dict[str, dict[str, list[float]]] = {
        b: defaultdict(list) for b in ("naive", "lexical", "v010_context", "v011_agent")
    }
    abstention_stats: dict[str, list[int]] = {
        b: [0, 0] for b in ("naive", "lexical", "v010_context", "v011_agent")  # [correct, total]
    }
    v011_ret_lat: list[float] = []
    v011_comp_lat: list[float] = []
    v011_ev_cov: list[float] = []
    v011_sym_recall: list[float] = []
    v011_false_ev = 0
    v011_total_ev = 0
    v010_tokens: list[int] = []
    v011_tokens: list[int] = []
    delta_full_tokens: list[int] = []
    delta_pack_tokens: list[int] = []

    for task in tasks:
        svc = services[task["repository"]]
        q = task["task"]
        req_files = task["required_relevant_files"]
        req_syms = task["required_relevant_symbols"]
        expect_abstain = bool(task.get("expect_abstain", False))

        # A. Naive
        naive_files = _baseline_naive(svc)
        # B. Lexical
        lex_files = _baseline_lexical(svc, q)
        # C. v0.10.0
        v010_files, _, v010_tok = _baseline_v010(svc, q, budget=2048)
        v010_tokens.append(v010_tok)
        # D. v0.11.0
        t0 = time.perf_counter()
        loc = svc.localize_task(q)
        v011_ret_lat.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        pack = svc.build_task_context(q, token_budget=2048, target_model="generic")
        v011_comp_lat.append((time.perf_counter() - t1) * 1000.0)
        v011_tokens.append(pack.budget.counted_tokens)

        v011_files = [c.file_id for c in loc.candidates]

        # Delta savings check on positive tasks
        if pack.blocks and not expect_abstain:
            known = [b.block_id for b in pack.blocks]
            hashes = {b.block_id: b.content_hash for b in pack.blocks}
            delta = build_delta_pack(
                pack,
                ContextDeltaRequest(
                    known_block_ids=known,
                    known_block_hashes=hashes,
                    previous_snapshot_id=pack.freshness.snapshot_id,
                ),
            )
            delta_full_tokens.append(delta.full_counted_tokens)
            delta_pack_tokens.append(delta.delta_counted_tokens)

        if expect_abstain:
            for bname, preds in (
                ("naive", naive_files),
                ("lexical", lex_files),
                ("v010_context", v010_files),
                ("v011_agent", v011_files),
            ):
                abstention_stats[bname][1] += 1
                if len(preds) == 0:
                    abstention_stats[bname][0] += 1
            continue

        # Positive task metrics
        for bname, preds in (
            ("naive", naive_files),
            ("lexical", lex_files),
            ("v010_context", v010_files),
            ("v011_agent", v011_files),
        ):
            rec, prec, mrr, ndcg = _evaluate_ranking(preds, req_files, k=5)
            metrics[bname]["recall_at_5"].append(rec)
            metrics[bname]["precision_at_5"].append(prec)
            metrics[bname]["mrr"].append(mrr)
            metrics[bname]["ndcg_at_5"].append(ndcg)

        # Symbol recall@5 for v0.11.0
        if req_syms:
            found_syms = {
                s_name
                for c in loc.candidates[:5]
                for s_name in c.matched_symbol_names
            }
            sym_hits = sum(1 for rs in req_syms if rs in found_syms)
            v011_sym_recall.append(sym_hits / len(req_syms))

        # Evidence coverage & false verified evidence rate
        v011_ev_cov.append(1.0 if len(pack.evidence) > 0 else 0.0)
        for ev in pack.evidence:
            v011_total_ev += 1
            if not ev.file_path or ev.line_start < 1:
                v011_false_ev += 1

    def _avg(xs: list[float]) -> float:
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    def _p(xs: list[float], pct: float) -> float:
        if not xs:
            return 0.0
        s = sorted(xs)
        idx = min(len(s) - 1, max(0, math.ceil(pct * len(s)) - 1))
        return round(s[idx], 2)

    baselines_summary = {}
    for bname in ("naive", "lexical", "v010_context", "v011_agent"):
        ab_ok, ab_tot = abstention_stats[bname]
        baselines_summary[bname] = {
            "file_recall_at_5": _avg(metrics[bname]["recall_at_5"]),
            "precision_at_5": _avg(metrics[bname]["precision_at_5"]),
            "mrr": _avg(metrics[bname]["mrr"]),
            "ndcg_at_5": _avg(metrics[bname]["ndcg_at_5"]),
            "abstention_accuracy": round(ab_ok / max(1, ab_tot), 4),
            "abstention_correct": ab_ok,
            "abstention_total": ab_tot,
        }

    return {
        "task_count": len(tasks),
        "positive_tasks": len(metrics["v011_agent"]["recall_at_5"]),
        "negative_tasks": abstention_stats["v011_agent"][1],
        "baselines": baselines_summary,
        "v011_symbol_recall_at_5": _avg(v011_sym_recall),
        "v011_evidence_coverage": _avg(v011_ev_cov),
        "v011_false_verified_evidence_rate": round(v011_false_ev / max(1, v011_total_ev), 4),
        "v010_avg_payload_tokens": round(statistics.mean(v010_tokens), 1) if v010_tokens else 0.0,
        "v011_avg_payload_tokens": round(statistics.mean(v011_tokens), 1) if v011_tokens else 0.0,
        "v011_delta_avg_full_tokens": round(statistics.mean(delta_full_tokens), 1) if delta_full_tokens else 0.0,
        "v011_delta_avg_delta_tokens": round(statistics.mean(delta_pack_tokens), 1) if delta_pack_tokens else 0.0,
        "v011_retrieval_latency_ms": {
            "p50": _p(v011_ret_lat, 0.50),
            "p95": _p(v011_ret_lat, 0.95),
        },
        "v011_compilation_latency_ms": {
            "p50": _p(v011_comp_lat, 0.50),
            "p95": _p(v011_comp_lat, 0.95),
        },
    }


def _evaluate_budgets(svc: AgentIntelligenceService, sample_tasks: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for b in (512, 1024, 2048, 4096, 8192):
        compliant = 0
        toks: list[int] = []
        completeness_vals: list[float] = []
        for q in sample_tasks:
            pack = svc.build_task_context(q, token_budget=b, target_model="generic")
            if pack.budget.budget_compliant:
                compliant += 1
            toks.append(pack.budget.counted_tokens)
            completeness_vals.append(pack.budget.completeness)
        out[str(b)] = {
            "compliance_rate": round(compliant / max(1, len(sample_tasks)), 4),
            "avg_counted_tokens": round(sum(toks) / max(1, len(toks)), 1),
            "avg_completeness": round(sum(completeness_vals) / max(1, len(completeness_vals)), 3),
        }
    return out


def main() -> int:
    dev_tasks = _load_jsonl(DATA_DIR / "dev_tasks.jsonl")
    held_out_tasks = _load_jsonl(DATA_DIR / "held_out_tasks.jsonl")

    repo_names = sorted({t["repository"] for t in [*dev_tasks, *held_out_tasks]})
    services: dict[str, AgentIntelligenceService] = {}
    for name in repo_names:
        t0 = time.perf_counter()
        services[name] = AgentIntelligenceService.from_target(
            _repo_path(name), include_quality=False, use_cache=True
        )
        print(
            f"[bench] indexed {name} ({len(services[name].analysis.files)} files) in {(time.perf_counter() - t0):.2f}s",
            flush=True,
        )

    dev_res = _evaluate_split(dev_tasks, services)
    held_out_res = _evaluate_split(held_out_tasks, services)
    budget_res = _evaluate_budgets(
        services["repodna"],
        [t["task"] for t in held_out_tasks if t["repository"] == "repodna" and not t["expect_abstain"]][:8],
    )
    peak_rss_mb = _get_peak_rss_mb()

    probe = TokenCounter.count("probe", target_model="generic")
    report = {
        "schema_version": "0.11.0",
        "repositories_evaluated": len(repo_names),
        "repository_list": repo_names,
        "tokenizer": {
            "name": probe.tokenizer_name,
            "version": probe.tokenizer_version,
            "exact_or_estimated": probe.exact_or_estimated.value,
            "safety_margin_pct": probe.safety_margin_pct,
        },
        "external_agent_ab_evaluation": "NOT VERIFIED — external agent evaluation unavailable",
        "peak_rss_mb": peak_rss_mb,
        "dev_split": dev_res,
        "held_out_split": held_out_res,
        "multi_budget_compliance": budget_res,
    }

    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
