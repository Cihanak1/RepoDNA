"""Live Architecture Diff Engine: typed structural deltas between consecutive working-tree snapshots."""

from __future__ import annotations

import uuid
from pathlib import Path

from repodna.contract.evaluator import ContractEvaluator
from repodna.contract.loader import find_contract_file, load_contract_file
from repodna.diff.engine import ArchitectureDiffEngine
from repodna.live.models import (
    ContractDeltaItem,
    CouplingHotspotDelta,
    CycleDeltaSummary,
    EdgeChangeItem,
    LiveArchitectureDelta,
    RenamedModuleDelta,
    SymbolDeltaItem,
)
from repodna.schemas.models import AnalysisResult


def _is_public_symbol(symbol_name: str) -> bool:
    """Statically conservative heuristic for public interface symbols (excludes leading underscore privates)."""
    if not symbol_name:
        return False
    if symbol_name.startswith("_") and not (symbol_name.startswith("__") and symbol_name.endswith("__")):
        return False
    return True


def _snapshot_id_of(result: AnalysisResult) -> str:
    if result.performance and result.performance.snapshot_identity:
        return result.performance.snapshot_identity
    if result.git_insights.snapshot_identity:
        return result.git_insights.snapshot_identity
    return result.analysis_id


class LiveDiffEngine:
    """
    Computes typed structural architectural deltas between consecutive verified
    working-tree `AnalysisResult` snapshots, reusing `ArchitectureDiffEngine`
    and `ContractEvaluator`.

    Correctness invariants:
    - Body-only function edits with zero structural changes report `has_architectural_changes=False`.
    - Pre-existing cycles are never reported as new cycles.
    - Cycles hidden by coverage collapse or scan truncation are NEVER reported as resolved.
    - Rename matches without exact content-hash equality are explicitly marked `status="candidate"`.
    """

    @staticmethod
    def compute_delta(
        *,
        before: AnalysisResult | None,
        after: AnalysisResult,
        root_path: Path | None = None,
        before_file_hashes: dict[str, str] | None = None,
        after_file_hashes: dict[str, str] | None = None,
    ) -> LiveArchitectureDelta:
        after_snap_id = _snapshot_id_of(after)
        delta_id = f"delta_{uuid.uuid4().hex[:12]}"

        if before is None:
            completeness = "truncated" if after.transparency.truncated_by_limits else (
                "complete" if after.health_report.dependency_graph_evaluated else "partial"
            )
            return LiveArchitectureDelta(
                delta_id=delta_id,
                before_snapshot_identity=None,
                after_snapshot_identity=after_snap_id,
                has_architectural_changes=False,
                confidence=after.health_report.confidence,
                completeness=completeness,
                persisting_cycles_count=len(after.cycles),
                health_score_before=None,
                health_score_after=after.health_report.overall_score,
                health_score_delta=None,
                ast_coverage_before_pct=after.transparency.ast_loc_coverage_pct,
                ast_coverage_after_pct=after.transparency.ast_loc_coverage_pct,
                coverage_delta_pct=0.0,
                summary_text=(
                    f"Initial verified snapshot ({after.total_files} files, "
                    f"{len(after.edges)} edges, {len(after.cycles)} cycles)."
                ),
            )

        before_snap_id = _snapshot_id_of(before)
        caveats: list[str] = []

        # Exact content-hash rename detection (verified) before calling ArchitectureDiffEngine
        exact_renames: dict[str, str] = {}
        if before_file_hashes and after_file_hashes:
            before_ids_h = set(before_file_hashes.keys())
            after_ids_h = set(after_file_hashes.keys())
            removed_h = sorted(before_ids_h - after_ids_h)
            added_h = sorted(after_ids_h - before_ids_h)
            removed_by_sha: dict[str, list[str]] = {}
            for r_p in removed_h:
                removed_by_sha.setdefault(before_file_hashes[r_p], []).append(r_p)
            for a_p in added_h:
                sha = after_file_hashes[a_p]
                cands = removed_by_sha.get(sha)
                if cands:
                    exact_renames[cands.pop(0)] = a_p

        base_diff = ArchitectureDiffEngine.compare_analyses(
            base=before,
            head=after,
            base_ref=before_snap_id[:16],
            head_ref=after_snap_id[:16],
            base_is_working_tree=True,
            head_is_working_tree=True,
            git_renames=exact_renames or None,
        )
        caveats.extend(base_diff.coverage_delta.caveats)

        # Coverage & completeness assessment
        cov_before = before.transparency.ast_loc_coverage_pct
        cov_after = after.transparency.ast_loc_coverage_pct
        cov_delta = round(cov_after - cov_before, 2)

        graph_eval_lost = (
            before.health_report.dependency_graph_evaluated
            and not after.health_report.dependency_graph_evaluated
        )
        graph_eval_recovered = (
            not before.health_report.dependency_graph_evaluated
            and after.health_report.dependency_graph_evaluated
        )
        trunc_started = (
            not before.transparency.truncated_by_limits
            and after.transparency.truncated_by_limits
        )
        trunc_cleared = (
            before.transparency.truncated_by_limits
            and not after.transparency.truncated_by_limits
        )

        coverage_regressed = (
            graph_eval_lost
            or trunc_started
            or (cov_delta <= -5.0 and after.total_files > 0)
        )
        coverage_recovered = (
            not coverage_regressed
            and (graph_eval_recovered or trunc_cleared or cov_delta >= 5.0)
        )

        completeness = "complete"
        if after.transparency.truncated_by_limits:
            completeness = "truncated"
            caveats.append("After-snapshot was truncated by scan limits; delta may be incomplete.")
        elif not after.health_report.dependency_graph_evaluated:
            completeness = "partial"
            caveats.append("Dependency graph was not evaluated due to insufficient AST coverage.")

        # Modules & renames with explicit verified vs candidate status
        renamed_modules: list[RenamedModuleDelta] = []
        for rm in base_diff.module_changes.renamed:
            is_verified = rm.old_path in exact_renames and exact_renames[rm.old_path] == rm.new_path
            renamed_modules.append(
                RenamedModuleDelta(
                    old_path=rm.old_path,
                    new_path=rm.new_path,
                    confidence=1.0 if is_verified else rm.confidence,
                    status="verified" if is_verified else "candidate",
                    reason=(
                        "Exact SHA-256 content match across rename"
                        if is_verified
                        else f"Candidate heuristic rename: {rm.reason}"
                    ),
                )
            )

        # Edges: added, removed, and changed relationship (import_names or cycle participation changed)
        before_edge_map = {(e.source, e.target): e for e in before.edges}
        after_edge_map = {(e.source, e.target): e for e in after.edges}

        added_edges = [
            EdgeChangeItem(
                source=e.source,
                target=e.target,
                change_type="added",
                import_names_after=list(e.import_names),
                in_cycle=e.in_cycle,
            )
            for key, e in sorted(after_edge_map.items())
            if key not in before_edge_map
        ]
        removed_edges = [
            EdgeChangeItem(
                source=e.source,
                target=e.target,
                change_type="removed",
                import_names_before=list(e.import_names),
                in_cycle=e.in_cycle,
            )
            for key, e in sorted(before_edge_map.items())
            if key not in after_edge_map
        ]
        changed_edges: list[EdgeChangeItem] = []
        for key in sorted(set(before_edge_map.keys()) & set(after_edge_map.keys())):
            b_e = before_edge_map[key]
            a_e = after_edge_map[key]
            if sorted(b_e.import_names) != sorted(a_e.import_names):
                changed_edges.append(
                    EdgeChangeItem(
                        source=a_e.source,
                        target=a_e.target,
                        change_type="changed",
                        import_names_before=list(b_e.import_names),
                        import_names_after=list(a_e.import_names),
                        in_cycle=a_e.in_cycle,
                    )
                )

        # Cycles: guard against false resolution when coverage dropped or scan truncated
        new_cycles = [
            CycleDeltaSummary(
                id=c.id,
                nodes=list(c.nodes),
                length=c.length,
                severity=c.severity,
                description=c.description,
            )
            for c in base_diff.cycle_changes.new_cycles
        ]
        if completeness != "complete" or coverage_regressed:
            resolved_cycles: list[CycleDeltaSummary] = []
            if base_diff.cycle_changes.resolved_cycles:
                caveats.append(
                    f"{len(base_diff.cycle_changes.resolved_cycles)} cycle(s) not observed after coverage drop/truncation; "
                    "not marked resolved without verified full graph coverage."
                )
        else:
            resolved_cycles = [
                CycleDeltaSummary(
                    id=c.id,
                    nodes=list(c.nodes),
                    length=c.length,
                    severity=c.severity,
                    description=c.description,
                )
                for c in base_diff.cycle_changes.resolved_cycles
            ]

        # Architecture contract regressions & resolutions (if .repodna/architecture.yml exists)
        new_contract_viols: list[ContractDeltaItem] = []
        resolved_contract_viols: list[ContractDeltaItem] = []
        if root_path is not None and root_path.exists():
            c_file = find_contract_file(root_path)
            if c_file is not None:
                try:
                    contract = load_contract_file(c_file)
                    evaluator = ContractEvaluator(contract=contract)
                    b_rep = evaluator.evaluate(before)
                    a_rep = evaluator.evaluate(after)
                    b_vmap = {(v.rule_id, v.source_file, v.target_file): v for v in b_rep.violations}
                    a_vmap = {(v.rule_id, v.source_file, v.target_file): v for v in a_rep.violations}
                    for k, v in sorted(a_vmap.items()):
                        if k not in b_vmap:
                            new_contract_viols.append(
                                ContractDeltaItem(
                                    rule_id=v.rule_id,
                                    rule_title=v.rule_title,
                                    severity=v.severity.value,
                                    source_file=v.source_file,
                                    target_file=v.target_file,
                                    line=v.line,
                                    message=v.message,
                                )
                            )
                    if completeness == "complete" and not coverage_regressed:
                        for k, v in sorted(b_vmap.items()):
                            if k not in a_vmap:
                                resolved_contract_viols.append(
                                    ContractDeltaItem(
                                        rule_id=v.rule_id,
                                        rule_title=v.rule_title,
                                        severity=v.severity.value,
                                        source_file=v.source_file,
                                        target_file=v.target_file,
                                        line=v.line,
                                        message=v.message,
                                    )
                                )
                except Exception as exc:
                    caveats.append(f"Architecture contract evaluation skipped due to invalid contract: {exc}")

        # Coupling & new high-coupling hotspots
        before_files_map = {f.id: f for f in before.files}
        after_files_map = {f.id: f for f in after.files}
        coupling_deltas: list[CouplingHotspotDelta] = []
        new_hotspots: list[str] = []

        for fid in sorted(set(before_files_map.keys()) & set(after_files_map.keys())):
            b_f = before_files_map[fid]
            a_f = after_files_map[fid]
            fi_d = a_f.fan_in - b_f.fan_in
            fo_d = a_f.fan_out - b_f.fan_out
            inst_d = round(a_f.instability - b_f.instability, 3)
            became_hotspot = (not b_f.is_hub and a_f.is_hub) or (b_f.fan_out < 8 <= a_f.fan_out)
            if became_hotspot:
                new_hotspots.append(fid)
            if fi_d != 0 or fo_d != 0 or abs(inst_d) >= 0.05 or became_hotspot:
                coupling_deltas.append(
                    CouplingHotspotDelta(
                        file_id=fid,
                        fan_in_before=b_f.fan_in,
                        fan_in_after=a_f.fan_in,
                        fan_in_delta=fi_d,
                        fan_out_before=b_f.fan_out,
                        fan_out_after=a_f.fan_out,
                        fan_out_delta=fo_d,
                        instability_before=b_f.instability,
                        instability_after=a_f.instability,
                        instability_delta=inst_d,
                        is_new_hotspot=became_hotspot,
                    )
                )

        # Symbol additions / removals & public interface changes
        symbol_changes: list[SymbolDeltaItem] = []
        public_interface_changes: list[SymbolDeltaItem] = []

        for fid in sorted(set(before_files_map.keys()) & set(after_files_map.keys())):
            b_syms = {(s.name, s.kind): s.line for s in before_files_map[fid].symbols}
            a_syms = {(s.name, s.kind): s.line for s in after_files_map[fid].symbols}

            for (sname, skind), line_a in sorted(a_syms.items()):
                if (sname, skind) not in b_syms:
                    item = SymbolDeltaItem(
                        file_id=fid,
                        symbol_name=sname,
                        kind=skind,
                        change_type="added",
                        line_after=line_a,
                    )
                    symbol_changes.append(item)
                    if _is_public_symbol(sname):
                        public_interface_changes.append(item)

            for (sname, skind), line_b in sorted(b_syms.items()):
                if (sname, skind) not in a_syms:
                    item = SymbolDeltaItem(
                        file_id=fid,
                        symbol_name=sname,
                        kind=skind,
                        change_type="removed",
                        line_before=line_b,
                    )
                    symbol_changes.append(item)
                    if _is_public_symbol(sname):
                        public_interface_changes.append(item)

        # Bound symbol lists for safe serialization on massive bursts
        symbol_changes_bounded = symbol_changes[:200]
        public_interface_bounded = public_interface_changes[:100]

        has_arch_changes = bool(
            base_diff.module_changes.added
            or base_diff.module_changes.removed
            or renamed_modules
            or added_edges
            or removed_edges
            or changed_edges
            or new_cycles
            or resolved_cycles
            or new_contract_viols
            or resolved_contract_viols
            or coupling_deltas
            or new_hotspots
            or symbol_changes_bounded
            or coverage_regressed
            or coverage_recovered
        )

        evidence_freshness_changed = before_snap_id != after_snap_id

        # Human-readable summary
        if not has_arch_changes:
            summary = "No architectural graph or interface changes detected in this working-tree update."
        else:
            parts: list[str] = []
            if base_diff.module_changes.added or base_diff.module_changes.removed or renamed_modules:
                parts.append(
                    f"modules +{len(base_diff.module_changes.added)}/-{len(base_diff.module_changes.removed)}"
                    + (f"/~{len(renamed_modules)} renamed" if renamed_modules else "")
                )
            if added_edges or removed_edges or changed_edges:
                parts.append(
                    f"edges +{len(added_edges)}/-{len(removed_edges)}"
                    + (f"/~{len(changed_edges)} updated" if changed_edges else "")
                )
            if new_cycles or resolved_cycles:
                parts.append(f"cycles +{len(new_cycles)} new/-{len(resolved_cycles)} resolved")
            if new_contract_viols or resolved_contract_viols:
                parts.append(
                    f"contract +{len(new_contract_viols)}/-{len(resolved_contract_viols)}"
                )
            if public_interface_bounded:
                parts.append(f"{len(public_interface_bounded)} public symbol change(s)")
            if coverage_regressed:
                parts.append(f"AST coverage regressed ({cov_before:.1f}% -> {cov_after:.1f}%)")
            elif coverage_recovered:
                parts.append(f"AST coverage recovered ({cov_before:.1f}% -> {cov_after:.1f}%)")
            summary = "Architectural delta: " + "; ".join(parts) + "."

        return LiveArchitectureDelta(
            delta_id=delta_id,
            before_snapshot_identity=before_snap_id,
            after_snapshot_identity=after_snap_id,
            has_architectural_changes=has_arch_changes,
            confidence=after.health_report.confidence,
            completeness=completeness,
            caveats=caveats,
            added_modules=list(base_diff.module_changes.added),
            removed_modules=list(base_diff.module_changes.removed),
            renamed_modules=renamed_modules,
            added_edges=added_edges,
            removed_edges=removed_edges,
            changed_edges=changed_edges,
            new_cycles=new_cycles,
            resolved_cycles=resolved_cycles,
            persisting_cycles_count=base_diff.cycle_changes.persisting_cycles,
            new_contract_violations=new_contract_viols,
            resolved_contract_violations=resolved_contract_viols,
            coupling_deltas=coupling_deltas[:100],
            new_high_coupling_hotspots=sorted(set(new_hotspots)),
            symbol_changes=symbol_changes_bounded,
            public_interface_changes=public_interface_bounded,
            health_score_before=before.health_report.overall_score,
            health_score_after=after.health_report.overall_score,
            health_score_delta=base_diff.health_delta.score_delta,
            ast_coverage_before_pct=cov_before,
            ast_coverage_after_pct=cov_after,
            coverage_delta_pct=cov_delta,
            coverage_regressed=coverage_regressed,
            coverage_recovered=coverage_recovered,
            evidence_freshness_changed=evidence_freshness_changed,
            summary_text=summary,
        )
