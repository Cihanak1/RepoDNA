"""Incremental Analysis Engine: Snapshot Delta, Reverse-Dependency Closure & Conservative Fallback."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from repodna.performance.identity import is_resolver_config_file
from repodna.performance.models import (
    AnalysisMode,
    FallbackReason,
    FileFingerprint,
    SnapshotDelta,
    SnapshotManifest,
)

# If more than 50% of repository files changed, full recomputation is cleaner and faster
HIGH_CHURN_THRESHOLD = 0.50

BARREL_OR_INIT_FILENAMES = frozenset(
    {
        "__init__.py",
        "index.ts",
        "index.tsx",
        "index.js",
        "index.jsx",
        "index.mjs",
        "index.cjs",
        "mod.rs",
        "lib.rs",
    }
)


@dataclass(frozen=True)
class ExecutionPlan:
    """Explicit, inspectable execution plan selected before running analysis."""

    mode_requested: AnalysisMode
    mode_executed: str  # "warm_snapshot" | "incremental" | "full"
    fallback_reason: FallbackReason
    fallback_detail: str | None = None
    delta: SnapshotDelta | None = None
    reuse_file_cache: bool = True


def compute_snapshot_delta(
    previous: SnapshotManifest,
    current_files: dict[str, FileFingerprint],
) -> SnapshotDelta:
    """
    Compare previous SnapshotManifest against current content-verified file fingerprints.
    Detects additions, modifications, deletions, exact-content renames, resolver config changes,
    and computes the transitive reverse-dependency affected closure.
    """
    prev_files = previous.files
    prev_paths = set(prev_files.keys())
    curr_paths = set(current_files.keys())

    raw_added = sorted(curr_paths - prev_paths)
    raw_deleted = sorted(prev_paths - curr_paths)
    common = sorted(prev_paths & curr_paths)

    modified: list[str] = []
    unchanged: list[str] = []

    for path in common:
        p_fp = prev_files[path]
        c_fp = current_files[path]
        if (
            p_fp.content_sha256 != c_fp.content_sha256
            or p_fp.size_bytes != c_fp.size_bytes
            or p_fp.encoding != c_fp.encoding
            or p_fp.is_sensitive != c_fp.is_sensitive
        ):
            modified.append(path)
        else:
            unchanged.append(path)

    # Detect exact-content renames (deleted path + added path with identical SHA-256)
    deleted_by_sha: dict[str, list[str]] = {}
    for d_path in raw_deleted:
        deleted_by_sha.setdefault(prev_files[d_path].content_sha256, []).append(d_path)

    renamed: dict[str, str] = {}
    added: list[str] = []
    matched_deleted: set[str] = set()

    for a_path in raw_added:
        sha = current_files[a_path].content_sha256
        candidates = deleted_by_sha.get(sha)
        if candidates:
            old_path = candidates.pop(0)
            renamed[old_path] = a_path
            matched_deleted.add(old_path)
        else:
            added.append(a_path)

    deleted = [d for d in raw_deleted if d not in matched_deleted]

    # Check if any resolver/config file was touched
    touched_all = (
        set(added)
        | set(modified)
        | set(deleted)
        | set(renamed.keys())
        | set(renamed.values())
    )
    resolver_changed = any(is_resolver_config_file(p) for p in touched_all)

    # Compute transitive reverse-dependency affected closure
    affected = compute_affected_closure(
        previous=previous,
        current_paths=curr_paths,
        added=added,
        modified=modified,
        deleted=deleted,
        renamed=renamed,
    )

    return SnapshotDelta(
        added=added,
        modified=modified,
        deleted=deleted,
        renamed=renamed,
        unchanged=unchanged,
        affected_closure=affected,
        resolver_config_changed=resolver_changed,
    )


def compute_affected_closure(
    previous: SnapshotManifest,
    current_paths: set[str],
    added: list[str],
    modified: list[str],
    deleted: list[str],
    renamed: dict[str, str],
) -> list[str]:
    """
    Compute the conservative reverse-dependency closure of modules potentially impacted by a delta.

    Includes:
    1. Directly added, modified, and renamed destination files.
    2. Transitive reverse dependents (BFS along previous.reverse_deps) of all modified, deleted,
       renamed-source, and added files.
    3. Package barrel/init files (__init__.py, index.ts, mod.rs, etc.) in directories where files
       were added, deleted, or renamed, plus Go package sibling files in changed directories.
    4. Previously unresolved importers whenever any file was added or renamed (since a newly added
       module may now satisfy a previously unresolved import!).
    """
    seeds: set[str] = set(added) | set(modified) | set(deleted) | set(renamed.keys()) | set(renamed.values())

    # Include barrel/init files and Go package siblings in affected directories
    structural_changes = set(added) | set(deleted) | set(renamed.keys()) | set(renamed.values())
    if structural_changes:
        changed_dirs: set[str] = set()
        for p in structural_changes:
            parent = p.rsplit("/", 1)[0] if "/" in p else ""
            changed_dirs.add(parent)
            # Also include immediate parent directory for nested package __init__.py / index.ts
            if "/" in parent:
                changed_dirs.add(parent.rsplit("/", 1)[0])

        for curr_p in current_paths:
            parent = curr_p.rsplit("/", 1)[0] if "/" in curr_p else ""
            fname = curr_p.rsplit("/", 1)[-1].lower()
            if parent in changed_dirs and (fname in BARREL_OR_INIT_FILENAMES or fname.endswith(".go")):
                seeds.add(curr_p)

        # Any file that previously had unresolved internal imports could now resolve to a new/renamed file
        if added or renamed:
            for unres_file in previous.files_with_unresolved_imports:
                if unres_file in current_paths:
                    seeds.add(unres_file)

    # Also seed same-directory Go files if any Go file was modified
    for mod_p in modified:
        if mod_p.lower().endswith(".go"):
            parent = mod_p.rsplit("/", 1)[0] if "/" in mod_p else ""
            for curr_p in current_paths:
                if curr_p.lower().endswith(".go") and (curr_p.rsplit("/", 1)[0] if "/" in curr_p else "") == parent:
                    seeds.add(curr_p)

    # Transitive BFS over reverse dependency graph
    visited: set[str] = set(seeds)
    queue: deque[str] = deque(sorted(seeds))
    rev_deps = previous.reverse_deps

    while queue:
        node = queue.popleft()
        for dependent in rev_deps.get(node, ()):
            if dependent not in visited:
                visited.add(dependent)
                queue.append(dependent)

    # Return only paths that exist in the current snapshot, deterministically sorted
    return sorted(p for p in visited if p in current_paths)


def decide_execution_plan(
    mode_requested: AnalysisMode,
    use_cache: bool,
    source_type_value: str,
    exact_snapshot_hit: bool,
    previous_manifest: SnapshotManifest | None,
    current_files: dict[str, FileFingerprint],
    limits_fp: str,
    prior_cache_corrupted: bool = False,
    resolver_fp: str = "",
) -> ExecutionPlan:
    """
    Choose between warm_snapshot, incremental, and full analysis with explicit,
    honest fallback reasons whenever incremental reuse is unsafe or disabled.
    """
    if source_type_value != "local":
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="full",
            fallback_reason=FallbackReason.UNSUPPORTED_SOURCE,
            fallback_detail=f"Source type '{source_type_value}' uses ephemeral workspace; running full analysis.",
            reuse_file_cache=use_cache and mode_requested != AnalysisMode.FULL,
        )

    if not use_cache:
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="full",
            fallback_reason=FallbackReason.CACHE_BYPASSED,
            fallback_detail="Persistent cache explicitly bypassed via --no-cache / use_cache=False.",
            reuse_file_cache=False,
        )

    if mode_requested == AnalysisMode.FULL:
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="full",
            fallback_reason=FallbackReason.MODE_FORCED_FULL,
            fallback_detail="Full analysis explicitly requested via --mode full.",
            reuse_file_cache=False,
        )

    if exact_snapshot_hit:
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="warm_snapshot",
            fallback_reason=FallbackReason.NONE,
            fallback_detail=None,
            reuse_file_cache=True,
        )

    if prior_cache_corrupted and previous_manifest is None:
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="full",
            fallback_reason=FallbackReason.CACHE_CORRUPTED,
            fallback_detail="Previous cached snapshot failed integrity verification and was purged; falling back to full analysis.",
            reuse_file_cache=True,
        )

    if previous_manifest is None:
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="full",
            fallback_reason=FallbackReason.NO_COMPATIBLE_SNAPSHOT,
            fallback_detail="No prior compatible snapshot found for this repository and scan limits.",
            reuse_file_cache=True,
        )

    if previous_manifest.limits_fingerprint != limits_fp:
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="full",
            fallback_reason=FallbackReason.LIMITS_CHANGED,
            fallback_detail="Analyzer resource limits changed since previous snapshot; falling back to full analysis.",
            reuse_file_cache=True,
        )

    delta = compute_snapshot_delta(previous_manifest, current_files)

    resolver_fp_changed = bool(resolver_fp) and (
        previous_manifest.resolver_config_fingerprint != resolver_fp
    )
    if delta.resolver_config_changed or resolver_fp_changed:
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="full",
            fallback_reason=FallbackReason.RESOLVER_CONFIG_CHANGED,
            fallback_detail=(
                "Resolver, ignore, or workspace configuration changed "
                "(e.g. tsconfig.json, jsconfig.json, go.mod, pyproject.toml, .gitignore, architecture.yml); "
                "recomputing full graph."
            ),
            delta=delta,
            reuse_file_cache=True,
        )

    total_curr = max(1, len(current_files))
    churn_ratio = delta.changed_count / total_curr
    if churn_ratio > HIGH_CHURN_THRESHOLD and len(current_files) > 20:
        return ExecutionPlan(
            mode_requested=mode_requested,
            mode_executed="full",
            fallback_reason=FallbackReason.HIGH_CHURN_RATIO,
            fallback_detail=f"High repository churn ({delta.changed_count}/{len(current_files)} files changed, {churn_ratio * 100:.1f}% > 50%); running full recomputation.",
            delta=delta,
            reuse_file_cache=True,
        )

    return ExecutionPlan(
        mode_requested=mode_requested,
        mode_executed="incremental",
        fallback_reason=FallbackReason.NONE,
        fallback_detail=None,
        delta=delta,
        reuse_file_cache=True,
    )
