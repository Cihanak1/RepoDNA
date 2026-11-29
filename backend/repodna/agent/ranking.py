"""Hybrid Lexical (BM25) + Bounded Graph Relevance (Personalized PageRank) for Agent Localization.

Design guarantees:
- Exact file paths and AST symbol names strictly outrank comment/docstring matches.
- Verified AST reference edges carry higher weight than candidate edges.
- Hub damping prevents task-unrelated architectural hubs from dominating unrelated tasks.
- Bounded graph traversal (MAX_GRAPH_HOPS, MAX_GRAPH_NODES) prevents runaway expansion.
- Scores are deterministic relevance weights (NOT probabilities); tie-breaks are stable.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from repodna.agent.models import (
    MAX_GRAPH_HOPS,
    MAX_GRAPH_NODES,
    AgentTask,
)
from repodna.agent.task import normalize_turkish_fold, split_code_tokens
from repodna.brain.indexer import SymbolIndexer
from repodna.brain.models import SymbolDefinition
from repodna.brain.retrieval import SYNONYM_MAP
from repodna.schemas.models import AnalysisResult, FileNode

# Edge weights: verified AST edges strictly outweigh candidate heuristic edges
VERIFIED_EDGE_WEIGHT = 1.0
CANDIDATE_EDGE_WEIGHT = 0.35
IMPORT_EDGE_WEIGHT = 0.75


@dataclass(frozen=True)
class BM25Index:
    """Lightweight deterministic BM25 index over repository file paths and AST symbol names."""

    doc_tokens: dict[str, list[str]]
    doc_freq: dict[str, int]
    avg_doc_len: float
    total_docs: int

    @classmethod
    def build(
        cls,
        files_by_id: dict[str, FileNode],
        indexer: SymbolIndexer,
    ) -> BM25Index:
        doc_tokens: dict[str, list[str]] = {}
        doc_freq: dict[str, int] = defaultdict(int)
        all_ids = sorted(set(files_by_id.keys()) | set(indexer._symbols_by_file.keys()))

        total_len = 0
        for fid in all_ids:
            tokens: list[str] = []
            # Path tokens (weighted x2 by repetition for path specificity)
            path_toks = split_code_tokens(fid)
            tokens.extend(path_toks)
            tokens.extend(path_toks)
            # AST symbol tokens (weighted x2; docstrings are NOT added to prevent misleading comment hijacking)
            for sym in indexer.find_by_file(fid):
                sym_toks = split_code_tokens(sym.name)
                tokens.extend(sym_toks)
                tokens.extend(sym_toks)
                if sym.qualified_name and sym.qualified_name != sym.name:
                    tokens.extend(split_code_tokens(sym.qualified_name))
            doc_tokens[fid] = tokens
            total_len += len(tokens)
            for unique_tok in set(tokens):
                doc_freq[unique_tok] += 1

        total_docs = max(1, len(all_ids))
        avg_len = max(1.0, total_len / total_docs)
        return cls(
            doc_tokens=doc_tokens,
            doc_freq=dict(doc_freq),
            avg_doc_len=avg_len,
            total_docs=total_docs,
        )

    def score(self, file_id: str, query_terms: list[str], k1: float = 1.2, b: float = 0.75) -> float:
        """Computes Okapi BM25 relevance score for a file against normalized query terms."""
        tokens = self.doc_tokens.get(file_id)
        if not tokens or not query_terms:
            return 0.0
        tf_map: dict[str, int] = defaultdict(int)
        for tok in tokens:
            tf_map[tok] += 1
        doc_len = len(tokens)
        score = 0.0
        for term in set(query_terms):
            tf = tf_map.get(term, 0)
            if tf == 0:
                continue
            df = self.doc_freq.get(term, 0)
            idf = math.log(1.0 + (self.total_docs - df + 0.5) / (df + 0.5))
            denom = tf + k1 * (1.0 - b + b * (doc_len / self.avg_doc_len))
            score += idf * ((tf * (k1 + 1.0)) / max(1e-9, denom))
        return round(score, 4)


@dataclass
class GraphPropagationResult:
    """Bounded Personalized PageRank / multi-hop graph relevance output."""

    scores: dict[str, float]
    verified_boosts: dict[str, float]
    candidate_boosts: dict[str, float]
    nodes_visited: int
    hops_used: int


def compute_bounded_graph_relevance(
    seed_scores: dict[str, float],
    analysis: AnalysisResult,
    indexer: SymbolIndexer,
    max_hops: int = 2,
    max_nodes: int = MAX_GRAPH_NODES,
    damping: float = 0.72,
) -> GraphPropagationResult:
    """Runs bounded task-seeded Personalized PageRank / multi-hop propagation.

    - Strictly respects max_hops (<= MAX_GRAPH_HOPS) and max_nodes (<= MAX_GRAPH_NODES).
    - Separates verified AST reference edges from candidate edges.
    - Applies inverse-degree normalization so high-degree unrelated hubs do not absorb mass.
    """
    bounded_hops = max(0, min(max_hops, MAX_GRAPH_HOPS))
    bounded_nodes = max(1, min(max_nodes, MAX_GRAPH_NODES))
    if not seed_scores or bounded_hops == 0:
        return GraphPropagationResult(
            scores={},
            verified_boosts={},
            candidate_boosts={},
            nodes_visited=len(seed_scores),
            hops_used=0,
        )

    files_by_id: dict[str, FileNode] = {f.id: f for f in analysis.files}

    # Build bounded adjacency list around top seeds via BFS up to bounded_hops
    # Edge structure: src -> list[(dst, weight, is_verified_symbol_edge)]
    adj: dict[str, list[tuple[str, float, bool]]] = defaultdict(list)

    # Pre-index verified & candidate symbol references per file
    sym_edges: dict[str, list[tuple[str, float, bool]]] = defaultdict(list)
    for fid, syms in indexer._symbols_by_file.items():
        for sym in syms:
            for ref in sym.verified_references:
                tgt = ref.target_file_path
                if tgt and tgt != fid and tgt in files_by_id:
                    sym_edges[fid].append((tgt, VERIFIED_EDGE_WEIGHT, True))
                    sym_edges[tgt].append((fid, VERIFIED_EDGE_WEIGHT * 0.8, True))
            for ref in sym.candidate_references:
                tgt = ref.target_file_path
                if tgt and tgt != fid and tgt in files_by_id:
                    sym_edges[fid].append((tgt, CANDIDATE_EDGE_WEIGHT, False))

    # Top seeds normalized as personalization vector
    sorted_seeds = sorted(seed_scores.items(), key=lambda kv: (-kv[1], kv[0]))[:12]
    total_seed_mass = sum(max(0.0, s) for _, s in sorted_seeds) or 1.0
    personalization: dict[str, float] = {
        fid: max(0.0, sc) / total_seed_mass for fid, sc in sorted_seeds
    }

    visited: set[str] = set(personalization.keys())
    frontier: set[str] = set(personalization.keys())
    hops_executed = 0

    for _ in range(bounded_hops):
        if not frontier or len(visited) >= bounded_nodes:
            break
        hops_executed += 1
        next_frontier: set[str] = set()
        for fid in sorted(frontier):
            node = files_by_id.get(fid)
            neighbors: list[tuple[str, float, bool]] = []
            if node is not None:
                for imp in node.imports_internal:
                    if imp in files_by_id and imp != fid:
                        neighbors.append((imp, IMPORT_EDGE_WEIGHT, True))
                for dep in node.imported_by:
                    if dep in files_by_id and dep != fid:
                        neighbors.append((dep, IMPORT_EDGE_WEIGHT * 0.85, True))
            neighbors.extend(sym_edges.get(fid, []))

            # Deduplicate neighbor keeping highest weight
            best_by_nbr: dict[str, tuple[float, bool]] = {}
            for nbr, w, is_ver in neighbors:
                prev = best_by_nbr.get(nbr)
                if prev is None or w > prev[0]:
                    best_by_nbr[nbr] = (w, is_ver)

            for nbr, (w, is_ver) in sorted(best_by_nbr.items()):
                if nbr not in visited:
                    if len(visited) >= bounded_nodes:
                        break
                    visited.add(nbr)
                    next_frontier.add(nbr)
                adj[fid].append((nbr, w, is_ver))
        frontier = next_frontier

    # Power iterations of Personalized PageRank on the bounded subgraph
    ranks: dict[str, float] = {fid: personalization.get(fid, 0.0) for fid in visited}
    verified_contrib: dict[str, float] = defaultdict(float)
    candidate_contrib: dict[str, float] = defaultdict(float)

    iterations = min(8, bounded_hops * 3 + 2)
    for _ in range(iterations):
        new_ranks: dict[str, float] = {
            fid: (1.0 - damping) * personalization.get(fid, 0.0) for fid in visited
        }
        for src in sorted(visited):
            src_rank = ranks.get(src, 0.0)
            if src_rank <= 0.0:
                continue
            out_edges = adj.get(src, [])
            if not out_edges:
                continue
            total_w = sum(w for _, w, _ in out_edges) or 1.0
            for dst, w, is_ver in out_edges:
                if dst not in new_ranks:
                    continue
                delta = damping * src_rank * (w / total_w)
                new_ranks[dst] += delta
                if is_ver:
                    verified_contrib[dst] += delta
                else:
                    candidate_contrib[dst] += delta
        ranks = new_ranks

    # Scale PPR mass into interpretable bounded boost points (0..18)
    scaled_scores: dict[str, float] = {}
    scaled_verified: dict[str, float] = {}
    scaled_candidate: dict[str, float] = {}
    for fid, raw_r in ranks.items():
        if fid in personalization:
            continue  # Seeds already hold direct lexical/symbol score
        # Apply gentle hub damping for high fan-in modules that were not direct seeds
        node = files_by_id.get(fid)
        hub_factor = 0.65 if (node and node.is_hub) else 1.0
        boost = min(18.0, round(raw_r * 85.0 * hub_factor, 3))
        if boost > 0.05:
            scaled_scores[fid] = boost
            v_mass = verified_contrib.get(fid, 0.0)
            c_mass = candidate_contrib.get(fid, 0.0)
            total_mass = v_mass + c_mass
            if total_mass > 0:
                scaled_verified[fid] = round(boost * (v_mass / total_mass), 3)
                scaled_candidate[fid] = round(boost * (c_mass / total_mass), 3)

    return GraphPropagationResult(
        scores=scaled_scores,
        verified_boosts=scaled_verified,
        candidate_boosts=scaled_candidate,
        nodes_visited=len(visited),
        hops_used=hops_executed,
    )


def expand_task_terms(task: AgentTask) -> tuple[list[str], set[str]]:
    """Returns (literal_terms, expanded_terms_with_synonyms) for a normalized AgentTask."""
    literal = list(dict.fromkeys(task.search_terms))
    expanded: set[str] = set(literal)
    for term in literal:
        if term in SYNONYM_MAP:
            expanded.update(SYNONYM_MAP[term])
    for sym in task.symbol_names:
        folded = normalize_turkish_fold(sym)
        if folded:
            expanded.add(folded)
        for sub in split_code_tokens(sym):
            expanded.add(sub)
    return literal, expanded


def score_symbol_match(
    sym: SymbolDefinition,
    task: AgentTask,
    literal_terms: list[str],
) -> tuple[float, list[str]]:
    """Scores an individual AST symbol against task symbol names, qualified names, and terms."""
    score = 0.0
    reasons: list[str] = []
    sym_name_low = normalize_turkish_fold(sym.name)
    sym_qual_low = normalize_turkish_fold(sym.qualified_name or sym.name)
    sym_tokens = set(split_code_tokens(sym.name))

    # 1. Exact qualified name match (highest precision)
    for qn in task.qualified_names:
        qn_low = normalize_turkish_fold(qn)
        if sym_qual_low == qn_low or sym_qual_low.endswith(f".{qn_low}") or sym_qual_low.endswith(f"::{qn_low}"):
            score += 42.0
            reasons.append(f"Exact qualified symbol match: {sym.qualified_name}")
            break

    # 2. Exact symbol name match
    for req_sym in task.symbol_names:
        req_low = normalize_turkish_fold(req_sym)
        if sym_name_low == req_low:
            score += 36.0
            reasons.append(f"Exact AST symbol match: {sym.name}")
            break
        if len(req_low) >= 4 and req_low in sym_name_low:
            score += 14.0
            reasons.append(f"Partial AST symbol match: {sym.name}")
            break

    # 3. Identifier token overlap
    matched_toks = [t for t in literal_terms if t in sym_tokens and len(t) >= 2]
    if matched_toks:
        score += min(20.0, len(matched_toks) * 5.5)
        reasons.append(f"Symbol token overlap: {', '.join(matched_toks[:3])}")

    # 4. Exported symbol tie-breaker (small, never overwhelms exact match)
    if score > 0 and sym.is_exported:
        score += 1.5

    return round(score, 3), reasons
