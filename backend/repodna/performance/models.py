"""Typed models and reusable artifact contracts for RepoDNA Performance Engine."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from repodna.schemas.models import (
    LanguageSupportLevel,
    SymbolItem,
)
from repodna.schemas.models import (
    PerformanceMetrics as PerformanceMetrics,
)


class AnalysisMode(StrEnum):
    AUTO = "auto"
    FULL = "full"
    INCREMENTAL = "incremental"


class CacheStatus(StrEnum):
    HIT = "hit"
    PARTIAL = "partial"
    MISS = "miss"
    BYPASSED = "bypassed"
    RECOVERED = "recovered"


class FallbackReason(StrEnum):
    NONE = "none"
    MODE_FORCED_FULL = "mode_forced_full"
    CACHE_BYPASSED = "cache_bypassed"
    NO_COMPATIBLE_SNAPSHOT = "no_compatible_snapshot"
    RESOLVER_CONFIG_CHANGED = "resolver_config_changed"
    LIMITS_CHANGED = "limits_changed"
    HIGH_CHURN_RATIO = "high_churn_ratio"
    CACHE_CORRUPTED = "cache_corrupted"
    UNSUPPORTED_SOURCE = "unsupported_source"
    INCREMENTAL_RECOVERY = "incremental_recovery"


class CachedRawImport(BaseModel):
    """Serializable version of RawImportStatement for Layer-1 artifact caching."""

    module_specifier: str
    imported_names: list[str] = Field(default_factory=list)
    line: int = 1
    is_relative: bool = False
    relative_level: int = 0
    is_dynamic: bool = False


class FileFingerprint(BaseModel):
    """Content-verified fingerprint for a single repository file."""

    rel_path: str
    content_sha256: str
    size_bytes: int
    encoding: str = "utf-8"
    is_sensitive: bool = False


class CachedFileArtifact(BaseModel):
    """Content-addressable Layer-1 file parse artifact (independent of Git revision)."""

    schema_version: int = 2
    content_sha256: str
    language: str
    support_level: LanguageSupportLevel
    lines_total: int
    lines_code: int
    lines_comment: int
    lines_blank: int
    raw_imports: list[CachedRawImport] = Field(default_factory=list)
    symbols: list[SymbolItem] = Field(default_factory=list)
    parser_used: str = "none"
    secret_warnings: list[str] = Field(default_factory=list)


class CachedBrainFileArtifact(BaseModel):
    """Content-addressable Layer-1 deep symbol/reference extraction artifact."""

    schema_version: int = 2
    content_sha256: str
    file_path: str
    symbols: list[dict[str, Any]] = Field(default_factory=list)
    references: list[dict[str, Any]] = Field(default_factory=list)
    evidence_items: list[dict[str, Any]] = Field(default_factory=list)


class SnapshotManifest(BaseModel):
    """Immutable inventory of a repository snapshot for incremental delta calculation."""

    schema_version: int = 2
    repo_identity: str
    snapshot_identity: str
    git_commit_sha: str | None = None
    limits_fingerprint: str
    resolver_config_fingerprint: str
    tsconfig_aliases: dict[str, list[str]] = Field(default_factory=dict)
    go_modules: dict[str, str] = Field(default_factory=dict)
    files: dict[str, FileFingerprint] = Field(default_factory=dict)
    # Reverse dependency adjacency (target_file -> list of source_files importing target)
    reverse_deps: dict[str, list[str]] = Field(default_factory=dict)
    # Files that had unresolved internal imports in this snapshot
    files_with_unresolved_imports: list[str] = Field(default_factory=list)


class SnapshotDelta(BaseModel):
    """Classification of changes between a prior SnapshotManifest and current files."""

    added: list[str] = Field(default_factory=list)
    modified: list[str] = Field(default_factory=list)
    deleted: list[str] = Field(default_factory=list)
    renamed: dict[str, str] = Field(default_factory=dict)  # old_path -> new_path
    unchanged: list[str] = Field(default_factory=list)
    affected_closure: list[str] = Field(default_factory=list)
    resolver_config_changed: bool = False

    @property
    def changed_count(self) -> int:
        return len(self.added) + len(self.modified) + len(self.deleted) + len(self.renamed)


class WorkspaceCacheSummary(BaseModel):
    """Per-repository cache usage breakdown."""

    repo_identity: str
    repo_label: str
    snapshot_count: int
    total_size_bytes: int
    last_accessed_at: float


class CacheStatsReport(BaseModel):
    """Comprehensive persistent cache status and storage quota report."""

    cache_dir: str
    db_path: str
    schema_version: int
    total_file_artifacts: int
    total_repo_snapshots: int
    total_brain_artifacts: int
    total_workspaces: int
    total_size_bytes: int
    physical_disk_bytes: int = 0
    logical_payload_bytes: int = 0
    wal_size_bytes: int = 0
    free_pages_bytes: int = 0
    quota_bytes: int
    usage_pct: float
    corrupted_entries_recovered: int = 0
    workspaces: list[WorkspaceCacheSummary] = Field(default_factory=list)
