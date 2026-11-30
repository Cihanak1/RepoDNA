"""Agent Evidence Validation and Grounding for RepoDNA v0.11.0.

Validates evidence references against:
- Repository scope (path traversal / workspace escape rejected)
- Snapshot / revision identity
- Relative source path & source line range
- Content hash on disk (staleness detection)
- Language capability level (PARTIAL when partial static analysis)
- Secret redaction with explicit redacted_snippet_hash provenance
"""

from __future__ import annotations

from pathlib import Path

from repodna.agent.models import (
    AgentEvidenceReference,
    EvidenceValidationStatus,
    EvidenceVerificationResult,
    FreshnessMetadata,
)
from repodna.agent.safety import sanitize_untrusted_text, sha256_short
from repodna.brain.indexer import SymbolIndexer
from repodna.schemas.models import LanguageSupportLevel
from repodna.security.validators import SecurityValidationError, validate_and_resolve_evidence_path


def verify_agent_evidence(
    evidence_id: str,
    indexer: SymbolIndexer,
    repo_id: str,
    repository_name: str,
    snapshot_id: str,
    repo_root: Path | None = None,
    expected_snapshot_id: str | None = None,
) -> EvidenceVerificationResult:
    """Verifies a single evidence ID against the ledger, snapshot, and disk."""
    freshness = FreshnessMetadata(
        repo_id=repo_id,
        repository=repository_name,
        snapshot_id=snapshot_id,
        revision=indexer.revision or "WORKING_TREE",
    )

    clean_id = (evidence_id or "").strip()
    if not clean_id or len(clean_id) > 128:
        return EvidenceVerificationResult(
            evidence_id=clean_id,
            status=EvidenceValidationStatus.INVALID,
            freshness=freshness,
            details="Evidence ID is empty or exceeds maximum valid length.",
        )

    if expected_snapshot_id and expected_snapshot_id != snapshot_id:
        return EvidenceVerificationResult(
            evidence_id=clean_id,
            status=EvidenceValidationStatus.STALE,
            freshness=freshness,
            details=(
                f"Evidence belongs to snapshot '{expected_snapshot_id}', which does not match "
                f"current snapshot '{snapshot_id}'."
            ),
        )

    ev = indexer.ledger.get_by_id(clean_id)
    if ev is None:
        return EvidenceVerificationResult(
            evidence_id=clean_id,
            status=EvidenceValidationStatus.UNAVAILABLE,
            freshness=freshness,
            details=f"Evidence ID '{clean_id}' was not found in the current snapshot ledger.",
        )

    status = EvidenceValidationStatus.VERIFIED
    details = "Evidence range and content hash verified against current repository state."

    if repo_root is not None:
        try:
            resolved, _ = validate_and_resolve_evidence_path(repo_root, ev.file_path)
            if not resolved.exists():
                status = EvidenceValidationStatus.UNAVAILABLE
                details = f"Source file '{ev.file_path}' no longer exists on disk."
            else:
                disk_text = resolved.read_text(encoding="utf-8", errors="replace")
                indexer.ledger.check_staleness(ev.file_path, disk_text, indexer.revision)
                if ev.is_stale:
                    status = EvidenceValidationStatus.STALE
                    details = f"Evidence is STALE ({ev.staleness_reason.value}): {ev.staleness_details}"
        except SecurityValidationError as exc:
            return EvidenceVerificationResult(
                evidence_id=clean_id,
                status=EvidenceValidationStatus.INVALID,
                freshness=freshness,
                details=f"Security validation failed for evidence path: {exc.message}",
            )
        except OSError as exc:
            status = EvidenceValidationStatus.UNAVAILABLE
            details = f"Unable to read source file '{ev.file_path}': {exc}"

    if status == EvidenceValidationStatus.VERIFIED and ev.support_level == LanguageSupportLevel.PARTIAL_STATIC:
        status = EvidenceValidationStatus.PARTIAL
        details = "Source snippet verified, but language uses partial static analysis (not full AST)."

    safe_snip, sec_count, _ = sanitize_untrusted_text(ev.code_snippet or "")
    was_redacted = sec_count > 0 or "[REDACTED:" in safe_snip
    redacted_hash = sha256_short(safe_snip, 16) if was_redacted else None

    ref = AgentEvidenceReference(
        evidence_id=ev.evidence_id,
        repo_id=repo_id,
        snapshot_id=snapshot_id,
        revision=ev.repository_revision,
        file_path=ev.file_path,
        line_start=ev.line_start,
        line_end=ev.line_end,
        evidence_type=ev.evidence_type.value,
        symbol_name=ev.symbol_name,
        content_hash=ev.content_hash or "",
        redacted=sec_count > 0 or "[REDACTED:" in safe_snip,
        redacted_snippet_hash=redacted_hash,
        snippet=safe_snip,
        capability_level=ev.support_level.value,
        status=status,
        staleness_reason=ev.staleness_reason.value,
        confidence_reason=ev.confidence_reason,
    )

    return EvidenceVerificationResult(
        evidence_id=clean_id,
        status=status,
        freshness=freshness,
        evidence=ref,
        details=details,
    )
