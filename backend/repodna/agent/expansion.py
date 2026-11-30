"""Progressive Context Expansion Engine for RepoDNA v0.11.0.

Allows an AI agent to expand specific targets on demand (file, symbol, evidence,
dependency path, finding, test relationship, architecture rule, live change) while
re-validating repository boundary, snapshot freshness, cursor integrity, secret
redaction, and token budget on every call.
"""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path
from typing import Any

from repodna.agent.context import (
    decode_and_validate_cursor,
    make_content_addressable_block,
)
from repodna.agent.models import (
    AgentEvidenceReference,
    ContextBlock,
    ContextExpansionRequest,
    ContextExpansionResponse,
    EvidenceValidationStatus,
    ExpansionTargetType,
    FreshnessMetadata,
)
from repodna.agent.safety import build_trust_boundary, sanitize_untrusted_text, sha256_short
from repodna.agent.token_budget import build_context_budget, clamp_token_budget
from repodna.brain.evidence import extract_evidence_snippet
from repodna.brain.indexer import SymbolIndexer
from repodna.quality.models import QualityReport
from repodna.schemas.models import AnalysisResult
from repodna.security.validators import SecurityValidationError, safe_read_evidence_file


class ProgressiveContextExpander:
    """Bounded, re-validated progressive context disclosure engine."""

    def __init__(
        self,
        repo_root: Path | None,
        analysis: AnalysisResult,
        indexer: SymbolIndexer,
        repo_id: str,
        snapshot_id: str,
        quality_report: QualityReport | None = None,
        live_changed_files: list[str] | None = None,
        core_freshness: str = "fresh",
        quality_freshness: str = "not_evaluated",
        live_session_active: bool = False,
        pending_live_analysis: bool = False,
    ) -> None:
        self.repo_root = repo_root.resolve() if repo_root else None
        self.analysis = analysis
        self.indexer = indexer
        self.repo_id = repo_id
        self.snapshot_id = snapshot_id
        self.quality_report = quality_report
        self.live_changed_files = [
            f.replace("\\", "/").lstrip("./") for f in (live_changed_files or [])
        ]
        self.core_freshness = core_freshness
        self.quality_freshness = quality_freshness
        self.live_session_active = live_session_active
        self.pending_live_analysis = pending_live_analysis
        self._files_by_id = {f.id: f for f in analysis.files}

    def _freshness(self) -> FreshnessMetadata:
        return FreshnessMetadata(
            repo_id=self.repo_id,
            repository=self.analysis.repo_name,
            snapshot_id=self.snapshot_id,
            revision=self.indexer.revision or "WORKING_TREE",
            core_freshness=self.core_freshness,
            quality_freshness=self.quality_freshness,
            live_session_active=self.live_session_active,
            pending_live_analysis=self.pending_live_analysis,
        )

    def _error_response(
        self,
        req: ContextExpansionRequest,
        status: str,
        message: str,
    ) -> ContextExpansionResponse:
        clamped = clamp_token_budget(req.token_budget)
        payload = json.dumps({"status": status, "message": message}, sort_keys=True)
        budget = build_context_budget(
            serialized_payload=payload,
            requested_budget=clamped,
            required_minimum_budget=16,
            tokenizer_pref=req.tokenizer,
        )
        return ContextExpansionResponse(
            target_type=req.target_type,
            target_id=req.target_id,
            status=status,
            freshness=self._freshness(),
            budget=budget,
            message=message,
        )

    def expand(self, req: ContextExpansionRequest) -> ContextExpansionResponse:
        """Expands a single bounded target after verifying scope, snapshot, and cursor."""
        # 1. Snapshot identity check (if caller pinned a snapshot)
        if req.snapshot_id and req.snapshot_id != self.snapshot_id:
            return self._error_response(
                req,
                "stale",
                f"Requested snapshot '{req.snapshot_id}' is stale; current snapshot is '{self.snapshot_id}'.",
            )

        # 2. Cursor validation (if provided)
        if req.cursor:
            _, c_status = decode_and_validate_cursor(
                req.cursor,
                expected_repo_id=self.repo_id,
                expected_snapshot_id=self.snapshot_id,
            )
            if c_status != "ok":
                return self._error_response(
                    req,
                    c_status,
                    f"Continuation cursor rejected with status '{c_status}'.",
                )

        clamped_budget = clamp_token_budget(req.token_budget)
        blocks: list[ContextBlock] = []
        evidence_out: list[AgentEvidenceReference] = []
        redacted_count = 0
        injection_signals: list[str] = []

        target_id = req.target_id.strip()

        if req.target_type == ExpansionTargetType.FILE:
            raw_norm = target_id.replace("\\", "/")
            if ".." in raw_norm.split("/") or raw_norm.startswith("/") or (len(raw_norm) >= 2 and raw_norm[1] == ":"):
                return self._error_response(req, "scope_violation", "Path traversal or absolute path rejected.")
            norm_path = raw_norm
            while norm_path.startswith("./"):
                norm_path = norm_path[2:]
            node = self._files_by_id.get(norm_path)
            if node is None:
                return self._error_response(req, "unavailable", f"File '{norm_path}' not found in repository snapshot.")
            snippet = ""
            if self.repo_root is not None:
                try:
                    raw_text, _, file_exists = safe_read_evidence_file(self.repo_root, norm_path)
                    if not file_exists:
                        snippet = "[File unreadable on disk]"
                    else:
                        raw_snip, _ = extract_evidence_snippet(raw_text, 1, req.max_lines, max_lines=req.max_lines)
                        snippet, sec_c, inj_s = sanitize_untrusted_text(raw_snip)
                        redacted_count += sec_c
                        injection_signals.extend(inj_s)
                except SecurityValidationError as exc:
                    return self._error_response(req, "scope_violation", exc.message)
                except OSError:
                    snippet = "[File unreadable on disk]"
            syms = self.indexer.find_by_file(norm_path)[:20]
            blocks.append(
                make_content_addressable_block(
                    block_type="file_expansion",
                    scope=norm_path,
                    snapshot_id=self.snapshot_id,
                    priority=90,
                    payload={
                        "file_id": norm_path,
                        "language": node.language,
                        "lines_code": node.lines_code,
                        "fan_in": node.fan_in,
                        "fan_out": node.fan_out,
                        "imports_internal": node.imports_internal[:20],
                        "imported_by": node.imported_by[:20],
                        "symbols": [
                            {"id": s.id, "name": s.name, "kind": s.kind.value, "line": s.line_start}
                            for s in syms
                        ],
                        "bounded_excerpt": snippet,
                    },
                    tokenizer_pref=req.tokenizer,
                )
            )

        elif req.target_type == ExpansionTargetType.SYMBOL:
            sym = self.indexer._symbols_by_id.get(target_id)
            if sym is None:
                matches = self.indexer._symbols_by_name_lower.get(target_id.lower(), [])
                if matches:
                    sym = matches[0]
            if sym is None:
                return self._error_response(req, "unavailable", f"Symbol '{target_id}' not found in index.")
            snippet = ""
            if self.repo_root is not None:
                try:
                    raw_text, _, file_exists = safe_read_evidence_file(self.repo_root, sym.file_path)
                    if file_exists:
                        span_end = min(sym.line_end, sym.line_start + req.max_lines - 1)
                        raw_snip, _ = extract_evidence_snippet(raw_text, sym.line_start, span_end, max_lines=req.max_lines)
                        snippet, sec_c, inj_s = sanitize_untrusted_text(raw_snip)
                        redacted_count += sec_c
                        injection_signals.extend(inj_s)
                except SecurityValidationError as exc:
                    return self._error_response(req, "scope_violation", exc.message)
                except OSError:
                    snippet = ""
            blocks.append(
                make_content_addressable_block(
                    block_type="symbol_expansion",
                    scope=sym.id,
                    snapshot_id=self.snapshot_id,
                    priority=90,
                    evidence_ids=[sym.evidence_id] if sym.evidence_id else [],
                    payload={
                        "symbol_id": sym.id,
                        "name": sym.name,
                        "qualified_name": sym.qualified_name or sym.name,
                        "kind": sym.kind.value,
                        "file_path": sym.file_path,
                        "line_start": sym.line_start,
                        "line_end": sym.line_end,
                        "signature": sym.signature or "",
                        "verified_references": [
                            {"file": r.target_file_path or r.file_path, "symbol": r.symbol_name, "line": r.line}
                            for r in sym.verified_references[:12]
                        ],
                        "candidate_references": [
                            {"file": r.target_file_path or r.file_path, "symbol": r.symbol_name, "line": r.line}
                            for r in sym.candidate_references[:8]
                        ],
                        "bounded_excerpt": snippet,
                    },
                    tokenizer_pref=req.tokenizer,
                )
            )

        elif req.target_type == ExpansionTargetType.EVIDENCE:
            ev = self.indexer.ledger.get_by_id(target_id)
            if ev is None:
                return self._error_response(req, "unavailable", f"Evidence '{target_id}' not found in current snapshot ledger.")
            status_val = EvidenceValidationStatus.VERIFIED
            staleness_reason = ev.staleness_reason.value
            if self.repo_root is not None:
                try:
                    disk_text, _, file_exists = safe_read_evidence_file(self.repo_root, ev.file_path)
                    if not file_exists:
                        status_val = EvidenceValidationStatus.UNAVAILABLE
                        staleness_reason = "FILE_DELETED"
                    else:
                        self.indexer.ledger.check_staleness(ev.file_path, disk_text, self.indexer.revision)
                        staleness_reason = ev.staleness_reason.value
                        if ev.is_stale:
                            status_val = EvidenceValidationStatus.STALE
                except SecurityValidationError as exc:
                    return self._error_response(req, "scope_violation", exc.message)
                except OSError:
                    status_val = EvidenceValidationStatus.UNAVAILABLE
                    staleness_reason = "FILE_DELETED"
            safe_snip, sec_c, inj_s = sanitize_untrusted_text(ev.code_snippet or "")
            redacted_count += sec_c
            injection_signals.extend(inj_s)
            ev_ref = AgentEvidenceReference(
                evidence_id=ev.evidence_id,
                repo_id=self.repo_id,
                snapshot_id=self.snapshot_id,
                revision=ev.repository_revision,
                file_path=ev.file_path,
                line_start=ev.line_start,
                line_end=ev.line_end,
                evidence_type=ev.evidence_type.value,
                symbol_name=ev.symbol_name,
                content_hash=ev.content_hash or "",
                redacted=sec_c > 0,
                redacted_snippet_hash=sha256_short(safe_snip, 16) if sec_c > 0 else None,
                snippet=safe_snip,
                capability_level=ev.support_level.value,
                status=status_val,
                staleness_reason=staleness_reason,
                confidence_reason=ev.confidence_reason,
            )
            evidence_out.append(ev_ref)
            if status_val == EvidenceValidationStatus.STALE:
                return ContextExpansionResponse(
                    target_type=req.target_type,
                    target_id=target_id,
                    status="stale",
                    freshness=self._freshness(),
                    budget=build_context_budget(
                        ev_ref.model_dump_json(), clamped_budget, 32, tokenizer_pref=req.tokenizer
                    ),
                    trust_boundary=build_trust_boundary(redacted_count, injection_signals),
                    evidence=evidence_out,
                    message=f"Evidence '{target_id}' is STALE ({staleness_reason}).",
                )
            blocks.append(
                make_content_addressable_block(
                    block_type="evidence_expansion",
                    scope=ev.evidence_id,
                    snapshot_id=self.snapshot_id,
                    priority=95,
                    evidence_ids=[ev.evidence_id],
                    payload=ev_ref.model_dump(mode="json"),
                    tokenizer_pref=req.tokenizer,
                )
            )

        elif req.target_type == ExpansionTargetType.DEPENDENCY_PATH:
            parts = [p.strip().replace("\\", "/").lstrip("./") for p in target_id.split("->")]
            if len(parts) != 2 or parts[0] not in self._files_by_id or parts[1] not in self._files_by_id:
                return self._error_response(
                    req,
                    "unavailable",
                    "Dependency path target must be 'source_file->target_file' within repository.",
                )
            src, dst = parts
            # Bounded BFS up to 6 hops
            q: deque[list[str]] = deque([[src]])
            seen: set[str] = {src}
            found_path: list[str] | None = None
            while q:
                path = q.popleft()
                if len(path) > 7:
                    continue
                curr = path[-1]
                if curr == dst:
                    found_path = path
                    break
                node = self._files_by_id.get(curr)
                if node:
                    for nxt in sorted(node.imports_internal):
                        if nxt not in seen:
                            seen.add(nxt)
                            q.append([*path, nxt])
            blocks.append(
                make_content_addressable_block(
                    block_type="dependency_path",
                    scope=f"{src}->{dst}",
                    snapshot_id=self.snapshot_id,
                    priority=85,
                    payload={"source": src, "target": dst, "path": found_path, "reachable": found_path is not None},
                    tokenizer_pref=req.tokenizer,
                )
            )

        elif req.target_type == ExpansionTargetType.FINDING:
            found_payload: dict[str, Any] | None = None
            if self.quality_report is not None:
                for qf in self.quality_report.findings:
                    if qf.finding_id == target_id or qf.rule_id == target_id:
                        found_payload = qf.model_dump(mode="json")
                        break
            if found_payload is None:
                for af in self.analysis.health_report.findings:
                    if af.rule_id == target_id:
                        found_payload = af.model_dump(mode="json")
                        break
            if found_payload is None:
                return self._error_response(req, "unavailable", f"Finding '{target_id}' not found.")
            blocks.append(
                make_content_addressable_block(
                    block_type="finding_expansion",
                    scope=target_id,
                    snapshot_id=self.snapshot_id,
                    priority=85,
                    payload=found_payload,
                    tokenizer_pref=req.tokenizer,
                )
            )

        elif req.target_type == ExpansionTargetType.TEST_RELATIONSHIP:
            norm_path = target_id.replace("\\", "/").lstrip("./")
            entries: list[dict[str, Any]] = []
            if self.quality_report is not None:
                for entry in self.quality_report.test_mapping.entries:
                    if entry.production_file == norm_path or norm_path in entry.mapped_test_files:
                        entries.append(entry.model_dump(mode="json"))
            if not entries:
                return self._error_response(req, "unavailable", f"No static test relationships found for '{norm_path}'.")
            blocks.append(
                make_content_addressable_block(
                    block_type="test_relationship_expansion",
                    scope=norm_path,
                    snapshot_id=self.snapshot_id,
                    priority=80,
                    payload={
                        "note": "Static AST/naming relationships only (not runtime test coverage).",
                        "entries": entries[:15],
                    },
                    tokenizer_pref=req.tokenizer,
                )
            )

        elif req.target_type == ExpansionTargetType.ARCHITECTURE_RULE:
            rule_findings = [
                af.model_dump(mode="json")
                for af in self.analysis.health_report.findings
                if af.rule_id == target_id
            ]
            if not rule_findings:
                return self._error_response(req, "unavailable", f"Architecture rule '{target_id}' has no active findings.")
            blocks.append(
                make_content_addressable_block(
                    block_type="architecture_rule_expansion",
                    scope=target_id,
                    snapshot_id=self.snapshot_id,
                    priority=85,
                    payload={"rule_id": target_id, "findings": rule_findings[:10]},
                    tokenizer_pref=req.tokenizer,
                )
            )

        elif req.target_type == ExpansionTargetType.LIVE_CHANGE:
            blocks.append(
                make_content_addressable_block(
                    block_type="live_change_expansion",
                    scope=target_id or "live",
                    snapshot_id=self.snapshot_id,
                    priority=80,
                    payload={
                        "live_session_active": self.live_session_active,
                        "pending_live_analysis": self.pending_live_analysis,
                        "changed_files": self.live_changed_files[:20],
                    },
                    tokenizer_pref=req.tokenizer,
                )
            )

        serialized = json.dumps([b.model_dump(mode="json") for b in blocks], sort_keys=True)
        budget = build_context_budget(
            serialized_payload=serialized,
            requested_budget=clamped_budget,
            required_minimum_budget=32,
            tokenizer_pref=req.tokenizer,
        )
        return ContextExpansionResponse(
            target_type=req.target_type,
            target_id=target_id,
            status="ok",
            freshness=self._freshness(),
            budget=budget,
            trust_boundary=build_trust_boundary(redacted_count, injection_signals),
            blocks=blocks,
            evidence=evidence_out,
            message="Expanded target successfully.",
        )
