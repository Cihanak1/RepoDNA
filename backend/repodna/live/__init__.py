"""RepoDNA Live Architecture Engine — continuous working-tree monitoring and streaming."""

from repodna.live.alerts import LiveAlertManager
from repodna.live.coordinator import EventCoordinator
from repodna.live.diff import LiveDiffEngine
from repodna.live.events import LiveEventBus, format_sse_event, format_sse_heartbeat
from repodna.live.filtering import LivePathFilter
from repodna.live.history import (
    LiveHistoryStore,
    LiveStatePersistence,
    summarize_live_state_for_mcp,
)
from repodna.live.models import (
    LIVE_EVENT_SCHEMA_VERSION,
    LIVE_STATE_SCHEMA_VERSION,
    AlertCategory,
    AlertStatus,
    CoalescedChangeBatch,
    FilesystemEvent,
    FreshnessLevel,
    InvalidStateTransitionError,
    LiveAlert,
    LiveAlertsResponse,
    LiveArchitectureDelta,
    LiveEventEnvelope,
    LiveEventType,
    LiveHealthDiagnostics,
    LiveHistoryEntry,
    LiveResourceLimits,
    LiveSessionCreateRequest,
    LiveSessionInfo,
    LiveSessionState,
    LiveTimelineResponse,
    NormalizedEventKind,
    WatcherBackend,
    validate_state_transition,
)
from repodna.live.observer import (
    NativeWatchfilesObserver,
    PollingFilesystemObserver,
    ResilientObserver,
)
from repodna.live.reconciliation import ReconciliationEngine, ReconciliationResult
from repodna.live.session import (
    LiveSession,
    LiveSessionManager,
    get_live_session_manager,
    validate_live_workspace_root,
)

__all__ = [
    "AlertCategory",
    "AlertStatus",
    "CoalescedChangeBatch",
    "EventCoordinator",
    "FilesystemEvent",
    "FreshnessLevel",
    "InvalidStateTransitionError",
    "LIVE_EVENT_SCHEMA_VERSION",
    "LIVE_STATE_SCHEMA_VERSION",
    "LiveAlert",
    "LiveAlertManager",
    "LiveAlertsResponse",
    "LiveArchitectureDelta",
    "LiveDiffEngine",
    "LiveEventBus",
    "LiveEventEnvelope",
    "LiveEventType",
    "LiveHealthDiagnostics",
    "LiveHistoryEntry",
    "LiveHistoryStore",
    "LivePathFilter",
    "LiveResourceLimits",
    "LiveSession",
    "LiveSessionCreateRequest",
    "LiveSessionInfo",
    "LiveSessionManager",
    "LiveSessionState",
    "LiveStatePersistence",
    "LiveTimelineResponse",
    "NativeWatchfilesObserver",
    "NormalizedEventKind",
    "PollingFilesystemObserver",
    "ReconciliationEngine",
    "ReconciliationResult",
    "ResilientObserver",
    "WatcherBackend",
    "format_sse_event",
    "format_sse_heartbeat",
    "get_live_session_manager",
    "summarize_live_state_for_mcp",
    "validate_live_workspace_root",
    "validate_state_transition",
]
