"""Generation-aware Live Architecture Session scheduler and bounded Multi-Workspace Session Manager."""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from repodna.contract.evaluator import ContractEvaluator
from repodna.contract.loader import find_contract_file, load_contract_file
from repodna.core.analyzer import (
    ScanCancelledError,
    ScanTimeoutError,
    run_repository_analysis,
)
from repodna.live.alerts import LiveAlertManager
from repodna.live.coordinator import EventCoordinator
from repodna.live.diff import LiveDiffEngine
from repodna.live.events import LiveEventBus
from repodna.live.filtering import LivePathFilter
from repodna.live.history import LiveHistoryStore, LiveStatePersistence
from repodna.live.models import (
    AlertCategory,
    CoalescedChangeBatch,
    FilesystemEvent,
    FreshnessLevel,
    LiveAlert,
    LiveArchitectureDelta,
    LiveEventType,
    LiveHealthDiagnostics,
    LiveHistoryEntry,
    LiveResourceLimits,
    LiveSessionCreateRequest,
    LiveSessionInfo,
    LiveSessionState,
    NormalizedEventKind,
    WatcherBackend,
    validate_state_transition,
)
from repodna.live.observer import ResilientObserver
from repodna.live.reconciliation import ReconciliationEngine
from repodna.performance.cache import PersistentPerformanceCache, get_performance_cache
from repodna.performance.identity import compute_repo_identity
from repodna.schemas.models import (
    AnalysisResult,
    ScanLimits,
    ScanRequest,
    ScanStatus,
    SeverityLevel,
    SourceType,
)
from repodna.security.validators import SecurityValidationError, validate_local_directory

logger = logging.getLogger("repodna.live.session")

DEFAULT_MAX_CONCURRENT_SESSIONS = 4

AnalysisRunner = Callable[..., AnalysisResult]
SnapshotPublishedHook = Callable[[AnalysisResult], None]


def validate_live_workspace_root(raw_path: str) -> Path:
    """
    Validate a local directory for opt-in live monitoring.
    Reuses `validate_local_directory` AND additionally refuses monitoring the user's entire
    home directory root (preventing accidental home-directory watching).
    """
    resolved = validate_local_directory(raw_path)
    try:
        home_dir = Path.home().resolve()
        if resolved == home_dir:
            raise SecurityValidationError(
                "HOME_DIR_WATCH_BLOCKED",
                "Monitoring the user home directory root is blocked. Select a specific project repository.",
            )
    except SecurityValidationError:
        raise
    except OSError:
        pass
    return resolved


class LiveSession:
    """
    Authoritative, generation-aware Live Architecture Engine session for one canonical repository root.

    Core invariants:
    - Single analysis engine: delegates exclusively to v0.8.0 `run_repository_analysis`.
    - At most ONE authoritative analysis in flight at any time per session.
    - No stale publication: an analysis started at `start_gen` is rejected as `analysis_superseded`
      if `observed_change_generation` advanced or the session stopped/paused during analysis.
    - Anti-starvation: never runs an infinite cancel/restart storm on continuous edits; finishes the
      active analysis cleanly and coalesces all concurrent edits into one bounded follow-up pass.
    - Manual scan isolation: uses a session-private cancel flag and never cancels manual `/api/jobs`.
    """

    def __init__(
        self,
        *,
        root_path: Path,
        scan_limits: ScanLimits | None = None,
        live_limits: LiveResourceLimits | None = None,
        force_polling: bool = False,
        use_cache: bool = True,
        persist_history: bool = True,
        session_id: str | None = None,
        session_generation: int = 1,
        cache: PersistentPerformanceCache | None = None,
        persistence: LiveStatePersistence | None = None,
        analysis_runner: AnalysisRunner = run_repository_analysis,
        on_snapshot_published: SnapshotPublishedHook | None = None,
        start_observer: bool = True,
    ) -> None:
        self.root_resolved = validate_live_workspace_root(str(root_path))
        self.repo_name = self.root_resolved.name or str(self.root_resolved)
        self.workspace_identity = compute_repo_identity(
            self.root_resolved, SourceType.LOCAL.value, str(self.root_resolved)
        )
        self.session_id = session_id or f"live_{uuid.uuid4().hex[:12]}"
        self.session_generation = max(1, int(session_generation))
        self.scan_limits = scan_limits or ScanLimits()
        self.live_limits = live_limits or LiveResourceLimits()
        self.force_polling = force_polling
        self.use_cache = use_cache
        self.persist_history = persist_history
        self._start_observer_enabled = start_observer

        self._cache = cache if cache is not None else (get_performance_cache() if use_cache else None)
        self._persistence = persistence if persist_history else None
        self._analysis_runner = analysis_runner
        self._on_snapshot_published = on_snapshot_published

        self._lock = threading.RLock()
        self._wake_event = threading.Event()
        self._stop_event = threading.Event()
        self._analysis_cancel_event = threading.Event()

        self._state = LiveSessionState.STARTING
        self._freshness = FreshnessLevel.UNKNOWN
        self._created_at = datetime.now(UTC)
        self._last_active_at = self._created_at
        self._last_verified_at: datetime | None = None
        self._owner_pid = os.getpid()

        self._observed_change_generation = 0
        self._published_change_generation = 0
        self._state_version = 0
        self._persisted_state_version = 0
        self._analysis_in_progress = False
        self._pending_reconcile_reason: str | None = "initial_startup"
        self._last_reconcile_mono = 0.0
        self._last_reconcile_at: datetime | None = None
        self._last_heartbeat_mono = time.monotonic()

        self._last_verified_result: AnalysisResult | None = None
        self._last_verified_snapshot_identity: str | None = None
        self._last_verified_file_hashes: dict[str, str] = {}
        self._known_snapshot_ids: set[str] = set()
        self._last_delta: LiveArchitectureDelta | None = None
        self._quality_freshness = FreshnessLevel.UNKNOWN
        self._quality_findings_count = 0
        self._quality_snapshot_identity: str | None = None
        self._quality_ruleset_fingerprint: str | None = None
        self._last_quality_report: object | None = None

        # Operational diagnostics counters
        self._degraded_reason: str | None = None
        self._last_error: str | None = None
        self._total_analyses_completed = 0
        self._total_analyses_superseded = 0
        self._total_analyses_failed = 0
        self._total_reconciliations = 0
        self._last_analysis_duration_ms = 0
        self._last_reused_files = 0
        self._last_reparsed_files = 0
        self._last_analysis_phase = "starting"
        self._current_analysis_progress_pct = 0.0

        # Sub-components
        self._path_filter = LivePathFilter(self.root_resolved)
        self._coordinator = EventCoordinator(
            debounce_ms=self.live_limits.debounce_ms,
            max_batch_wait_ms=self.live_limits.max_batch_wait_ms,
            max_pending_events=self.live_limits.max_pending_events,
        )
        self._reconciler = ReconciliationEngine(
            root_path=self.root_resolved,
            limits=self.scan_limits,
            workers=self.live_limits.workers,
        )
        self._alerts = LiveAlertManager()
        self._history = LiveHistoryStore(
            session_id=self.session_id,
            workspace_identity=self.workspace_identity,
            max_entries=self.live_limits.max_history_entries,
            max_bytes=self.live_limits.max_history_bytes,
            persistence=self._persistence,
            perf_cache=self._cache,
        )
        self._event_bus = LiveEventBus(
            session_id=self.session_id,
            session_generation=self.session_generation,
            max_replay_events=self.live_limits.max_replay_events,
            max_subscriber_queue=self.live_limits.max_subscriber_queue,
            max_payload_bytes=self.live_limits.max_event_payload_bytes,
        )
        self._observer = ResilientObserver(
            root_path=self.root_resolved,
            path_filter=self._path_filter,
            on_event=self._on_observer_event,
            on_status_change=self._on_observer_status_change,
            force_polling=self.force_polling,
            poll_interval_ms=self.live_limits.poll_interval_ms,
            max_restarts=self.live_limits.max_observer_restarts,
        )

        self._scheduler_thread: threading.Thread | None = None
        self._initial_ready_event = threading.Event()
        self._last_batch_for_next_run: CoalescedChangeBatch | None = None

    @property
    def event_bus(self) -> LiveEventBus:
        return self._event_bus

    @property
    def alert_manager(self) -> LiveAlertManager:
        return self._alerts

    @property
    def history_store(self) -> LiveHistoryStore:
        return self._history

    def start(self, *, wait_initial_seconds: float = 0.0) -> LiveSessionInfo:
        """Start observer and generation-aware scheduler loop."""
        with self._lock:
            if self._scheduler_thread is not None and self._scheduler_thread.is_alive():
                return self.get_info()
            self._stop_event.clear()
            self._analysis_cancel_event.clear()

        if self._start_observer_enabled:
            self._observer.start()

        self._event_bus.publish(
            LiveEventType.SESSION_STARTED,
            {
                "repo_name": self.repo_name,
                "workspace_identity": self.workspace_identity,
                "watcher_backend": self._observer.backend.value,
                "limits": self.live_limits.model_dump(mode="json"),
            },
        )
        self._persist_state()

        self._scheduler_thread = threading.Thread(
            target=self._scheduler_loop,
            name=f"repodna_live_{self.session_id[:12]}",
            daemon=True,
        )
        self._scheduler_thread.start()
        self._wake_event.set()

        if wait_initial_seconds > 0.0:
            self._initial_ready_event.wait(timeout=wait_initial_seconds)

        return self.get_info()

    def wait_until_idle(self, timeout: float = 15.0) -> bool:
        """Wait until initial analysis and all queued changes settle (primarily for tests & CLI)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                settled = (
                    self._initial_ready_event.is_set()
                    and not self._analysis_in_progress
                    and self._pending_reconcile_reason is None
                    and not self._coordinator.has_pending()
                    and self._published_change_generation == self._observed_change_generation
                    and (
                        self._persistence is None
                        or self._persisted_state_version >= self._state_version
                    )
                    and self._state in (
                        LiveSessionState.WATCHING,
                        LiveSessionState.PAUSED,
                        LiveSessionState.DEGRADED,
                        LiveSessionState.STOPPED,
                        LiveSessionState.FAILED,
                    )
                )
            if settled:
                return True
            time.sleep(0.025)
        return False

    def _transition_state_locked(self, target: LiveSessionState, reason: str = "") -> bool:
        if self._state == target:
            return False
        validate_state_transition(self._state, target)
        prev = self._state
        self._state = target
        self._state_version += 1
        self._last_active_at = datetime.now(UTC)
        self._event_bus.publish(
            LiveEventType.SESSION_STATE_CHANGED,
            {
                "from_state": prev.value,
                "to_state": target.value,
                "reason": reason,
            },
            snapshot_identity=self._last_verified_snapshot_identity,
        )
        return True

    def _set_freshness_locked(self, target: FreshnessLevel, reason: str = "") -> None:
        if self._freshness == target:
            return
        prev = self._freshness
        self._freshness = target
        self._state_version += 1
        self._event_bus.publish(
            LiveEventType.FRESHNESS_CHANGED,
            {
                "from_freshness": prev.value,
                "to_freshness": target.value,
                "reason": reason,
            },
            snapshot_identity=self._last_verified_snapshot_identity,
        )

    def _on_observer_status_change(
        self, backend: WatcherBackend, degraded_reason: str | None
    ) -> None:
        with self._lock:
            self._degraded_reason = degraded_reason
            if degraded_reason and self._state not in (
                LiveSessionState.STOPPING,
                LiveSessionState.STOPPED,
                LiveSessionState.FAILED,
                LiveSessionState.PAUSED,
            ):
                if self._state != LiveSessionState.ANALYZING:
                    self._transition_state_locked(LiveSessionState.DEGRADED, reason=degraded_reason)
                self._set_freshness_locked(FreshnessLevel.DEGRADED, reason=degraded_reason)
                alert = self._alerts.set_operational_alert(
                    category=AlertCategory.WATCHER_DEGRADED,
                    subject_key="observer_degraded",
                    severity=SeverityLevel.WARNING,
                    title="Filesystem watcher degraded",
                    explanation=degraded_reason,
                    snapshot_identity=self._last_verified_snapshot_identity,
                )
                if alert is not None:
                    self._event_bus.publish(
                        LiveEventType.ALERT_CREATED,
                        alert.model_dump(mode="json"),
                        snapshot_identity=self._last_verified_snapshot_identity,
                    )
            elif degraded_reason is None:
                resolved = self._alerts.clear_operational_alert(
                    category=AlertCategory.WATCHER_DEGRADED,
                    subject_key="observer_degraded",
                    snapshot_identity=self._last_verified_snapshot_identity,
                )
                if resolved is not None:
                    self._event_bus.publish(
                        LiveEventType.ALERT_RESOLVED,
                        resolved.model_dump(mode="json"),
                        snapshot_identity=self._last_verified_snapshot_identity,
                    )
        self._persist_state()

    def inject_event(self, event: FilesystemEvent) -> None:
        """Public hook for injecting a normalized event (for testing & synthetic scenarios)."""
        self._on_observer_event(event)

    def _on_observer_event(self, event: FilesystemEvent) -> None:
        """Lightweight, non-blocking callback from filesystem observer thread."""
        with self._lock:
            if self._state in (
                LiveSessionState.STOPPING,
                LiveSessionState.STOPPED,
                LiveSessionState.FAILED,
                LiveSessionState.PAUSED,
            ):
                return

            _, overflow_now = self._coordinator.enqueue(event)
            self._observed_change_generation += 1
            self._last_active_at = datetime.now(UTC)

            if event.kind == NormalizedEventKind.WATCH_ERROR:
                self._last_error = event.detail or "Watcher error"
                self._degraded_reason = self._last_error
                self._pending_reconcile_reason = "watcher_error"
                if self._state != LiveSessionState.ANALYZING:
                    self._transition_state_locked(LiveSessionState.DEGRADED, reason=self._last_error)
                self._set_freshness_locked(FreshnessLevel.DEGRADED, reason=self._last_error)
                alert = self._alerts.set_operational_alert(
                    category=AlertCategory.WATCHER_DEGRADED,
                    subject_key="observer_error",
                    severity=SeverityLevel.WARNING,
                    title="Filesystem observer error",
                    explanation=self._last_error,
                    snapshot_identity=self._last_verified_snapshot_identity,
                )
                if alert is not None:
                    self._event_bus.publish(
                        LiveEventType.ALERT_CREATED,
                        alert.model_dump(mode="json"),
                        snapshot_identity=self._last_verified_snapshot_identity,
                    )

            if overflow_now or event.kind in (
                NormalizedEventKind.WATCH_OVERFLOW,
                NormalizedEventKind.RECONCILIATION_REQUIRED,
            ):
                reason = event.detail or "Event queue overflow; authoritative reconciliation required."
                self._degraded_reason = reason
                self._pending_reconcile_reason = "queue_overflow"
                if self._state != LiveSessionState.ANALYZING:
                    self._transition_state_locked(LiveSessionState.DEGRADED, reason=reason)
                self._set_freshness_locked(FreshnessLevel.DEGRADED, reason=reason)
                self._event_bus.publish(
                    LiveEventType.RECONCILIATION_REQUIRED,
                    {"reason": reason, "overflow": overflow_now},
                    snapshot_identity=self._last_verified_snapshot_identity,
                )
                alert = self._alerts.set_operational_alert(
                    category=AlertCategory.WATCHER_DEGRADED,
                    subject_key="queue_overflow",
                    severity=SeverityLevel.WARNING,
                    title="Event queue overflow — reconciling workspace",
                    explanation=reason,
                    snapshot_identity=self._last_verified_snapshot_identity,
                )
                if alert is not None:
                    self._event_bus.publish(
                        LiveEventType.ALERT_CREATED,
                        alert.model_dump(mode="json"),
                        snapshot_identity=self._last_verified_snapshot_identity,
                    )
            else:
                if self._state == LiveSessionState.WATCHING:
                    self._transition_state_locked(LiveSessionState.DEBOUNCING, reason="filesystem_change")
                if not self._analysis_in_progress:
                    self._set_freshness_locked(FreshnessLevel.CHANGE_PENDING, reason="filesystem_change")

        self._wake_event.set()

    def pause(self) -> LiveSessionInfo:
        """Pause live monitoring honestly; marks freshness STALE so paused data is never claimed current."""
        with self._lock:
            if self._state in (LiveSessionState.STOPPING, LiveSessionState.STOPPED, LiveSessionState.FAILED):
                return self.get_info()
            if self._state == LiveSessionState.PAUSED:
                return self.get_info()

            self._transition_state_locked(LiveSessionState.PAUSED, reason="user_paused")
            self._set_freshness_locked(FreshnessLevel.STALE, reason="session_paused")
            self._analysis_cancel_event.set()
            self._coordinator.clear_pending()

            entry = LiveHistoryEntry(
                entry_id=f"hist_{uuid.uuid4().hex[:12]}",
                session_id=self.session_id,
                session_generation=self.session_generation,
                event_kind="paused",
                change_generation=self._observed_change_generation,
                snapshot_identity=self._last_verified_snapshot_identity,
                freshness=FreshnessLevel.STALE,
                summary="Live monitoring paused by user; architectural freshness is no longer guaranteed.",
            )
            self._history.append(entry)

        # Stop observer while paused (zero idle CPU, resume triggers authoritative reconciliation)
        if self._start_observer_enabled:
            self._observer.stop(timeout=2.0)

        self._persist_state()
        return self.get_info()

    def resume(self) -> LiveSessionInfo:
        """Resume a paused live session, restart observer, and force full SHA-256 reconciliation."""
        with self._lock:
            if self._state != LiveSessionState.PAUSED:
                return self.get_info()
            self._analysis_cancel_event.clear()
            self._observed_change_generation += 1
            self._pending_reconcile_reason = "resumed_from_pause"
            self._transition_state_locked(LiveSessionState.WATCHING, reason="user_resumed")
            self._set_freshness_locked(FreshnessLevel.CHANGE_PENDING, reason="resumed_reconciliation_pending")

            entry = LiveHistoryEntry(
                entry_id=f"hist_{uuid.uuid4().hex[:12]}",
                session_id=self.session_id,
                session_generation=self.session_generation,
                event_kind="resumed",
                change_generation=self._observed_change_generation,
                snapshot_identity=self._last_verified_snapshot_identity,
                freshness=FreshnessLevel.CHANGE_PENDING,
                summary="Live monitoring resumed; authoritative workspace reconciliation queued.",
            )
            self._history.append(entry)

        if self._start_observer_enabled:
            self._observer.start()

        self._persist_state()
        self._wake_event.set()
        return self.get_info()

    def request_reconcile(self, reason: str = "manual_reconcile") -> LiveSessionInfo:
        """Request immediate authoritative SHA-256 reconciliation."""
        with self._lock:
            if self._state in (LiveSessionState.STOPPING, LiveSessionState.STOPPED, LiveSessionState.FAILED):
                return self.get_info()
            if self._state == LiveSessionState.PAUSED:
                # Allow manual reconcile even when paused? No — keep honest paused semantics unless resumed,
                # OR run one-off reconcile while staying paused. Let's mark pending and wake if not paused.
                return self.get_info()
            self._observed_change_generation += 1
            self._pending_reconcile_reason = reason
            self._set_freshness_locked(FreshnessLevel.CHANGE_PENDING, reason=reason)
            self._event_bus.publish(
                LiveEventType.RECONCILIATION_REQUIRED,
                {"reason": reason},
                snapshot_identity=self._last_verified_snapshot_identity,
            )
        self._wake_event.set()
        return self.get_info()

    def stop(self, timeout: float = 5.0) -> LiveSessionInfo:
        """Idempotently stop watcher, cancel in-flight live analysis, drain scheduler, and close SSE streams."""
        with self._lock:
            if self._state == LiveSessionState.STOPPED:
                return self.get_info()
            if self._state != LiveSessionState.STOPPING:
                try:
                    self._transition_state_locked(LiveSessionState.STOPPING, reason="session_stop")
                except Exception:
                    self._state = LiveSessionState.STOPPING
            self._stop_event.set()
            self._analysis_cancel_event.set()
            self._coordinator.clear_pending()
            self._wake_event.set()
            sched_thread = self._scheduler_thread

        # Stop observer outside lock to prevent deadlocks with observer callbacks
        self._observer.stop(timeout=min(2.5, timeout))

        if (
            sched_thread is not None
            and sched_thread.is_alive()
            and sched_thread is not threading.current_thread()
        ):
            sched_thread.join(timeout=timeout)

        with self._lock:
            self._scheduler_thread = None
            self._analysis_in_progress = False
            if self._state != LiveSessionState.STOPPED:
                try:
                    self._transition_state_locked(LiveSessionState.STOPPED, reason="shutdown_complete")
                except Exception:
                    self._state = LiveSessionState.STOPPED
            self._event_bus.publish(
                LiveEventType.SESSION_STOPPED,
                {"session_id": self.session_id, "reason": "stopped"},
                snapshot_identity=self._last_verified_snapshot_identity,
            )

        self._persist_state()
        self._event_bus.close_all()
        return self.get_info()

    def _scheduler_loop(self) -> None:
        """Single authoritative per-session scheduler thread."""
        try:
            while not self._stop_event.is_set():
                wait_s = self._compute_next_wait_seconds()
                self._wake_event.wait(timeout=wait_s)
                self._wake_event.clear()

                if self._stop_event.is_set():
                    break

                with self._lock:
                    if self._state in (
                        LiveSessionState.STOPPING,
                        LiveSessionState.STOPPED,
                        LiveSessionState.FAILED,
                    ):
                        continue
                    if self._state == LiveSessionState.PAUSED:
                        # Refresh cross-process WAL heartbeat every 30s while paused so MCP never
                        # falsely reports an alive paused session as dead/stopped.
                        now_hb = time.monotonic()
                        need_hb = (now_hb - self._last_heartbeat_mono) >= 30.0
                        if need_hb:
                            self._last_heartbeat_mono = now_hb
                        if need_hb:
                            pass
                        else:
                            continue
                if self._state == LiveSessionState.PAUSED:
                    self._persist_state()
                    continue

                now = time.monotonic()
                if (now - self._last_heartbeat_mono) >= 30.0:
                    self._last_heartbeat_mono = now
                    self._persist_state()
                batch = self._coordinator.flush(now=now, force=False)
                reconcile_reason: str | None = None

                with self._lock:
                    if batch is not None:
                        self._event_bus.publish(
                            LiveEventType.FILESYSTEM_BATCH,
                            {
                                "batch_id": batch.batch_id,
                                "change_generation": batch.change_generation,
                                "raw_event_count": batch.raw_event_count,
                                "coalesced_count": len(batch.coalesced_paths),
                                "paths_preview": batch.coalesced_paths[:20],
                                "config_changed": batch.config_changed,
                                "git_metadata_changed": batch.git_metadata_changed,
                                "overflow_detected": batch.overflow_detected,
                                "reason": batch.reason,
                            },
                            snapshot_identity=self._last_verified_snapshot_identity,
                        )
                        if batch.requires_reconciliation or batch.overflow_detected or batch.config_changed:
                            reconcile_reason = batch.reason
                        self._last_batch_for_next_run = batch

                    if self._pending_reconcile_reason is not None:
                        reconcile_reason = self._pending_reconcile_reason
                        self._pending_reconcile_reason = None
                    elif (
                        self._last_reconcile_mono > 0.0
                        and (now - self._last_reconcile_mono) >= self.live_limits.reconcile_interval_seconds
                        and not self._coordinator.has_pending()
                    ):
                        reconcile_reason = "periodic_reconciliation"

                    needs_run = (
                        batch is not None
                        or reconcile_reason is not None
                        or (
                            self._last_verified_result is not None
                            and self._published_change_generation < self._observed_change_generation
                            and not self._coordinator.has_pending()
                        )
                    )

                if needs_run:
                    self._execute_authoritative_cycle(
                        batch=batch,
                        reconcile_reason=reconcile_reason,
                    )
        except Exception as exc:
            logger.exception("Live session %s scheduler crashed", self.session_id)
            with self._lock:
                self._last_error = str(exc)
                self._analysis_in_progress = False
                if self._state not in (LiveSessionState.STOPPING, LiveSessionState.STOPPED):
                    try:
                        self._transition_state_locked(LiveSessionState.FAILED, reason=str(exc))
                    except Exception:
                        self._state = LiveSessionState.FAILED
            self._persist_state()
        finally:
            self._initial_ready_event.set()

    def _compute_next_wait_seconds(self) -> float:
        with self._lock:
            if self._pending_reconcile_reason is not None:
                return 0.01
            if self._state == LiveSessionState.PAUSED:
                return 0.5

        deadline = self._coordinator.next_flush_deadline()
        if deadline is not None:
            rem = deadline - time.monotonic()
            return max(0.01, min(0.5, rem))

        with self._lock:
            if (
                self._last_verified_result is not None
                and self._published_change_generation < self._observed_change_generation
            ):
                return 0.02
            if self._last_reconcile_mono > 0.0:
                rem_rec = self.live_limits.reconcile_interval_seconds - (
                    time.monotonic() - self._last_reconcile_mono
                )
                return max(0.05, min(1.0, rem_rec))
        return 0.25

    def _execute_authoritative_cycle(
        self,
        *,
        batch: CoalescedChangeBatch | None,
        reconcile_reason: str | None,
    ) -> None:
        """
        Execute one authoritative reconciliation + incremental analysis cycle with strict
        generation validation and superseded result rejection.
        """
        with self._lock:
            if self._stop_event.is_set() or self._state in (
                LiveSessionState.PAUSED,
                LiveSessionState.STOPPING,
                LiveSessionState.STOPPED,
                LiveSessionState.FAILED,
            ):
                return
            start_gen = self._observed_change_generation
            start_session_gen = self.session_generation
            prev_result = self._last_verified_result
            prev_snap_id = self._last_verified_snapshot_identity
            prev_hashes = dict(self._last_verified_file_hashes)

            self._analysis_in_progress = True
            self._last_analysis_phase = "reconciling"
            self._current_analysis_progress_pct = 5.0
            self._transition_state_locked(
                LiveSessionState.ANALYZING,
                reason=reconcile_reason or (batch.reason if batch else "live_update"),
            )
            self._set_freshness_locked(FreshnessLevel.ANALYZING, reason="analysis_started")

        self._event_bus.publish(
            LiveEventType.ANALYSIS_STARTED,
            {
                "start_generation": start_gen,
                "reconcile_reason": reconcile_reason,
                "changed_paths_count": len(batch.coalesced_paths) if batch else 0,
            },
            snapshot_identity=prev_snap_id,
        )
        self._persist_state()

        t_cycle_start = time.perf_counter()
        try:
            # Step 1: Authoritative SHA-256 manifest + Git/config reconciliation
            rec = self._reconciler.reconcile(
                previous_snapshot_identity=prev_snap_id,
                is_cancelled=self._is_live_cancelled,
            )
            with self._lock:
                self._total_reconciliations += 1
                self._last_reconcile_mono = time.monotonic()
                self._last_reconcile_at = datetime.now(UTC)

            if not rec.workspace_accessible:
                err_msg = rec.error_detail or "Workspace root is inaccessible."
                with self._lock:
                    self._analysis_in_progress = False
                    self._last_error = err_msg
                    self._degraded_reason = err_msg
                    if not self._stop_event.is_set() and self._state == LiveSessionState.ANALYZING:
                        self._transition_state_locked(LiveSessionState.DEGRADED, reason=err_msg)
                        self._set_freshness_locked(FreshnessLevel.DEGRADED, reason=err_msg)
                    alert = self._alerts.set_operational_alert(
                        category=AlertCategory.WATCHER_DEGRADED,
                        subject_key="workspace_inaccessible",
                        severity=SeverityLevel.CRITICAL,
                        title="Workspace root inaccessible",
                        explanation=err_msg,
                        snapshot_identity=prev_snap_id,
                    )
                    if alert is not None:
                        self._event_bus.publish(
                            LiveEventType.ALERT_CREATED,
                            alert.model_dump(mode="json"),
                            snapshot_identity=prev_snap_id,
                        )
                self._event_bus.publish(
                    LiveEventType.ANALYSIS_FAILED,
                    {"error_code": "WORKSPACE_INACCESSIBLE", "message": err_msg},
                    snapshot_identity=prev_snap_id,
                )
                self._persist_state()
                self._initial_ready_event.set()
                return

            # Fast no-op path: manifest SHA-256 + config + git state identical to last verified snapshot!
            if prev_result is not None and not rec.changed_since_previous:
                with self._lock:
                    self._analysis_in_progress = False
                    self._last_analysis_phase = "idle"
                    self._current_analysis_progress_pct = 100.0
                    if self._stop_event.is_set() or self._state != LiveSessionState.ANALYZING:
                        return
                    if self._observed_change_generation != start_gen or self._coordinator.has_pending():
                        self._set_freshness_locked(FreshnessLevel.CHANGE_PENDING, reason="new_events_during_reconcile")
                        self._transition_state_locked(LiveSessionState.DEBOUNCING, reason="pending_changes")
                        self._wake_event.set()
                        return
                    self._published_change_generation = start_gen
                    self._last_verified_at = datetime.now(UTC)
                    self._degraded_reason = None
                    self._clear_recovery_alerts_locked(prev_snap_id)
                    next_state = (
                        LiveSessionState.DEGRADED
                        if self._observer.degraded_reason
                        else LiveSessionState.WATCHING
                    )
                    self._transition_state_locked(next_state, reason="reconciled_unchanged")
                    self._set_freshness_locked(
                        FreshnessLevel.DEGRADED if next_state == LiveSessionState.DEGRADED else FreshnessLevel.VERIFIED_CURRENT,
                        reason="reconciled_unchanged",
                    )
                    if reconcile_reason and reconcile_reason != "periodic_reconciliation":
                        self._history.append(
                            LiveHistoryEntry(
                                entry_id=f"hist_{uuid.uuid4().hex[:12]}",
                                session_id=self.session_id,
                                session_generation=self.session_generation,
                                event_kind="reconciliation",
                                change_generation=start_gen,
                                changed_file_count=0,
                                analysis_duration_ms=int(rec.duration_ms),
                                snapshot_identity=prev_snap_id,
                                previous_snapshot_identity=prev_snap_id,
                                freshness=self._freshness,
                                has_architectural_changes=False,
                                summary=f"Reconciliation ({reconcile_reason}) verified zero semantic drift.",
                            )
                        )
                self._persist_state()
                self._initial_ready_event.set()
                return

            # Step 2: Run v0.8.0 Performance Engine (`run_repository_analysis`) as the single analysis engine
            def _on_progress(
                status: ScanStatus, msg: str, pct: float, disc: int, proc: int
            ) -> None:
                with self._lock:
                    self._last_analysis_phase = status.value
                    self._current_analysis_progress_pct = round(pct, 1)
                self._event_bus.publish(
                    LiveEventType.ANALYSIS_PROGRESS,
                    {
                        "phase": status.value,
                        "message": msg,
                        "progress_percent": round(pct, 1),
                        "files_discovered": disc,
                        "files_processed": proc,
                    },
                    snapshot_identity=prev_snap_id,
                )

            req = ScanRequest(
                source_type=SourceType.LOCAL,
                target=str(self.root_resolved),
                limits=self.scan_limits,
                analysis_mode="auto",
                use_cache=self.use_cache,
                workers=self.live_limits.workers,
            )
            result = self._analysis_runner(
                req,
                on_progress=_on_progress,
                is_cancelled=self._is_live_cancelled,
                cache=self._cache,
            )

            # Step 3: Post-analysis generation & lifecycle invariant check (NO STALE PUBLICATION!)
            duration_ms = max(1, int((time.perf_counter() - t_cycle_start) * 1000))
            after_snap_id = (
                result.performance.snapshot_identity
                if result.performance and result.performance.snapshot_identity
                else rec.snapshot_identity or result.analysis_id
            )

            with self._lock:
                # Reject if stopped, paused, or session generation changed
                if (
                    self._stop_event.is_set()
                    or self._state != LiveSessionState.ANALYZING
                    or self.session_generation != start_session_gen
                ):
                    self._analysis_in_progress = False
                    self._last_analysis_phase = "idle"
                    self._current_analysis_progress_pct = 100.0
                    self._total_analyses_superseded += 1
                    self._event_bus.publish(
                        LiveEventType.ANALYSIS_SUPERSEDED,
                        {
                            "reason": f"session_state_{self._state.value.lower()}",
                            "start_generation": start_gen,
                            "current_generation": self._observed_change_generation,
                            "discarded_snapshot_identity": after_snap_id,
                        },
                        snapshot_identity=self._last_verified_snapshot_identity,
                    )
                    return

                # Reject as current if newer filesystem events arrived while analyzing!
                if (
                    self._observed_change_generation != start_gen
                    or self._coordinator.has_pending()
                    or self._pending_reconcile_reason is not None
                ):
                    self._analysis_in_progress = False
                    self._last_analysis_phase = "idle"
                    self._current_analysis_progress_pct = 100.0
                    self._total_analyses_superseded += 1
                    self._event_bus.publish(
                        LiveEventType.ANALYSIS_SUPERSEDED,
                        {
                            "reason": "newer_filesystem_changes_observed",
                            "start_generation": start_gen,
                            "current_generation": self._observed_change_generation,
                            "superseded_snapshot_identity": after_snap_id,
                        },
                        snapshot_identity=self._last_verified_snapshot_identity,
                    )
                    self._transition_state_locked(
                        LiveSessionState.DEBOUNCING, reason="superseded_reconverging"
                    )
                    self._set_freshness_locked(
                        FreshnessLevel.CHANGE_PENDING, reason="superseded_by_newer_changes"
                    )
                    self._wake_event.set()
                    self._persist_state()
                    return

            # Step 4: Compute typed architectural delta & evaluate Live Guardian alerts
            delta = LiveDiffEngine.compute_delta(
                before=prev_result,
                after=result,
                root_path=self.root_resolved,
                before_file_hashes=prev_hashes or None,
                after_file_hashes=rec.file_hashes or None,
            )

            if prev_result is None:
                # Establish session baseline so pre-existing cycles/contract violations aren't misreported as new
                baseline_contract_keys: set[tuple[str, str, str]] = set()
                c_file = find_contract_file(self.root_resolved)
                if c_file is not None:
                    try:
                        c_obj = load_contract_file(c_file)
                        c_rep = ContractEvaluator(contract=c_obj).evaluate(result)
                        baseline_contract_keys = {
                            (v.rule_id, v.source_file, v.target_file) for v in c_rep.violations
                        }
                    except Exception:
                        pass
                self._alerts.initialize_baseline(result, contract_keys=baseline_contract_keys)
                new_alerts: list[LiveAlert] = []
                resolved_alerts: list[LiveAlert] = []
            else:
                new_alerts, resolved_alerts = self._alerts.evaluate_delta(
                    delta=delta, after=result
                )

            # Step 5: Atomic publication under lock (re-check generation one final time!)
            with self._lock:
                self._analysis_in_progress = False
                self._last_analysis_phase = "idle"
                self._current_analysis_progress_pct = 100.0
                if (
                    self._stop_event.is_set()
                    or self._state != LiveSessionState.ANALYZING
                    or self.session_generation != start_session_gen
                    or self._observed_change_generation != start_gen
                ):
                    self._total_analyses_superseded += 1
                    self._event_bus.publish(
                        LiveEventType.ANALYSIS_SUPERSEDED,
                        {
                            "reason": "superseded_before_atomic_publish",
                            "start_generation": start_gen,
                            "current_generation": self._observed_change_generation,
                            "superseded_snapshot_identity": after_snap_id,
                        },
                        snapshot_identity=self._last_verified_snapshot_identity,
                    )
                    if self._state == LiveSessionState.ANALYZING and not self._stop_event.is_set():
                        self._transition_state_locked(LiveSessionState.DEBOUNCING, reason="reconverging")
                        self._set_freshness_locked(FreshnessLevel.CHANGE_PENDING, reason="reconverging")
                        self._wake_event.set()
                    return

                self._last_verified_result = result
                self._last_verified_snapshot_identity = after_snap_id
                if (
                    self._quality_snapshot_identity is not None
                    and self._quality_snapshot_identity != after_snap_id
                ):
                    self._quality_freshness = FreshnessLevel.STALE
                self._last_verified_file_hashes = dict(rec.file_hashes)
                self._known_snapshot_ids.add(after_snap_id)
                self._last_delta = delta
                self._published_change_generation = start_gen
                self._last_verified_at = datetime.now(UTC)
                self._total_analyses_completed += 1
                self._last_analysis_duration_ms = duration_ms
                if result.performance:
                    self._last_reused_files = result.performance.reused_files
                    self._last_reparsed_files = result.performance.reparsed_files
                else:
                    self._last_reused_files = 0
                    self._last_reparsed_files = result.total_files

                # Clear transient overflow/inaccessible operational alerts after verified snapshot
                cleared_ops = self._clear_recovery_alerts_locked(after_snap_id)
                resolved_alerts.extend(cleared_ops)

                # Record bounded live history entry
                event_kind = (
                    "initial_analysis"
                    if prev_result is None
                    else ("reconciliation" if reconcile_reason else "live_update")
                )
                changed_preview = (
                    batch.coalesced_paths[:15]
                    if batch is not None
                    else (
                        delta.added_modules[:5]
                        + delta.removed_modules[:5]
                        + [e.source for e in delta.added_edges[:5]]
                    )
                )
                hist_entry = LiveHistoryEntry(
                    entry_id=f"hist_{uuid.uuid4().hex[:12]}",
                    session_id=self.session_id,
                    session_generation=self.session_generation,
                    event_kind=event_kind,
                    change_generation=start_gen,
                    changed_file_count=(
                        len(batch.coalesced_paths)
                        if batch is not None
                        else (
                            (result.performance.modified_files + result.performance.added_files + result.performance.deleted_files)
                            if result.performance
                            else 0
                        )
                    ),
                    changed_paths_preview=changed_preview,
                    analysis_duration_ms=duration_ms,
                    analysis_mode_executed=(
                        result.performance.analysis_mode_executed if result.performance else "full"
                    ),
                    reused_files=self._last_reused_files,
                    reparsed_files=self._last_reparsed_files,
                    snapshot_identity=after_snap_id,
                    previous_snapshot_identity=prev_snap_id,
                    snapshot_available=True,
                    freshness=(
                        FreshnessLevel.DEGRADED
                        if self._observer.degraded_reason
                        else FreshnessLevel.VERIFIED_CURRENT
                    ),
                    has_architectural_changes=delta.has_architectural_changes,
                    new_alert_ids=[a.alert_id for a in new_alerts],
                    resolved_alert_ids=[a.alert_id for a in resolved_alerts],
                    delta=delta,
                    summary=delta.summary_text,
                )
                self._history.append(hist_entry)

                # Notify API result store hook so `/api/analyses/{id}/*` works seamlessly
                if self._on_snapshot_published is not None:
                    try:
                        self._on_snapshot_published(result)
                    except Exception:
                        logger.debug("Snapshot published hook raised", exc_info=True)

                # Publish ordered typed SSE events
                self._event_bus.publish(
                    LiveEventType.ANALYSIS_COMPLETED,
                    {
                        "analysis_id": result.analysis_id,
                        "duration_ms": duration_ms,
                        "total_files": result.total_files,
                        "total_edges": len(result.edges),
                        "cycle_count": len(result.cycles),
                        "health_score": result.health_report.overall_score,
                        "health_grade": result.health_report.grade,
                        "analysis_mode_executed": (
                            result.performance.analysis_mode_executed if result.performance else "full"
                        ),
                        "reused_files": self._last_reused_files,
                        "reparsed_files": self._last_reparsed_files,
                    },
                    snapshot_identity=after_snap_id,
                )
                self._event_bus.publish(
                    LiveEventType.ARCHITECTURE_DELTA,
                    delta.model_dump(mode="json"),
                    snapshot_identity=after_snap_id,
                )
                for alert in new_alerts:
                    self._event_bus.publish(
                        LiveEventType.ALERT_CREATED,
                        alert.model_dump(mode="json"),
                        snapshot_identity=after_snap_id,
                    )
                for alert in resolved_alerts:
                    self._event_bus.publish(
                        LiveEventType.ALERT_RESOLVED,
                        alert.model_dump(mode="json"),
                        snapshot_identity=after_snap_id,
                    )
                self._event_bus.publish(
                    LiveEventType.SNAPSHOT_PUBLISHED,
                    {
                        "analysis_id": result.analysis_id,
                        "snapshot_identity": after_snap_id,
                        "published_generation": start_gen,
                        "has_architectural_changes": delta.has_architectural_changes,
                        "active_alerts_count": self._alerts.active_count(),
                    },
                    snapshot_identity=after_snap_id,
                )

                next_state = (
                    LiveSessionState.DEGRADED
                    if self._observer.degraded_reason
                    else LiveSessionState.WATCHING
                )
                self._transition_state_locked(next_state, reason="snapshot_published")
                self._set_freshness_locked(
                    FreshnessLevel.DEGRADED
                    if next_state == LiveSessionState.DEGRADED
                    else FreshnessLevel.VERIFIED_CURRENT,
                    reason="snapshot_published",
                )

            self._persist_state()
            self._initial_ready_event.set()

        except (ScanCancelledError, InterruptedError):
            with self._lock:
                self._analysis_in_progress = False
                self._last_analysis_phase = "cancelled"
                self._total_analyses_superseded += 1
            self._event_bus.publish(
                LiveEventType.ANALYSIS_SUPERSEDED,
                {"reason": "cancelled", "start_generation": start_gen},
                snapshot_identity=prev_snap_id,
            )
            self._persist_state()
            self._initial_ready_event.set()
        except (ScanTimeoutError, SecurityValidationError, Exception) as exc:
            logger.warning("Live analysis failed for session %s: %s", self.session_id, exc)
            with self._lock:
                self._analysis_in_progress = False
                self._last_analysis_phase = "failed"
                self._total_analyses_failed += 1
                self._last_error = str(exc)
                if not self._stop_event.is_set() and self._state == LiveSessionState.ANALYZING:
                    self._transition_state_locked(LiveSessionState.DEGRADED, reason=str(exc))
                    self._set_freshness_locked(FreshnessLevel.STALE, reason="analysis_failed")
            self._event_bus.publish(
                LiveEventType.ANALYSIS_FAILED,
                {"error_code": type(exc).__name__, "message": str(exc)},
                snapshot_identity=prev_snap_id,
            )
            self._persist_state()
            self._initial_ready_event.set()

    def _clear_recovery_alerts_locked(self, snap_id: str | None) -> list[LiveAlert]:
        cleared: list[LiveAlert] = []
        for subj in ("queue_overflow", "observer_error", "workspace_inaccessible"):
            res = self._alerts.clear_operational_alert(
                category=AlertCategory.WATCHER_DEGRADED,
                subject_key=subj,
                snapshot_identity=snap_id,
            )
            if res is not None:
                cleared.append(res)
        return cleared

    def _is_live_cancelled(self) -> bool:
        return self._stop_event.is_set() or self._analysis_cancel_event.is_set()

    def _persist_state(self) -> None:
        if self._persistence is None:
            return
        try:
            with self._lock:
                ver = self._state_version
                info = self.get_info()
                alerts = self._alerts.list_alerts()
            self._persistence.upsert_session_state(info, alerts)
            with self._lock:
                self._persisted_state_version = max(self._persisted_state_version, ver)
        except Exception:
            pass

    def get_latest_snapshot(self) -> tuple[AnalysisResult | None, FreshnessLevel, str | None]:
        with self._lock:
            return (
                self._last_verified_result,
                self._freshness,
                self._last_verified_snapshot_identity,
            )

    def get_latest_quality_report(self, *, refresh: bool = True) -> tuple[object | None, FreshnessLevel]:
        """
        Return the latest QualityReport for this live session along with its independent
        `quality_freshness` (strictly separated from core architecture `freshness`).
        Never publishes a stale quality result as VERIFIED_CURRENT if the core snapshot
        advanced while quality analysis was running.
        """
        from repodna.quality.engine import QualityIntelligenceEngine
        from repodna.quality.models import FindingStatus, QualityReport

        with self._lock:
            snap_res = self._last_verified_result
            snap_id = self._last_verified_snapshot_identity
            cached_rep = self._last_quality_report
            cached_snap = self._quality_snapshot_identity
            cur_q_fresh = self._quality_freshness

        if snap_res is None:
            return None, FreshnessLevel.UNKNOWN
        if not refresh or (cached_rep is not None and cached_snap == snap_id and cur_q_fresh == FreshnessLevel.VERIFIED_CURRENT):
            return cached_rep, cur_q_fresh

        with self._lock:
            self._quality_freshness = FreshnessLevel.ANALYZING

        report = QualityIntelligenceEngine.analyze(
            root_path=self.root_resolved,
            analysis=snap_res,
            use_cache=self.use_cache,
            cache=self._cache,
        )

        with self._lock:
            # Guard against stale quality publication if core snapshot changed mid-analysis
            if self._last_verified_snapshot_identity != snap_id or self._stop_event.is_set():
                self._quality_freshness = FreshnessLevel.STALE
                return report, FreshnessLevel.STALE
            prev_active = (
                {
                    f.finding_id
                    for f in cached_rep.findings
                    if f.status == FindingStatus.ACTIVE
                }
                if isinstance(cached_rep, QualityReport)
                else set()
            )
            curr_active = {
                f.finding_id for f in report.findings if f.status == FindingStatus.ACTIVE
            }
            self._last_quality_report = report
            self._quality_snapshot_identity = snap_id
            self._quality_ruleset_fingerprint = report.ruleset_fingerprint
            self._quality_findings_count = len(curr_active)
            self._quality_freshness = FreshnessLevel.VERIFIED_CURRENT
            self._state_version += 1

        self._event_bus.publish(
            LiveEventType.QUALITY_UPDATED,
            {
                "analysis_id": report.analysis_id,
                "ruleset_fingerprint": report.ruleset_fingerprint,
                "active_findings_count": len(curr_active),
                "new_findings_count": len(curr_active - prev_active),
                "resolved_findings_count": len(prev_active - curr_active),
                "clone_groups_count": report.duplicates.total_clone_groups,
                "unused_candidates_count": len(report.unused_candidates),
                "quality_freshness": FreshnessLevel.VERIFIED_CURRENT.value,
            },
            snapshot_identity=snap_id,
        )
        self._persist_state()
        return report, FreshnessLevel.VERIFIED_CURRENT

    def get_history(self, limit: int = 50) -> list[LiveHistoryEntry]:
        with self._lock:
            avail = set(self._known_snapshot_ids)
        return self._history.list_entries(limit=limit, available_snapshot_ids=avail)

    def clear_history(self) -> int:
        return self._history.clear()

    def get_alerts(self) -> list[LiveAlert]:
        return self._alerts.list_alerts()

    def acknowledge_alert(self, alert_id: str) -> LiveAlert | None:
        updated = self._alerts.acknowledge(alert_id)
        if updated is not None:
            self._persist_state()
        return updated

    def get_info(self) -> LiveSessionInfo:
        pending_cnt, preview, hwm, overflow_cnt, total_raw, total_batches = (
            self._coordinator.pending_summary()
        )
        hist_cnt, hist_bytes = self._history.stats()
        with self._lock:
            health = (
                "stopped"
                if self._state in (LiveSessionState.STOPPING, LiveSessionState.STOPPED)
                else "failed"
                if self._state == LiveSessionState.FAILED
                else "degraded"
                if self._state == LiveSessionState.DEGRADED or self._observer.degraded_reason
                else "healthy"
            )
            diagnostics = LiveHealthDiagnostics(
                watcher_backend=self._observer.backend,
                watcher_alive=self._observer.is_alive(),
                watcher_restarts=self._observer.restart_count,
                last_error=self._last_error,
                degraded_reason=self._degraded_reason or self._observer.degraded_reason,
                pending_events_count=pending_cnt,
                queue_high_water_mark=hwm,
                overflow_count=overflow_cnt,
                total_raw_events=total_raw,
                total_batches_flushed=total_batches,
                total_analyses_completed=self._total_analyses_completed,
                total_analyses_superseded=self._total_analyses_superseded,
                total_analyses_failed=self._total_analyses_failed,
                total_reconciliations=self._total_reconciliations,
                active_subscribers=self._event_bus.active_subscriber_count,
                slow_subscriber_resets=self._event_bus.slow_subscriber_resets,
                last_analysis_duration_ms=self._last_analysis_duration_ms,
                last_reused_files=self._last_reused_files,
                last_reparsed_files=self._last_reparsed_files,
                last_reconciliation_at=self._last_reconcile_at,
                last_analysis_phase=self._last_analysis_phase,
                current_analysis_progress_pct=self._current_analysis_progress_pct,
                history_entries_count=hist_cnt,
                history_estimated_bytes=hist_bytes,
            )
            return LiveSessionInfo(
                session_id=self.session_id,
                workspace_identity=self.workspace_identity,
                repo_name=self.repo_name,
                canonical_root=str(self.root_resolved),
                session_generation=self.session_generation,
                state=self._state,
                freshness=self._freshness,
                last_verified_snapshot_identity=self._last_verified_snapshot_identity,
                last_analysis_id=(
                    self._last_verified_result.analysis_id if self._last_verified_result else None
                ),
                quality_freshness=self._quality_freshness,
                quality_findings_count=self._quality_findings_count,
                quality_snapshot_identity=self._quality_snapshot_identity,
                quality_ruleset_fingerprint=self._quality_ruleset_fingerprint,
                latest_observed_change_generation=self._observed_change_generation,
                published_change_generation=self._published_change_generation,
                pending_changes_count=pending_cnt,
                pending_paths_preview=preview,
                analysis_in_progress=self._analysis_in_progress,
                watcher_backend=self._observer.backend,
                health_status=health,
                active_alerts_count=self._alerts.active_count(),
                limits=self.live_limits.model_copy(),
                diagnostics=diagnostics,
                created_at=self._created_at,
                last_active_at=self._last_active_at,
                last_verified_at=self._last_verified_at,
                owner_pid=self._owner_pid,
            )


class LiveSessionManager:
    """
    Bounded multi-workspace registry of independent Live Architecture sessions.

    Guarantees:
    - Enforces `max_concurrent_sessions` (default 4).
    - Strict workspace isolation: each repository has its own observer, queue, alerts,
      history, and event bus.
    - Prevents concurrent duplicate session creation for the same canonical workspace root.
    - Clean shutdown of all sessions on FastAPI lifespan exit.
    """

    def __init__(
        self,
        *,
        max_concurrent_sessions: int = DEFAULT_MAX_CONCURRENT_SESSIONS,
        persistence: LiveStatePersistence | None = None,
        on_snapshot_published: SnapshotPublishedHook | None = None,
    ) -> None:
        self.max_concurrent_sessions = max(1, int(max_concurrent_sessions))
        self._persistence = persistence if persistence is not None else LiveStatePersistence()
        self._on_snapshot_published = on_snapshot_published
        self._lock = threading.RLock()
        self._sessions: dict[str, LiveSession] = {}
        self._workspace_generations: dict[str, int] = {}

    def set_snapshot_published_hook(self, hook: SnapshotPublishedHook | None) -> None:
        with self._lock:
            self._on_snapshot_published = hook

    def create_session(
        self,
        request: LiveSessionCreateRequest,
        *,
        wait_initial_seconds: float = 0.0,
        cache: PersistentPerformanceCache | None = None,
    ) -> LiveSession:
        """Validate workspace, enforce session cap, prevent duplicates, and start a new LiveSession."""
        # Reject remote URLs explicitly (live monitoring is strictly local opt-in)
        cleaned = request.target.strip()
        if cleaned.startswith(("http://", "https://", "git://", "ssh://", "file://")):
            raise SecurityValidationError(
                "REMOTE_WATCH_UNSUPPORTED",
                "Live monitoring is supported for local directories only; remote URL polling is disabled.",
            )
        resolved = validate_live_workspace_root(cleaned)
        ws_id = compute_repo_identity(resolved, SourceType.LOCAL.value, str(resolved))

        with self._lock:
            self._reap_abandoned_locked()

            # Reuse active session for identical canonical workspace root (prevents duplicate watcher race)
            for existing in self._sessions.values():
                info = existing.get_info()
                if info.workspace_identity == ws_id and info.state not in (
                    LiveSessionState.STOPPED,
                    LiveSessionState.FAILED,
                ):
                    return existing

            active_sessions = [
                s
                for s in self._sessions.values()
                if s.get_info().state not in (LiveSessionState.STOPPED, LiveSessionState.FAILED)
            ]
            if len(active_sessions) >= self.max_concurrent_sessions:
                raise SecurityValidationError(
                    "MAX_LIVE_SESSIONS_REACHED",
                    f"Maximum concurrent live sessions ({self.max_concurrent_sessions}) reached. "
                    "Stop an existing live session before starting another.",
                )

            next_gen = self._workspace_generations.get(ws_id, 0) + 1
            self._workspace_generations[ws_id] = next_gen

            session = LiveSession(
                root_path=resolved,
                scan_limits=request.limits,
                live_limits=request.live_limits,
                force_polling=request.force_polling,
                use_cache=request.use_cache,
                persist_history=request.persist_history,
                session_generation=next_gen,
                cache=cache,
                persistence=self._persistence if request.persist_history else None,
                on_snapshot_published=self._on_snapshot_published,
            )
            self._sessions[session.session_id] = session

        session.start(wait_initial_seconds=wait_initial_seconds)
        return session

    def get_session(self, session_id: str) -> LiveSession | None:
        with self._lock:
            return self._sessions.get(session_id)

    def find_active_session_for_workspace(self, workspace_identity: str) -> LiveSession | None:
        with self._lock:
            for s in self._sessions.values():
                info = s.get_info()
                if info.workspace_identity == workspace_identity and info.state not in (
                    LiveSessionState.STOPPED,
                    LiveSessionState.FAILED,
                ):
                    return s
        return None

    def list_sessions(self) -> list[LiveSessionInfo]:
        with self._lock:
            self._reap_abandoned_locked()
            return [s.get_info() for s in self._sessions.values()]

    def stop_session(self, session_id: str, timeout: float = 5.0) -> LiveSessionInfo | None:
        with self._lock:
            sess = self._sessions.get(session_id)
        if sess is None:
            return None
        info = sess.stop(timeout=timeout)
        with self._lock:
            # Keep bounded stopped session history in memory (max 16 stopped entries)
            stopped_ids = [
                sid
                for sid, s in self._sessions.items()
                if s.get_info().state in (LiveSessionState.STOPPED, LiveSessionState.FAILED)
            ]
            while len(stopped_ids) > 16:
                self._sessions.pop(stopped_ids.pop(0), None)
        return info

    def _reap_abandoned_locked(self) -> None:
        now = datetime.now(UTC)
        to_stop: list[LiveSession] = []
        for sess in list(self._sessions.values()):
            info = sess.get_info()
            if info.state in (LiveSessionState.STOPPED, LiveSessionState.FAILED):
                continue
            idle_s = (now - info.last_active_at).total_seconds()
            if (
                info.diagnostics.active_subscribers == 0
                and idle_s > info.limits.idle_timeout_seconds
            ):
                to_stop.append(sess)
        for sess in to_stop:
            logger.info("Stopping abandoned idle live session %s", sess.session_id)
            try:
                sess.stop(timeout=2.0)
            except Exception:
                pass

    def shutdown_all(self, timeout_per_session: float = 3.0) -> None:
        """Stop all active live sessions cleanly (called from FastAPI lifespan shutdown)."""
        with self._lock:
            sessions = list(self._sessions.values())
        for sess in sessions:
            try:
                sess.stop(timeout=timeout_per_session)
            except Exception:
                logger.debug("Error stopping live session %s", sess.session_id, exc_info=True)
        with self._lock:
            self._sessions.clear()


_GLOBAL_LIVE_MANAGER: LiveSessionManager | None = None
_GLOBAL_LIVE_LOCK = threading.Lock()


def get_live_session_manager() -> LiveSessionManager:
    global _GLOBAL_LIVE_MANAGER
    with _GLOBAL_LIVE_LOCK:
        if _GLOBAL_LIVE_MANAGER is None:
            _GLOBAL_LIVE_MANAGER = LiveSessionManager()
        return _GLOBAL_LIVE_MANAGER
