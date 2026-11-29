"""Live Architecture Engine domain models, lifecycle state machine, and typed schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from repodna.schemas.models import ScanLimits, SeverityLevel

LIVE_EVENT_SCHEMA_VERSION = "1.0"
LIVE_STATE_SCHEMA_VERSION = 1


class LiveSessionState(StrEnum):
    STARTING = "STARTING"
    WATCHING = "WATCHING"
    DEBOUNCING = "DEBOUNCING"
    ANALYZING = "ANALYZING"
    PAUSED = "PAUSED"
    DEGRADED = "DEGRADED"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


VALID_STATE_TRANSITIONS: dict[LiveSessionState, frozenset[LiveSessionState]] = {
    LiveSessionState.STARTING: frozenset(
        {
            LiveSessionState.ANALYZING,
            LiveSessionState.WATCHING,
            LiveSessionState.DEGRADED,
            LiveSessionState.STOPPING,
            LiveSessionState.FAILED,
        }
    ),
    LiveSessionState.WATCHING: frozenset(
        {
            LiveSessionState.DEBOUNCING,
            LiveSessionState.ANALYZING,
            LiveSessionState.PAUSED,
            LiveSessionState.DEGRADED,
            LiveSessionState.STOPPING,
            LiveSessionState.FAILED,
        }
    ),
    LiveSessionState.DEBOUNCING: frozenset(
        {
            LiveSessionState.ANALYZING,
            LiveSessionState.WATCHING,
            LiveSessionState.PAUSED,
            LiveSessionState.DEGRADED,
            LiveSessionState.STOPPING,
            LiveSessionState.FAILED,
        }
    ),
    LiveSessionState.ANALYZING: frozenset(
        {
            LiveSessionState.WATCHING,
            LiveSessionState.DEBOUNCING,
            LiveSessionState.PAUSED,
            LiveSessionState.DEGRADED,
            LiveSessionState.STOPPING,
            LiveSessionState.FAILED,
        }
    ),
    LiveSessionState.PAUSED: frozenset(
        {
            LiveSessionState.WATCHING,
            LiveSessionState.ANALYZING,
            LiveSessionState.DEGRADED,
            LiveSessionState.STOPPING,
            LiveSessionState.FAILED,
        }
    ),
    LiveSessionState.DEGRADED: frozenset(
        {
            LiveSessionState.WATCHING,
            LiveSessionState.DEBOUNCING,
            LiveSessionState.ANALYZING,
            LiveSessionState.PAUSED,
            LiveSessionState.STOPPING,
            LiveSessionState.FAILED,
        }
    ),
    LiveSessionState.STOPPING: frozenset(
        {
            LiveSessionState.STOPPED,
            LiveSessionState.FAILED,
        }
    ),
    LiveSessionState.STOPPED: frozenset(),
    LiveSessionState.FAILED: frozenset(
        {
            LiveSessionState.STOPPING,
            LiveSessionState.STOPPED,
        }
    ),
}


class InvalidStateTransitionError(ValueError):
    """Raised when an invalid live session lifecycle transition is attempted."""

    def __init__(self, current: LiveSessionState, target: LiveSessionState) -> None:
        super().__init__(f"Invalid live session state transition: {current.value} -> {target.value}")
        self.current = current
        self.target = target


def validate_state_transition(current: LiveSessionState, target: LiveSessionState) -> None:
    """Validate that transitioning from `current` to `target` is permitted."""
    if current == target:
        return
    allowed = VALID_STATE_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidStateTransitionError(current, target)


class FreshnessLevel(StrEnum):
    VERIFIED_CURRENT = "VERIFIED_CURRENT"
    CHANGE_PENDING = "CHANGE_PENDING"
    ANALYZING = "ANALYZING"
    STALE = "STALE"
    UNKNOWN = "UNKNOWN"
    DEGRADED = "DEGRADED"


class WatcherBackend(StrEnum):
    NATIVE_WATCHFILES = "native_watchfiles"
    POLLING_FALLBACK = "polling_fallback"
    DISABLED = "disabled"


class NormalizedEventKind(StrEnum):
    CREATED = "CREATED"
    MODIFIED = "MODIFIED"
    DELETED = "DELETED"
    MOVED = "MOVED"
    DIRECTORY_CHANGED = "DIRECTORY_CHANGED"
    CONFIG_CHANGED = "CONFIG_CHANGED"
    WATCH_OVERFLOW = "WATCH_OVERFLOW"
    WATCH_ERROR = "WATCH_ERROR"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"


class LiveEventType(StrEnum):
    SESSION_STARTED = "session_started"
    SESSION_STATE_CHANGED = "session_state_changed"
    FILESYSTEM_BATCH = "filesystem_batch"
    ANALYSIS_STARTED = "analysis_started"
    ANALYSIS_PROGRESS = "analysis_progress"
    ANALYSIS_COMPLETED = "analysis_completed"
    ANALYSIS_SUPERSEDED = "analysis_superseded"
    ANALYSIS_FAILED = "analysis_failed"
    ARCHITECTURE_DELTA = "architecture_delta"
    ALERT_CREATED = "alert_created"
    ALERT_RESOLVED = "alert_resolved"
    SNAPSHOT_PUBLISHED = "snapshot_published"
    QUALITY_UPDATED = "quality_updated"
    FRESHNESS_CHANGED = "freshness_changed"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    STREAM_RESET = "stream_reset"
    SESSION_STOPPED = "session_stopped"


class AlertCategory(StrEnum):
    NEW_CYCLE = "NEW_CYCLE"
    CONTRACT_REGRESSION = "CONTRACT_REGRESSION"
    COUPLING_INCREASE = "COUPLING_INCREASE"
    COVERAGE_REGRESSION = "COVERAGE_REGRESSION"
    RESOLVER_FAILURE = "RESOLVER_FAILURE"
    STALE_ANALYSIS = "STALE_ANALYSIS"
    WATCHER_DEGRADED = "WATCHER_DEGRADED"


class AlertStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    UNKNOWN = "UNKNOWN"


class LiveResourceLimits(BaseModel):
    """Configurable bounded resource limits for a live architecture session."""

    model_config = ConfigDict(extra="forbid")

    debounce_ms: int = Field(default=350, ge=50, le=5000)
    max_batch_wait_ms: int = Field(default=2000, ge=200, le=15000)
    max_pending_events: int = Field(default=2000, ge=16, le=20000)
    max_replay_events: int = Field(default=500, ge=16, le=5000)
    max_subscriber_queue: int = Field(default=256, ge=8, le=2048)
    max_history_entries: int = Field(default=200, ge=10, le=2000)
    max_history_bytes: int = Field(default=8 * 1024 * 1024, ge=65536, le=64 * 1024 * 1024)
    max_event_payload_bytes: int = Field(default=64 * 1024, ge=4096, le=512 * 1024)
    reconcile_interval_seconds: float = Field(default=60.0, ge=2.0, le=3600.0)
    poll_interval_ms: int = Field(default=500, ge=100, le=10000)
    idle_timeout_seconds: float = Field(default=3600.0, ge=30.0, le=86400.0)
    max_observer_restarts: int = Field(default=5, ge=1, le=20)
    workers: int | None = Field(default=None, ge=1, le=32)


class LiveSessionCreateRequest(BaseModel):
    """Explicit opt-in request to start monitoring a local workspace."""

    model_config = ConfigDict(extra="forbid")

    target: str = Field(min_length=1, max_length=1024, description="Local repository directory path.")
    limits: ScanLimits = Field(default_factory=ScanLimits)
    live_limits: LiveResourceLimits = Field(default_factory=LiveResourceLimits)
    force_polling: bool = Field(default=False, description="Force pure-Python polling observer fallback.")
    use_cache: bool = Field(default=True, description="Use v0.8.0 persistent SQLite WAL cache.")
    persist_history: bool = Field(default=True, description="Persist bounded live timeline locally.")


class FilesystemEvent(BaseModel):
    """Normalized, boundary-verified filesystem event."""

    kind: NormalizedEventKind
    rel_path: str = Field(default="", description="Normalized POSIX path relative to canonical repo root.")
    dest_rel_path: str | None = Field(default=None, description="Destination POSIX path for MOVED events.")
    is_directory: bool = False
    is_config: bool = False
    is_git_metadata: bool = False
    observed_at_monotonic: float = Field(default=0.0)
    detail: str | None = None


class CoalescedChangeBatch(BaseModel):
    """Coalesced batch of normalized filesystem events ready for scheduling."""

    batch_id: str
    change_generation: int
    raw_event_count: int
    coalesced_paths: list[str] = Field(default_factory=list)
    created_paths: list[str] = Field(default_factory=list)
    modified_paths: list[str] = Field(default_factory=list)
    deleted_paths: list[str] = Field(default_factory=list)
    moved_paths: dict[str, str] = Field(default_factory=dict)
    config_changed: bool = False
    git_metadata_changed: bool = False
    requires_reconciliation: bool = False
    overflow_detected: bool = False
    first_event_monotonic: float = 0.0
    flushed_at_monotonic: float = 0.0
    reason: str = "debounce"


class SymbolDeltaItem(BaseModel):
    """Statically detected symbol addition, removal, or signature/kind change."""

    file_id: str
    symbol_name: str
    kind: str
    change_type: str  # "added" | "removed" | "changed"
    line_before: int | None = None
    line_after: int | None = None


class EdgeChangeItem(BaseModel):
    """Typed dependency edge change between verified snapshots."""

    source: str
    target: str
    change_type: str  # "added" | "removed" | "changed"
    import_names_before: list[str] = Field(default_factory=list)
    import_names_after: list[str] = Field(default_factory=list)
    in_cycle: bool = False


class RenamedModuleDelta(BaseModel):
    """Module rename detection with explicit confidence disclosure."""

    old_path: str
    new_path: str
    confidence: float = Field(ge=0.0, le=1.0)
    status: str  # "verified" | "candidate"
    reason: str


class CycleDeltaSummary(BaseModel):
    id: str
    nodes: list[str]
    length: int
    severity: SeverityLevel
    description: str


class CouplingHotspotDelta(BaseModel):
    file_id: str
    fan_in_before: int
    fan_in_after: int
    fan_in_delta: int
    fan_out_before: int
    fan_out_after: int
    fan_out_delta: int
    instability_before: float
    instability_after: float
    instability_delta: float
    is_new_hotspot: bool = False


class ContractDeltaItem(BaseModel):
    rule_id: str
    rule_title: str
    severity: str
    source_file: str
    target_file: str
    line: int
    message: str


class LiveArchitectureDelta(BaseModel):
    """Typed architectural delta between two verified working-tree snapshots."""

    delta_id: str
    before_snapshot_identity: str | None = None
    after_snapshot_identity: str
    computed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    has_architectural_changes: bool = False
    confidence: str = "high"  # "high" | "medium" | "low"
    completeness: str = "complete"  # "complete" | "partial" | "truncated"
    caveats: list[str] = Field(default_factory=list)

    added_modules: list[str] = Field(default_factory=list)
    removed_modules: list[str] = Field(default_factory=list)
    renamed_modules: list[RenamedModuleDelta] = Field(default_factory=list)

    added_edges: list[EdgeChangeItem] = Field(default_factory=list)
    removed_edges: list[EdgeChangeItem] = Field(default_factory=list)
    changed_edges: list[EdgeChangeItem] = Field(default_factory=list)

    new_cycles: list[CycleDeltaSummary] = Field(default_factory=list)
    resolved_cycles: list[CycleDeltaSummary] = Field(default_factory=list)
    persisting_cycles_count: int = 0

    new_contract_violations: list[ContractDeltaItem] = Field(default_factory=list)
    resolved_contract_violations: list[ContractDeltaItem] = Field(default_factory=list)

    coupling_deltas: list[CouplingHotspotDelta] = Field(default_factory=list)
    new_high_coupling_hotspots: list[str] = Field(default_factory=list)

    symbol_changes: list[SymbolDeltaItem] = Field(default_factory=list)
    public_interface_changes: list[SymbolDeltaItem] = Field(default_factory=list)

    health_score_before: float | None = None
    health_score_after: float | None = None
    health_score_delta: float | None = None

    ast_coverage_before_pct: float = 0.0
    ast_coverage_after_pct: float = 0.0
    coverage_delta_pct: float = 0.0
    coverage_regressed: bool = False
    coverage_recovered: bool = False
    evidence_freshness_changed: bool = False
    summary_text: str = ""


class LiveAlert(BaseModel):
    """Deduplicated architectural or operational alert with honest lifecycle tracking."""

    alert_id: str
    category: AlertCategory
    severity: SeverityLevel
    confidence: str = "high"  # "high" | "medium" | "low"
    title: str
    explanation: str
    affected_modules: list[str] = Field(default_factory=list)
    before_snapshot_identity: str | None = None
    after_snapshot_identity: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    first_observed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_observed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    resolved_at: datetime | None = None
    acknowledged_at: datetime | None = None
    status: AlertStatus = AlertStatus.ACTIVE
    resolution_state: str = "unresolved"  # "unresolved" | "resolved" | "unknown_coverage_drop"
    is_underlying_issue_present: bool = True
    occurrence_count: int = 1


class LiveHistoryEntry(BaseModel):
    """Bounded working-tree live timeline entry (metadata + delta only, zero raw source)."""

    entry_id: str
    session_id: str
    session_generation: int
    event_kind: str  # "initial_analysis" | "live_update" | "reconciliation" | "paused" | "resumed" | "degraded"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    change_generation: int = 0
    changed_file_count: int = 0
    changed_paths_preview: list[str] = Field(default_factory=list)
    analysis_duration_ms: int = 0
    analysis_mode_executed: str | None = None
    reused_files: int = 0
    reparsed_files: int = 0
    snapshot_identity: str | None = None
    previous_snapshot_identity: str | None = None
    snapshot_available: bool = True
    freshness: FreshnessLevel = FreshnessLevel.VERIFIED_CURRENT
    has_architectural_changes: bool = False
    new_alert_ids: list[str] = Field(default_factory=list)
    resolved_alert_ids: list[str] = Field(default_factory=list)
    delta: LiveArchitectureDelta | None = None
    summary: str = ""


class LiveHealthDiagnostics(BaseModel):
    """Operational telemetry and queue/watcher health diagnostics."""

    watcher_backend: WatcherBackend = WatcherBackend.NATIVE_WATCHFILES
    watcher_alive: bool = False
    watcher_restarts: int = 0
    last_error: str | None = None
    degraded_reason: str | None = None
    pending_events_count: int = 0
    queue_high_water_mark: int = 0
    overflow_count: int = 0
    total_raw_events: int = 0
    total_batches_flushed: int = 0
    total_analyses_completed: int = 0
    total_analyses_superseded: int = 0
    total_analyses_failed: int = 0
    total_reconciliations: int = 0
    active_subscribers: int = 0
    slow_subscriber_resets: int = 0
    last_analysis_duration_ms: int = 0
    last_reused_files: int = 0
    last_reparsed_files: int = 0
    last_reconciliation_at: datetime | None = None
    last_analysis_phase: str = "idle"
    current_analysis_progress_pct: float = 0.0
    history_entries_count: int = 0
    history_estimated_bytes: int = 0


class LiveSessionInfo(BaseModel):
    """Authoritative public state of a Live Architecture Engine session."""

    session_id: str
    workspace_identity: str
    repo_name: str
    canonical_root: str
    session_generation: int = 1
    state: LiveSessionState = LiveSessionState.STARTING
    freshness: FreshnessLevel = FreshnessLevel.UNKNOWN
    last_verified_snapshot_identity: str | None = None
    last_analysis_id: str | None = None
    quality_freshness: FreshnessLevel = FreshnessLevel.UNKNOWN
    quality_findings_count: int = 0
    quality_snapshot_identity: str | None = None
    quality_ruleset_fingerprint: str | None = None
    latest_observed_change_generation: int = 0
    published_change_generation: int = 0
    pending_changes_count: int = 0
    pending_paths_preview: list[str] = Field(default_factory=list)
    analysis_in_progress: bool = False
    watcher_backend: WatcherBackend = WatcherBackend.NATIVE_WATCHFILES
    health_status: str = "healthy"  # "healthy" | "degraded" | "stopped" | "failed"
    active_alerts_count: int = 0
    limits: LiveResourceLimits = Field(default_factory=LiveResourceLimits)
    diagnostics: LiveHealthDiagnostics = Field(default_factory=LiveHealthDiagnostics)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_active_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_verified_at: datetime | None = None
    owner_pid: int | None = None


class LiveEventEnvelope(BaseModel):
    """Typed, schema-versioned SSE / CLI JSONL event envelope."""

    schema_version: str = LIVE_EVENT_SCHEMA_VERSION
    session_id: str
    session_generation: int
    event_id: str
    sequence: int
    event_type: LiveEventType
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    snapshot_identity: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class LiveTimelineResponse(BaseModel):
    """Response payload for GET /api/live/sessions/{session_id}/history."""

    session_id: str
    workspace_identity: str
    total_entries: int
    max_entries: int
    entries: list[LiveHistoryEntry] = Field(default_factory=list)


class LiveAlertsResponse(BaseModel):
    """Response payload for GET /api/live/sessions/{session_id}/alerts."""

    session_id: str
    workspace_identity: str
    active_count: int
    acknowledged_count: int
    resolved_count: int
    unknown_count: int
    alerts: list[LiveAlert] = Field(default_factory=list)
