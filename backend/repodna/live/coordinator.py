"""Bounded event coordinator with deterministic debouncing, max-wait ceiling, and change coalescing."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from repodna.live.models import CoalescedChangeBatch, FilesystemEvent, NormalizedEventKind

MonotonicClock = Callable[[], float]


@dataclass
class _PathOpState:
    """Coalesced pending operation state for a single normalized path."""

    kind: NormalizedEventKind
    dest_path: str | None = None
    created_in_batch: bool = False
    modified_after_move: bool = False


class EventCoordinator:
    """
    Thread-safe bounded filesystem event queue, coalescer, and debounce coordinator.

    Guarantees:
    - Bounded pending events (`max_pending_events`): NEVER silently drops events; on overflow,
      marks `overflow_detected=True` and `requires_reconciliation=True` so authoritative
      manifest reconciliation recovers exact state.
    - Debouncing with hard ceiling (`max_batch_wait_ms`): continuous edits cannot postpone
      batch flushing indefinitely.
    - Deterministic coalescing for CREATE/MODIFY/DELETE/MOVE sequences.
    - Injectable `clock` for deterministic unit tests without `time.sleep`.
    """

    def __init__(
        self,
        *,
        debounce_ms: int = 350,
        max_batch_wait_ms: int = 2000,
        max_pending_events: int = 2000,
        clock: MonotonicClock = time.monotonic,
    ) -> None:
        self.debounce_s = max(0.01, float(debounce_ms) / 1000.0)
        self.max_batch_wait_s = max(self.debounce_s, float(max_batch_wait_ms) / 1000.0)
        self.max_pending_events = max(16, int(max_pending_events))
        self._clock = clock

        self._lock = threading.Lock()
        self._raw_pending_count = 0
        self._total_raw_events = 0
        self._total_batches_flushed = 0
        self._queue_high_water_mark = 0
        self._overflow_count = 0
        self._change_generation = 0

        self._path_ops: dict[str, _PathOpState] = {}
        self._move_targets: dict[str, str] = {}  # dest_path -> origin_src_path
        self._config_changed = False
        self._git_metadata_changed = False
        self._requires_reconciliation = False
        self._overflow_detected = False
        self._first_event_at: float | None = None
        self._last_event_at: float | None = None

    def enqueue(self, event: FilesystemEvent) -> tuple[bool, bool]:
        """
        Enqueue and coalesce a normalized filesystem event.

        Returns `(accepted_into_coalescer, overflow_triggered_now)`.
        """
        now = event.observed_at_monotonic if event.observed_at_monotonic > 0.0 else self._clock()
        overflow_triggered = False

        with self._lock:
            self._total_raw_events += 1
            if self._first_event_at is None:
                self._first_event_at = now
            self._last_event_at = now

            if event.kind in (
                NormalizedEventKind.WATCH_OVERFLOW,
                NormalizedEventKind.WATCH_ERROR,
                NormalizedEventKind.RECONCILIATION_REQUIRED,
            ):
                self._requires_reconciliation = True
                if event.kind == NormalizedEventKind.WATCH_OVERFLOW:
                    self._overflow_detected = True
                    self._overflow_count += 1
                    overflow_triggered = True
                self._raw_pending_count += 1
                self._queue_high_water_mark = max(self._queue_high_water_mark, self._raw_pending_count)
                return True, overflow_triggered

            if event.is_config or event.kind == NormalizedEventKind.CONFIG_CHANGED:
                self._config_changed = True
                self._requires_reconciliation = True
            if event.is_git_metadata:
                self._git_metadata_changed = True
                self._requires_reconciliation = True

            # Enforce hard upper bound on pending raw events without silent loss
            if self._raw_pending_count >= self.max_pending_events:
                if not self._overflow_detected:
                    self._overflow_detected = True
                    self._overflow_count += 1
                    overflow_triggered = True
                self._requires_reconciliation = True
                self._queue_high_water_mark = max(self._queue_high_water_mark, self.max_pending_events)
                return False, overflow_triggered

            self._raw_pending_count += 1
            self._queue_high_water_mark = max(self._queue_high_water_mark, self._raw_pending_count)

            if event.rel_path:
                self._coalesce_path_locked(event)

            return True, overflow_triggered

    def _coalesce_path_locked(self, event: FilesystemEvent) -> None:
        path = event.rel_path
        kind = event.kind

        if kind == NormalizedEventKind.DIRECTORY_CHANGED:
            self._requires_reconciliation = True
            self._path_ops.setdefault(path, _PathOpState(kind=NormalizedEventKind.DIRECTORY_CHANGED))
            return

        if kind == NormalizedEventKind.CONFIG_CHANGED:
            self._path_ops[path] = _PathOpState(kind=NormalizedEventKind.CONFIG_CHANGED)
            return

        if kind == NormalizedEventKind.MOVED and event.dest_rel_path:
            dest = event.dest_rel_path
            # MOVE(A->B) -> MOVE(B->C) => MOVE(A->C)
            if path in self._move_targets:
                orig_src = self._move_targets.pop(path)
                prev_state = self._path_ops.get(orig_src)
                if prev_state is not None:
                    prev_state.dest_path = dest
                    self._move_targets[dest] = orig_src
                    return
            # CREATE(A) -> MOVE(A->B) => CREATED(B)
            existing = self._path_ops.get(path)
            if existing is not None and existing.created_in_batch:
                self._path_ops.pop(path, None)
                self._path_ops[dest] = _PathOpState(
                    kind=NormalizedEventKind.CREATED, created_in_batch=True
                )
                return
            self._path_ops[path] = _PathOpState(kind=NormalizedEventKind.MOVED, dest_path=dest)
            self._move_targets[dest] = path
            return

        # MOVE(A->B) -> MODIFY(B) => keep MOVED(A->B) with modified_after_move=True
        if kind == NormalizedEventKind.MODIFIED and path in self._move_targets:
            orig_src = self._move_targets[path]
            if orig_src in self._path_ops:
                self._path_ops[orig_src].modified_after_move = True
                return

        # MOVE(A->B) -> DELETE(B) => DELETED(A)
        if kind == NormalizedEventKind.DELETED and path in self._move_targets:
            orig_src = self._move_targets.pop(path)
            self._path_ops[orig_src] = _PathOpState(kind=NormalizedEventKind.DELETED)
            return

        existing = self._path_ops.get(path)
        if existing is None:
            self._path_ops[path] = _PathOpState(
                kind=kind,
                created_in_batch=(kind == NormalizedEventKind.CREATED),
            )
            return

        # Coalescing transition table for same path:
        if existing.kind == NormalizedEventKind.CREATED:
            if kind == NormalizedEventKind.MODIFIED:
                # CREATE -> MODIFY => CREATED
                return
            if kind == NormalizedEventKind.DELETED:
                # CREATE -> DELETE within same batch cancels net path mutation
                self._path_ops.pop(path, None)
                return
            return

        if existing.kind == NormalizedEventKind.MODIFIED:
            if kind == NormalizedEventKind.DELETED:
                # MODIFY -> DELETE => DELETED
                existing.kind = NormalizedEventKind.DELETED
            # MODIFY -> MODIFY or MODIFY -> CREATED => MODIFIED
            return

        if existing.kind == NormalizedEventKind.DELETED:
            if kind in (NormalizedEventKind.CREATED, NormalizedEventKind.MODIFIED):
                # DELETE -> CREATE (atomic replace / save) => MODIFIED
                existing.kind = NormalizedEventKind.MODIFIED
                existing.created_in_batch = False
            return

        existing.kind = kind

    def has_pending(self) -> bool:
        with self._lock:
            return (
                self._raw_pending_count > 0
                or bool(self._path_ops)
                or self._requires_reconciliation
                or self._overflow_detected
            )

    def pending_summary(self) -> tuple[int, list[str], int, int, int, int]:
        """Return (pending_count, preview_paths, high_water, overflow_count, total_raw, total_batches)."""
        with self._lock:
            preview = sorted(self._path_ops.keys())[:20]
            return (
                self._raw_pending_count,
                preview,
                self._queue_high_water_mark,
                self._overflow_count,
                self._total_raw_events,
                self._total_batches_flushed,
            )

    def next_flush_deadline(self) -> float | None:
        """Compute the monotonic timestamp at which the current batch should flush."""
        with self._lock:
            if self._first_event_at is None or self._last_event_at is None:
                return None
            return min(
                self._last_event_at + self.debounce_s,
                self._first_event_at + self.max_batch_wait_s,
            )

    def is_ready_to_flush(self, now: float | None = None) -> bool:
        deadline = self.next_flush_deadline()
        if deadline is None:
            return False
        t = self._clock() if now is None else now
        return t >= deadline

    def flush(
        self,
        now: float | None = None,
        *,
        force: bool = False,
        reason: str = "debounce",
    ) -> CoalescedChangeBatch | None:
        """
        Atomically flush pending coalesced events into a `CoalescedChangeBatch` if ready
        (or unconditionally when `force=True`).
        """
        t = self._clock() if now is None else now
        with self._lock:
            if (
                self._raw_pending_count == 0
                and not self._path_ops
                and not self._requires_reconciliation
                and not self._overflow_detected
            ):
                return None

            first_at = self._first_event_at if self._first_event_at is not None else t
            last_at = self._last_event_at if self._last_event_at is not None else t
            debounce_due = t >= (last_at + self.debounce_s)
            max_wait_due = t >= (first_at + self.max_batch_wait_s)

            if not force and not debounce_due and not max_wait_due:
                return None

            flush_reason = reason
            if not force and max_wait_due and not debounce_due:
                flush_reason = "max_batch_wait"
            elif self._overflow_detected:
                flush_reason = "queue_overflow"

            created: list[str] = []
            modified: list[str] = []
            deleted: list[str] = []
            moved: dict[str, str] = {}
            all_paths: set[str] = set()

            for path, state in sorted(self._path_ops.items()):
                if state.kind == NormalizedEventKind.CREATED:
                    created.append(path)
                    all_paths.add(path)
                elif state.kind == NormalizedEventKind.DELETED:
                    deleted.append(path)
                    all_paths.add(path)
                elif state.kind == NormalizedEventKind.MOVED and state.dest_path:
                    moved[path] = state.dest_path
                    all_paths.add(path)
                    all_paths.add(state.dest_path)
                    if state.modified_after_move:
                        modified.append(state.dest_path)
                else:
                    modified.append(path)
                    all_paths.add(path)

            self._change_generation += 1
            self._total_batches_flushed += 1

            batch = CoalescedChangeBatch(
                batch_id=f"batch_{uuid.uuid4().hex[:12]}",
                change_generation=self._change_generation,
                raw_event_count=self._raw_pending_count,
                coalesced_paths=sorted(all_paths),
                created_paths=sorted(created),
                modified_paths=sorted(set(modified)),
                deleted_paths=sorted(deleted),
                moved_paths=moved,
                config_changed=self._config_changed,
                git_metadata_changed=self._git_metadata_changed,
                requires_reconciliation=self._requires_reconciliation,
                overflow_detected=self._overflow_detected,
                first_event_monotonic=first_at,
                flushed_at_monotonic=t,
                reason=flush_reason,
            )

            # Reset pending buffers
            self._raw_pending_count = 0
            self._path_ops.clear()
            self._move_targets.clear()
            self._config_changed = False
            self._git_metadata_changed = False
            self._requires_reconciliation = False
            self._overflow_detected = False
            self._first_event_at = None
            self._last_event_at = None

            return batch

    def clear_pending(self) -> int:
        """Discard pending buffer (used only on session stop)."""
        with self._lock:
            dropped = self._raw_pending_count
            self._raw_pending_count = 0
            self._path_ops.clear()
            self._move_targets.clear()
            self._config_changed = False
            self._git_metadata_changed = False
            self._requires_reconciliation = False
            self._overflow_detected = False
            self._first_event_at = None
            self._last_event_at = None
            return dropped
