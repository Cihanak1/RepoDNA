"""Bounded Read-Only Unified Diff / Patch Intelligence for RepoDNA v0.11.0.

Security & safety guarantees:
- Treats all patch text as UNTRUSTED input.
- Rejects path traversal ('..') and absolute paths.
- Explicitly marks binary patches and unsupported formats as unsupported.
- Enforces strict limits on patch size, file count, hunk count, and line count.
- Never executes git apply, shell commands, or repository code.
- Never modifies any file on disk.
- Optional in-memory textual projection is strictly exact (fail-closed if context lines mismatch;
  never applies fuzzy patches) and receives a distinct `hypothetical_snapshot_id`.
"""

from __future__ import annotations

import re
from pathlib import Path

from repodna.agent.models import (
    MAX_PATCH_BYTES,
    MAX_PATCH_FILES,
    MAX_PATCH_HUNKS,
    MAX_PATCH_LINES,
    FreshnessMetadata,
    HypotheticalRisk,
    PatchFileChange,
    PatchInspectionReport,
)
from repodna.agent.safety import build_trust_boundary, sanitize_untrusted_text, sha256_short
from repodna.schemas.models import AnalysisResult
from repodna.security.validators import SecurityValidationError, validate_and_resolve_evidence_path

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_DEF_RE = re.compile(
    r"^\s*(?:async\s+)?(?:def|class|function|interface|struct|enum|type|fn|func|public|private|protected|internal)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_IMPORT_RE = re.compile(
    r"^\s*(?:import\s+.+|from\s+\S+\s+import\s+.+|using\s+\S+;|#include\s+.+|use\s+\S+)"
)


def _normalize_diff_path(raw: str) -> tuple[str | None, bool]:
    """Normalizes a diff header path (stripping a/ or b/). Returns (norm_path_or_none, is_safe)."""
    cleaned = raw.strip().strip('"').split("\t", 1)[0].strip()
    if cleaned in ("/dev/null", "dev/null", ""):
        return None, True
    if cleaned.startswith(("a/", "b/")):
        cleaned = cleaned[2:]
    cleaned = cleaned.replace("\\", "/")
    if cleaned.startswith("/") or (len(cleaned) >= 2 and cleaned[1] == ":"):
        return cleaned, False
    parts = cleaned.split("/")
    if any(p == ".." for p in parts):
        return cleaned, False
    return cleaned.lstrip("./"), True


def _try_exact_in_memory_projection(
    original_lines: list[str],
    hunks: list[tuple[int, int, list[str]]],
) -> tuple[str | None, str | None]:
    """Fail-closed exact in-memory unified diff projection. Never applies fuzzy matching."""
    result = list(original_lines)
    offset = 0
    for old_start, _old_count, hunk_lines in hunks:
        idx = max(0, old_start - 1 + offset)
        new_chunk: list[str] = []
        cursor = idx
        for hline in hunk_lines:
            if not hline:
                continue
            prefix = hline[0]
            body = hline[1:]
            if prefix == " ":
                if cursor >= len(result) or result[cursor] != body:
                    return None, f"Exact context mismatch at line {cursor + 1}; fail-closed (no fuzzy patching)."
                new_chunk.append(body)
                cursor += 1
            elif prefix == "-":
                if cursor >= len(result) or result[cursor] != body:
                    return None, f"Exact deletion mismatch at line {cursor + 1}; fail-closed (no fuzzy patching)."
                cursor += 1
            elif prefix == "+":
                new_chunk.append(body)
            elif prefix == "\\":
                continue
        result[idx:cursor] = new_chunk
        offset += len(new_chunk) - (cursor - idx)
    return "\n".join(result), None


def inspect_unified_diff(
    patch_text: str,
    analysis: AnalysisResult,
    repo_id: str,
    snapshot_id: str,
    repo_root: Path | None = None,
    revision: str = "WORKING_TREE",
) -> PatchInspectionReport:
    """Parses and analyzes a unified diff strictly read-only with bounded limits."""
    raw_bytes = patch_text.encode("utf-8", errors="replace")
    patch_byte_len = len(raw_bytes)
    hyp_snapshot_id = f"hyp_{sha256_short(f'{snapshot_id}:{sha256_short(patch_text, 16)}', 14)}"

    freshness = FreshnessMetadata(
        repo_id=repo_id,
        repository=analysis.repo_name,
        snapshot_id=snapshot_id,
        revision=revision,
    )

    limitations: list[str] = [
        "Patch inspection is strictly read-only and never modifies working-tree files or runs git apply."
    ]
    if patch_byte_len > MAX_PATCH_BYTES:
        limitations.append(
            f"Patch rejected: size {patch_byte_len:,} bytes exceeds maximum limit of {MAX_PATCH_BYTES:,} bytes."
        )
        return PatchInspectionReport(
            freshness=freshness,
            hypothetical_snapshot_id=hyp_snapshot_id,
            patch_bytes=patch_byte_len,
            limitations=limitations,
        )

    lines = patch_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    if len(lines) > MAX_PATCH_LINES:
        limitations.append(
            f"Patch rejected: {len(lines):,} lines exceeds maximum limit of {MAX_PATCH_LINES:,} lines."
        )
        return PatchInspectionReport(
            freshness=freshness,
            hypothetical_snapshot_id=hyp_snapshot_id,
            patch_bytes=patch_byte_len,
            limitations=limitations,
        )

    _, redacted_count, injection_signals = sanitize_untrusted_text(patch_text)

    files_by_id = {f.id: f for f in analysis.files}
    file_changes: list[PatchFileChange] = []
    unsupported_files: list[str] = []
    rejected_paths: list[str] = []

    total_hunks = 0
    total_added = 0
    total_deleted = 0

    current_old: str | None = None
    current_new: str | None = None
    current_is_binary = False
    current_added = 0
    current_deleted = 0
    current_hunks_list: list[tuple[int, int, list[str]]] = []
    active_hunk: tuple[int, int, list[str]] | None = None
    added_syms: list[str] = []
    removed_syms: list[str] = []
    added_imports: list[str] = []
    removed_imports: list[str] = []

    def _flush_current() -> None:
        nonlocal current_old, current_new, current_is_binary, current_added, current_deleted
        nonlocal current_hunks_list, active_hunk, added_syms, removed_syms, added_imports, removed_imports
        if active_hunk is not None:
            current_hunks_list.append(active_hunk)
            active_hunk = None
        if current_old is None and current_new is None:
            return

        target_path = current_new or current_old or ""
        if current_is_binary:
            unsupported_files.append(target_path)
            file_changes.append(
                PatchFileChange(
                    file_path=target_path,
                    old_path=current_old if current_old != target_path else None,
                    change_type="binary",
                )
            )
        else:
            if current_old is None and current_new is not None:
                ctype = "added"
            elif current_new is None and current_old is not None:
                ctype = "deleted"
            elif current_old and current_new and current_old != current_new:
                ctype = "renamed"
            else:
                ctype = "modified"

            # Potential signature changes: symbol appears in both removed and added lines
            sig_changes = sorted(set(added_syms) & set(removed_syms))

            # Optional exact in-memory projection (fail-closed)
            proj_ok = False
            proj_err: str | None = None
            if repo_root is not None and ctype in ("modified", "renamed") and current_hunks_list:
                try:
                    resolved, _ = validate_and_resolve_evidence_path(repo_root, target_path)
                    if resolved.exists():
                        orig_text = resolved.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
                        projected, proj_err = _try_exact_in_memory_projection(
                            orig_text.splitlines(), current_hunks_list
                        )
                        proj_ok = projected is not None
                    else:
                        proj_err = "Target file does not exist on disk for projection."
                except SecurityValidationError as exc:
                    proj_err = exc.message
                except OSError as exc:
                    proj_err = str(exc)

            file_changes.append(
                PatchFileChange(
                    file_path=target_path,
                    old_path=current_old if current_old != target_path else None,
                    change_type=ctype,
                    added_lines=current_added,
                    deleted_lines=current_deleted,
                    hunk_count=len(current_hunks_list),
                    added_symbols=sorted(set(added_syms))[:25],
                    removed_symbols=sorted(set(removed_syms))[:25],
                    potential_signature_changes=sig_changes[:20],
                    added_imports=sorted(set(added_imports))[:20],
                    removed_imports=sorted(set(removed_imports))[:20],
                    projection_applied=proj_ok,
                    projection_error=proj_err,
                )
            )

        current_old = None
        current_new = None
        current_is_binary = False
        current_added = 0
        current_deleted = 0
        current_hunks_list = []
        added_syms = []
        removed_syms = []
        added_imports = []
        removed_imports = []

    skip_current_file = False

    for line in lines:
        if line.startswith("diff --git "):
            _flush_current()
            skip_current_file = False
            if len(file_changes) >= MAX_PATCH_FILES:
                limitations.append(f"Reached maximum file limit ({MAX_PATCH_FILES}); remaining diff truncated.")
                break
            continue

        if line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            current_is_binary = True
            continue

        if line.startswith("--- "):
            if current_old is not None or current_new is not None:
                _flush_current()
                skip_current_file = False
            raw_old = line[4:]
            norm_old, safe_old = _normalize_diff_path(raw_old)
            if not safe_old:
                rejected_paths.append(raw_old.strip())
                skip_current_file = True
                continue
            current_old = norm_old
            continue

        if line.startswith("+++ "):
            if skip_current_file:
                continue
            raw_new = line[4:]
            norm_new, safe_new = _normalize_diff_path(raw_new)
            if not safe_new:
                rejected_paths.append(raw_new.strip())
                skip_current_file = True
                current_old = None
                continue
            current_new = norm_new
            continue

        if skip_current_file or current_is_binary:
            continue

        hunk_match = _HUNK_HEADER_RE.match(line)
        if hunk_match:
            if active_hunk is not None:
                current_hunks_list.append(active_hunk)
            total_hunks += 1
            if total_hunks > MAX_PATCH_HUNKS:
                limitations.append(f"Reached maximum hunk limit ({MAX_PATCH_HUNKS}); remaining hunks skipped.")
                active_hunk = None
                break
            old_start = int(hunk_match.group(1))
            old_count = int(hunk_match.group(2) or "1")
            active_hunk = (old_start, old_count, [])
            continue

        if active_hunk is not None and line[:1] in ("+", "-", " ", "\\"):
            active_hunk[2].append(line)
            if line.startswith("+") and not line.startswith("+++"):
                current_added += 1
                total_added += 1
                body = line[1:]
                dm = _DEF_RE.match(body)
                if dm:
                    added_syms.append(dm.group(1))
                if _IMPORT_RE.match(body):
                    safe_imp, _, _ = sanitize_untrusted_text(body.strip())
                    added_imports.append(safe_imp[:140])
            elif line.startswith("-") and not line.startswith("---"):
                current_deleted += 1
                total_deleted += 1
                body = line[1:]
                dm = _DEF_RE.match(body)
                if dm:
                    removed_syms.append(dm.group(1))
                if _IMPORT_RE.match(body):
                    safe_imp, _, _ = sanitize_untrusted_text(body.strip())
                    removed_imports.append(safe_imp[:140])

    _flush_current()

    # Correlate changed files against existing architecture constraints and quality risks
    touched_files = {fc.file_path for fc in file_changes}
    arch_constraints: list[str] = []
    quality_risks: list[str] = []
    hypothetical_risks: list[HypotheticalRisk] = []

    for af in analysis.health_report.findings:
        overlap = sorted(set(af.affected_files) & touched_files)
        if overlap:
            arch_constraints.append(f"[{af.rule_id}] {af.title} (touches {', '.join(overlap[:3])})")

    for fc in file_changes:
        node = files_by_id.get(fc.file_path)
        if node and node.is_hub and (fc.potential_signature_changes or fc.removed_symbols):
            hypothetical_risks.append(
                HypotheticalRisk(
                    risk_id=f"hyp_patch_hub_{sha256_short(fc.file_path, 8)}",
                    category="hub_signature_change",
                    severity="warning",
                    is_hypothetical=True,
                    description=(
                        f"Hypothetical breaking-change risk: patch modifies/removes symbols in hub '{fc.file_path}' "
                        f"(fan_in={node.fan_in})."
                    ),
                    involved_modules=[fc.file_path],
                )
            )
        if fc.added_imports:
            quality_risks.append(
                f"{fc.file_path}: adds {len(fc.added_imports)} import line(s); verify no new circular dependencies post-edit."
            )

    if rejected_paths:
        limitations.append(
            f"Rejected {len(rejected_paths)} unsafe path(s) (path traversal or absolute path)."
        )

    return PatchInspectionReport(
        freshness=freshness,
        hypothetical_snapshot_id=hyp_snapshot_id,
        read_only_guarantee=True,
        patch_bytes=patch_byte_len,
        total_files=len(file_changes),
        total_hunks=total_hunks,
        total_added_lines=total_added,
        total_deleted_lines=total_deleted,
        file_changes=file_changes,
        unsupported_files=sorted(set(unsupported_files)),
        rejected_paths=sorted(set(rejected_paths)),
        relevant_architectural_constraints=arch_constraints[:20],
        relevant_quality_risks=quality_risks[:20],
        hypothetical_risks=hypothetical_risks[:20],
        limitations=limitations,
        trust_boundary=build_trust_boundary(redacted_count, injection_signals),
    )
