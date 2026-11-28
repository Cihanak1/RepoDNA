"""Dependency graph engine: Tarjan SCC, integer-indexed Johnson cycle finder, fan-in/out & topology metrics."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from repodna.schemas.models import (
    CycleGroup,
    DependencyEdge,
    FileNode,
    GraphMetrics,
    LanguageSupportLevel,
    SeverityLevel,
)


@dataclass
class GraphIndex:
    """Compact integer-indexed adjacency structure for fast SCC partitioning and traversal."""

    nodes: list[str]
    node_to_idx: dict[str, int]
    adj_idx: list[list[int]]
    rev_adj_idx: list[list[int]]
    scc_by_node: dict[str, int] = field(default_factory=dict)

    @classmethod
    def build(cls, sorted_nodes: list[str], edge_pairs: list[tuple[str, str]]) -> GraphIndex:
        n = len(sorted_nodes)
        node_to_idx = {nid: i for i, nid in enumerate(sorted_nodes)}
        adj_idx: list[list[int]] = [[] for _ in range(n)]
        rev_adj_idx: list[list[int]] = [[] for _ in range(n)]
        for src, dst in edge_pairs:
            u = node_to_idx.get(src)
            v = node_to_idx.get(dst)
            if u is not None and v is not None and u != v:
                adj_idx[u].append(v)
                rev_adj_idx[v].append(u)
        return cls(
            nodes=sorted_nodes,
            node_to_idx=node_to_idx,
            adj_idx=adj_idx,
            rev_adj_idx=rev_adj_idx,
        )

    def reverse_closure(self, seeds: set[str]) -> set[str]:
        """Compute transitive reverse dependents of `seeds` via integer-indexed BFS."""
        visited_idx: set[int] = set()
        queue: deque[int] = deque()
        for s in seeds:
            idx = self.node_to_idx.get(s)
            if idx is not None and idx not in visited_idx:
                visited_idx.add(idx)
                queue.append(idx)
        while queue:
            curr = queue.popleft()
            for prv in self.rev_adj_idx[curr]:
                if prv not in visited_idx:
                    visited_idx.add(prv)
                    queue.append(prv)
        return {self.nodes[i] for i in visited_idx}

ENTRYPOINT_FILENAMES = {
    "main.py",
    "app.py",
    "cli.py",
    "__init__.py",
    "__main__.py",
    "manage.py",
    "conftest.py",
    "setup.py",
    "index.ts",
    "index.tsx",
    "index.js",
    "index.jsx",
    "main.ts",
    "main.tsx",
    "main.js",
    "main.go",
    "main.rs",
    "lib.rs",
    "vite.config.ts",
    "playwright.config.ts",
}


def build_dependency_graph(
    files: list[FileNode],
    raw_edges: list[tuple[str, str, list[str], int]],
) -> tuple[list[DependencyEdge], list[CycleGroup], GraphMetrics]:
    """
    Compute directed dependency graph, node topological metrics, and circular dependencies.

    Args:
        files: List of FileNode objects (mutated in-place with fan_in, fan_out, instability, cycle flags).
        raw_edges: List of (source_id, target_id, imported_names, line_number).
    """
    node_map: dict[str, FileNode] = {f.id: f for f in files}

    # Deduplicate edges between the same (source, target) pair while aggregating imported symbol names
    edge_agg: dict[tuple[str, str], tuple[set[str], int]] = {}
    for src, dst, names, line in raw_edges:
        if src not in node_map or dst not in node_map or src == dst:
            continue
        key = (src, dst)
        if key not in edge_agg:
            edge_agg[key] = (set(names), line)
        else:
            existing_names, existing_line = edge_agg[key]
            existing_names.update(names)
            edge_agg[key] = (existing_names, min(existing_line, line))

    sorted_nodes = sorted(node_map.keys())
    sorted_edge_pairs = sorted(edge_agg.keys())
    g_index = GraphIndex.build(sorted_nodes, sorted_edge_pairs)

    adj: dict[str, list[str]] = defaultdict(list)
    rev_adj: dict[str, list[str]] = defaultdict(list)
    for src, dst in sorted_edge_pairs:
        adj[src].append(dst)
        rev_adj[dst].append(src)

    # Find Strongly Connected Components via integer-indexed iterative Tarjan's algorithm
    sccs = _tarjan_scc_indexed(g_index)
    cyclic_sccs = [comp for comp in sccs if len(comp) > 1]

    # Extract deterministic elementary cycles within each non-trivial SCC
    # with explicit max_total_cycles, per-SCC max_cycles, operation budget, and timeout
    max_total_cycles = 100
    max_cycles_per_scc = 25
    max_ops_per_scc = 25000
    max_time_per_scc_sec = 0.75

    cycles: list[CycleGroup] = []
    edge_in_cycle: set[tuple[str, str]] = set()
    node_to_cycles: dict[str, list[str]] = defaultdict(list)
    truncation_reasons: list[str] = []

    cycle_counter = 1
    for scc in cyclic_sccs:
        scc_set = set(scc)
        remaining_cap = max(0, max_total_cycles - len(cycles))
        if remaining_cap == 0:
            truncation_reasons.append(f"Reached global cycle reporting cap ({max_total_cycles} cycles).")
            found_cycles: list[list[str]] = []
        else:
            found_cycles, scc_trunc_reason = _extract_cycles_in_scc(
                sorted(scc),
                scc_set,
                adj,
                max_cycles=min(max_cycles_per_scc, remaining_cap),
                max_ops=max_ops_per_scc,
                timeout_sec=max_time_per_scc_sec,
            )
            if scc_trunc_reason:
                truncation_reasons.append(scc_trunc_reason)

        for cyc_nodes in found_cycles:
            cid = f"CYCLE-{cycle_counter:03d}"
            cycle_counter += 1
            length = len(cyc_nodes) - 1
            severity = SeverityLevel.CRITICAL if length >= 3 else SeverityLevel.WARNING
            chain_str = " → ".join(cyc_nodes)
            cycles.append(
                CycleGroup(
                    id=cid,
                    nodes=cyc_nodes,
                    length=length,
                    severity=severity,
                    description=f"Circular dependency chain of {length} modules: {chain_str}",
                )
            )
            for i in range(length):
                u, v = cyc_nodes[i], cyc_nodes[i + 1]
                edge_in_cycle.add((u, v))
                if cid not in node_to_cycles[u]:
                    node_to_cycles[u].append(cid)

        # Ensure every node in a cyclic SCC is marked even if cycle cap or budget was hit
        fallback_cid = f"CYCLE-SCC-{cycle_counter:03d}"
        for u in scc:
            for v in adj.get(u, []):
                if v in scc_set:
                    edge_in_cycle.add((u, v))
            if not node_to_cycles[u]:
                node_to_cycles[u].append(fallback_cid)

    edges: list[DependencyEdge] = []
    for (src, dst), (names_set, line_no) in sorted(edge_agg.items()):
        edges.append(
            DependencyEdge(
                id=f"{src}->{dst}",
                source=src,
                target=dst,
                import_names=sorted(names_set)[:15],
                line=line_no,
                in_cycle=(src, dst) in edge_in_cycle,
            )
        )

    # Populate FileNode metrics
    max_fan_in = 0
    max_fan_out = 0
    instability_sum = 0.0
    instability_count = 0
    orphan_count = 0
    hub_count = 0

    for f in files:
        imports_out = sorted(adj.get(f.id, []))
        imports_in = sorted(rev_adj.get(f.id, []))
        f.imports_internal = imports_out
        f.imported_by = imports_in
        f.fan_out = len(imports_out)
        f.fan_in = len(imports_in)
        max_fan_in = max(max_fan_in, f.fan_in)
        max_fan_out = max(max_fan_out, f.fan_out)

        total_deg = f.fan_in + f.fan_out
        if total_deg > 0:
            f.instability = round(f.fan_out / total_deg, 3)
            instability_sum += f.instability
            instability_count += 1
        else:
            f.instability = 0.0

        f.cycle_ids = node_to_cycles.get(f.id, [])
        f.in_cycle = len(f.cycle_ids) > 0

        # Hub threshold: high total coupling (fan_in + fan_out >= 6 or fan_in >= 4)
        f.is_hub = (f.fan_in >= 4) or (total_deg >= 6)
        if f.is_hub:
            hub_count += 1

        # Orphan: full_ast code file with 0 internal edges and not a known entrypoint/test.
        # partial_static files (e.g. C#, Java) do not have full AST cross-file import resolution
        # and must not be falsely flagged as unreferenced orphans.
        is_test = "test" in f.id.lower() or "spec" in f.id.lower()
        is_entry = f.name.lower() in ENTRYPOINT_FILENAMES
        if (
            f.support_level == LanguageSupportLevel.FULL_AST
            and total_deg == 0
            and not is_test
            and not is_entry
        ):
            f.is_orphan = True
            orphan_count += 1
        else:
            f.is_orphan = False

    # Connected components (weakly connected among all nodes) via integer-indexed BFS
    components = _count_weak_components_indexed(g_index)
    n_nodes = len(files)
    n_edges = len(edges)
    density = round(n_edges / (n_nodes * (n_nodes - 1)), 4) if n_nodes > 1 else 0.0
    avg_instability = round(instability_sum / instability_count, 3) if instability_count > 0 else 0.0

    unique_trunc = list(dict.fromkeys(truncation_reasons))
    metrics = GraphMetrics(
        total_nodes=n_nodes,
        total_edges=n_edges,
        connected_components=components,
        scc_count=len(cyclic_sccs),
        cycle_count=len(cycles),
        nodes_in_cycles=sum(1 for f in files if f.in_cycle),
        cycles_truncated=len(unique_trunc) > 0,
        cycle_truncation_reason="; ".join(unique_trunc) if unique_trunc else None,
        orphan_files_count=orphan_count,
        hub_files_count=hub_count,
        max_fan_in=max_fan_in,
        max_fan_out=max_fan_out,
        average_instability=avg_instability,
        graph_density=density,
    )
    return edges, cycles, metrics


def _tarjan_scc_indexed(g_index: GraphIndex) -> list[list[str]]:
    """Integer-indexed iterative Tarjan SCC (O(V + E), zero string dict lookups in hot loop)."""
    n = len(g_index.nodes)
    adj_idx = g_index.adj_idx
    nodes = g_index.nodes

    index_counter = 0
    indices = [-1] * n
    lowlink = [0] * n
    on_stack = [False] * n
    tarjan_stack: list[int] = []
    sccs: list[list[str]] = []

    for start in range(n):
        if indices[start] != -1:
            continue

        call_stack: list[tuple[int, int]] = [(start, 0)]
        indices[start] = lowlink[start] = index_counter
        index_counter += 1
        tarjan_stack.append(start)
        on_stack[start] = True

        while call_stack:
            u, n_idx = call_stack[-1]
            neighbors = adj_idx[u]
            if n_idx < len(neighbors):
                v = neighbors[n_idx]
                call_stack[-1] = (u, n_idx + 1)
                if indices[v] == -1:
                    indices[v] = lowlink[v] = index_counter
                    index_counter += 1
                    tarjan_stack.append(v)
                    on_stack[v] = True
                    call_stack.append((v, 0))
                elif on_stack[v]:
                    if indices[v] < lowlink[u]:
                        lowlink[u] = indices[v]
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    if lowlink[u] < lowlink[parent]:
                        lowlink[parent] = lowlink[u]

                if lowlink[u] == indices[u]:
                    comp_ids: list[int] = []
                    while True:
                        w = tarjan_stack.pop()
                        on_stack[w] = False
                        comp_ids.append(w)
                        if w == u:
                            break
                    comp_ids.sort()
                    scc_idx = len(sccs)
                    comp_names = [nodes[i] for i in comp_ids]
                    for name in comp_names:
                        g_index.scc_by_node[name] = scc_idx
                    sccs.append(comp_names)

    return sccs


def _count_weak_components_indexed(g_index: GraphIndex) -> int:
    """Integer-indexed BFS for weakly connected components (O(V + E))."""
    n = len(g_index.nodes)
    visited = [False] * n
    adj_idx = g_index.adj_idx
    rev_adj_idx = g_index.rev_adj_idx
    count = 0

    for start in range(n):
        if visited[start]:
            continue
        count += 1
        visited[start] = True
        queue: deque[int] = deque([start])
        while queue:
            curr = queue.popleft()
            for nxt in adj_idx[curr]:
                if not visited[nxt]:
                    visited[nxt] = True
                    queue.append(nxt)
            for prv in rev_adj_idx[curr]:
                if not visited[prv]:
                    visited[prv] = True
                    queue.append(prv)
    return count


def _tarjan_scc(nodes: list[str], adj: dict[str, list[str]]) -> list[list[str]]:
    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    sccs: list[list[str]] = []

    for start_node in nodes:
        if start_node in indices:
            continue

        # Iterative Tarjan to prevent RecursionError on deep dependency graphs
        call_stack: list[tuple[str, int]] = [(start_node, 0)]
        indices[start_node] = lowlink[start_node] = index
        index += 1
        stack.append(start_node)
        on_stack.add(start_node)

        while call_stack:
            u, neighbor_idx = call_stack[-1]
            neighbors = adj.get(u, [])
            if neighbor_idx < len(neighbors):
                v = neighbors[neighbor_idx]
                call_stack[-1] = (u, neighbor_idx + 1)
                if v not in indices:
                    indices[v] = lowlink[v] = index
                    index += 1
                    stack.append(v)
                    on_stack.add(v)
                    call_stack.append((v, 0))
                elif v in on_stack:
                    lowlink[u] = min(lowlink[u], indices[v])
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[u])

                if lowlink[u] == indices[u]:
                    comp: list[str] = []
                    while True:
                        w = stack.pop()
                        on_stack.remove(w)
                        comp.append(w)
                        if w == u:
                            break
                    sccs.append(sorted(comp))

    return sccs


def _extract_cycles_in_scc(
    scc_nodes: list[str],
    scc_set: set[str],
    adj: dict[str, list[str]],
    max_cycles: int = 25,
    max_ops: int = 25000,
    timeout_sec: float = 0.75,
) -> tuple[list[list[str]], str | None]:
    """
    Find canonical elementary cycles within an SCC using integer-indexed Johnson's blocked-set algorithm,
    bounded by `max_cycles`, `max_ops` operation budget, and `timeout_sec` wall-clock budget.
    """
    m = len(scc_nodes)
    node_order = {n: idx for idx, n in enumerate(scc_nodes)}
    local_adj: list[list[int]] = [
        [node_order[nxt] for nxt in adj.get(node_name, ()) if nxt in scc_set]
        for node_name in scc_nodes
    ]

    seen_canonical: set[tuple[int, ...]] = set()
    results_idx: list[list[int]] = []
    ops_used = 0
    truncation_reason: str | None = None
    deadline = time.monotonic() + timeout_sec

    for start_rank in range(m):
        if len(results_idx) >= max_cycles or truncation_reason is not None:
            break
        path: list[int] = [start_rank]
        blocked = [False] * m
        blocked[start_rank] = True
        blocked_map: list[set[int]] = [set() for _ in range(m)]

        def unblock(
            u: int,
            _blocked: list[bool] = blocked,
            _blocked_map: list[set[int]] = blocked_map,
        ) -> None:
            nonlocal ops_used
            stack = [u]
            while stack:
                ops_used += 1
                curr = stack.pop()
                if _blocked[curr]:
                    _blocked[curr] = False
                    bset = _blocked_map[curr]
                    if bset:
                        for w in list(bset):
                            if _blocked[w]:
                                stack.append(w)
                        bset.clear()

        def circuit(
            curr: int,
            _start_rank: int = start_rank,
            _path: list[int] = path,
            _blocked: list[bool] = blocked,
            _blocked_map: list[set[int]] = blocked_map,
        ) -> bool:
            nonlocal ops_used, truncation_reason
            found_cycle = False
            ops_used += 1

            if len(results_idx) >= max_cycles:
                truncation_reason = f"Reached per-SCC cycle cap ({max_cycles} cycles)."
                return True
            if ops_used >= max_ops:
                truncation_reason = f"Reached Johnson cycle enumeration operation budget ({max_ops} ops)."
                return True
            if (ops_used & 63) == 0 and time.monotonic() > deadline:
                truncation_reason = f"Reached Johnson cycle enumeration timeout ({timeout_sec:.2f}s)."
                return True

            for nxt in local_adj[curr]:
                if nxt < _start_rank:
                    continue
                if nxt == _start_rank and len(_path) >= 2:
                    # Since start_rank is minimum rank in _path, _path is already canonically rotated!
                    canon = tuple(_path)
                    if canon not in seen_canonical:
                        seen_canonical.add(canon)
                        results_idx.append([*_path, _start_rank])
                    found_cycle = True
                    if len(results_idx) >= max_cycles:
                        truncation_reason = f"Reached per-SCC cycle cap ({max_cycles} cycles)."
                        break
                elif not _blocked[nxt] and len(_path) < 16:
                    _blocked[nxt] = True
                    _path.append(nxt)
                    if circuit(nxt, _start_rank, _path, _blocked, _blocked_map):
                        found_cycle = True
                    _path.pop()
                    if truncation_reason is not None:
                        break

            if found_cycle:
                unblock(curr)
            else:
                for nxt in local_adj[curr]:
                    if nxt >= _start_rank:
                        _blocked_map[nxt].add(curr)
            return found_cycle

        circuit(start_rank)

    results = [[scc_nodes[i] for i in cyc] for cyc in results_idx]
    return results, truncation_reason


def _canonicalize_cycle(cycle_nodes: list[str]) -> tuple[str, ...]:
    if not cycle_nodes:
        return ()
    min_idx = min(range(len(cycle_nodes)), key=lambda i: cycle_nodes[i])
    rotated = cycle_nodes[min_idx:] + cycle_nodes[:min_idx]
    return tuple(rotated)


def _count_weak_components(
    nodes: list[str],
    adj: dict[str, list[str]],
    rev_adj: dict[str, list[str]],
) -> int:
    visited: set[str] = set()
    count = 0
    for n in nodes:
        if n in visited:
            continue
        count += 1
        queue: deque[str] = deque([n])
        visited.add(n)
        while queue:
            curr = queue.popleft()
            for nxt in adj.get(curr, []):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
            for prv in rev_adj.get(curr, []):
                if prv not in visited:
                    visited.add(prv)
                    queue.append(prv)
    return count
