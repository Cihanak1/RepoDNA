"""Typed Live Event Bus with generation-scoped sequences, bounded replay buffer, and slow-client protection."""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from repodna.live.models import (
    LIVE_EVENT_SCHEMA_VERSION,
    LiveEventEnvelope,
    LiveEventType,
)

# Keys that must NEVER be emitted in SSE / JSONL event streams (raw source code / secrets)
_FORBIDDEN_PAYLOAD_KEYS = frozenset(
    {
        "raw_source",
        "source_code",
        "file_content",
        "content",
        "secret",
        "token",
        "password",
        "api_key",
        "private_key",
        "authorization",
    }
)


def parse_last_event_id(last_event_id: str | None) -> tuple[int | None, int | None]:
    """
    Parse SSE `Last-Event-ID` formatted as `<session_generation>:<sequence>` or `<sequence>`.
    Returns `(generation_or_none, sequence_or_none)`.
    """
    if not last_event_id:
        return None, None
    cleaned = last_event_id.strip()
    if not cleaned:
        return None, None
    if ":" in cleaned:
        parts = cleaned.split(":", 1)
        try:
            return int(parts[0]), int(parts[1])
        except ValueError:
            return None, None
    try:
        return None, int(cleaned)
    except ValueError:
        return None, None


def sanitize_and_bound_payload(
    payload: dict[str, Any],
    *,
    max_bytes: int = 64 * 1024,
) -> dict[str, Any]:
    """
    Strip forbidden raw-source/secret keys and enforce an upper serialized byte bound
    on event payloads without crashing or corrupting JSON structure.
    """
    cleaned = _strip_forbidden(payload)
    encoded = json.dumps(cleaned, default=str).encode("utf-8")
    if len(encoded) <= max_bytes:
        return cleaned

    # Progressively truncate large lists/strings inside top-level payload
    bounded: dict[str, Any] = {}
    for k, v in cleaned.items():
        if isinstance(v, list) and len(v) > 25:
            bounded[k] = v[:25]
            bounded[f"{k}_truncated"] = True
            bounded[f"{k}_total_count"] = len(v)
        elif isinstance(v, str) and len(v) > 2048:
            bounded[k] = v[:2048] + "...[truncated]"
            bounded["payload_truncated"] = True
        else:
            bounded[k] = v

    encoded2 = json.dumps(bounded, default=str).encode("utf-8")
    if len(encoded2) <= max_bytes:
        bounded["payload_truncated"] = True
        return bounded

    # Last-resort minimal safe summary preserving core scalar fields
    minimal: dict[str, Any] = {"payload_truncated": True}
    for k, v in bounded.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            if isinstance(v, str) and len(v) > 512:
                minimal[k] = v[:512]
            else:
                minimal[k] = v
    return minimal


def _strip_forbidden(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            str(k): _strip_forbidden(v)
            for k, v in obj.items()
            if str(k).lower() not in _FORBIDDEN_PAYLOAD_KEYS
        }
    if isinstance(obj, list):
        return [_strip_forbidden(item) for item in obj]
    return obj


def format_sse_event(envelope: LiveEventEnvelope) -> str:
    """Format a `LiveEventEnvelope` as a standards-compliant SSE frame."""
    data_json = envelope.model_dump_json()
    return f"id: {envelope.event_id}\nevent: {envelope.event_type.value}\ndata: {data_json}\n\n"


def format_sse_heartbeat() -> str:
    """Comment heartbeat frame per WHATWG SSE spec (does not advance Last-Event-ID)."""
    return f": heartbeat {datetime.now(UTC).isoformat()}\n\n"


@dataclass
class _AsyncSubscriber:
    subscriber_id: str
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[LiveEventEnvelope | None]
    overflowed: bool = False
    closed: bool = False
    created_at: float = field(default_factory=lambda: datetime.now(UTC).timestamp())


@dataclass
class _SyncSubscriber:
    subscriber_id: str
    queue: queue.Queue[LiveEventEnvelope | None]
    overflowed: bool = False
    closed: bool = False


class LiveEventBus:
    """
    Thread-safe live event broker supporting both AsyncIO (FastAPI SSE) and synchronous (CLI)
    subscribers with:
    - Generation-scoped monotonic sequence numbers (`<generation>:<sequence>`)
    - Bounded replay ring buffer (`max_replay_events`)
    - `Last-Event-ID` replay and explicit `stream_reset` signaling on replay gap
    - Bounded per-subscriber queues with non-blocking slow-client protection
    """

    def __init__(
        self,
        *,
        session_id: str,
        session_generation: int = 1,
        max_replay_events: int = 500,
        max_subscriber_queue: int = 256,
        max_payload_bytes: int = 64 * 1024,
    ) -> None:
        self.session_id = session_id
        self.session_generation = session_generation
        self.max_replay_events = max(16, int(max_replay_events))
        self.max_subscriber_queue = max(4, int(max_subscriber_queue))
        self.max_payload_bytes = max(4096, int(max_payload_bytes))

        self._lock = threading.Lock()
        self._sequence = 0
        self._replay: deque[LiveEventEnvelope] = deque(maxlen=self.max_replay_events)
        self._async_subs: dict[str, _AsyncSubscriber] = {}
        self._sync_subs: dict[str, _SyncSubscriber] = {}
        self._slow_resets = 0
        self._closed = False

    @property
    def current_sequence(self) -> int:
        with self._lock:
            return self._sequence

    @property
    def active_subscriber_count(self) -> int:
        with self._lock:
            return len(self._async_subs) + len(self._sync_subs)

    @property
    def slow_subscriber_resets(self) -> int:
        with self._lock:
            return self._slow_resets

    def publish(
        self,
        event_type: LiveEventType,
        payload: dict[str, Any] | None = None,
        *,
        snapshot_identity: str | None = None,
    ) -> LiveEventEnvelope:
        """
        Publish a typed event to the replay ring and all active subscribers without blocking.
        Slow subscribers whose bounded queue is full are signaled with `stream_reset` rather
        than blocking the publisher or dropping events silently.
        """
        safe_payload = sanitize_and_bound_payload(
            payload or {}, max_bytes=self.max_payload_bytes
        )
        with self._lock:
            self._sequence += 1
            seq = self._sequence
            envelope = LiveEventEnvelope(
                schema_version=LIVE_EVENT_SCHEMA_VERSION,
                session_id=self.session_id,
                session_generation=self.session_generation,
                event_id=f"{self.session_generation}:{seq}",
                sequence=seq,
                event_type=event_type,
                timestamp=datetime.now(UTC),
                snapshot_identity=snapshot_identity,
                payload=safe_payload,
            )
            self._replay.append(envelope)
            async_subs = list(self._async_subs.values())
            sync_subs = list(self._sync_subs.values())

        for sub in async_subs:
            self._deliver_async(sub, envelope)
        for ssub in sync_subs:
            self._deliver_sync(ssub, envelope)

        return envelope

    def build_stream_reset_envelope(
        self,
        *,
        reason: str,
        authoritative_state: dict[str, Any],
        snapshot_identity: str | None = None,
    ) -> LiveEventEnvelope:
        """Construct a non-buffered `stream_reset` envelope carrying authoritative resync state."""
        with self._lock:
            seq = self._sequence
        safe_payload = sanitize_and_bound_payload(
            {
                "reason": reason,
                "latest_sequence": seq,
                "session": authoritative_state,
            },
            max_bytes=self.max_payload_bytes,
        )
        return LiveEventEnvelope(
            schema_version=LIVE_EVENT_SCHEMA_VERSION,
            session_id=self.session_id,
            session_generation=self.session_generation,
            event_id=f"{self.session_generation}:{seq}",
            sequence=seq,
            event_type=LiveEventType.STREAM_RESET,
            timestamp=datetime.now(UTC),
            snapshot_identity=snapshot_identity,
            payload=safe_payload,
        )

    def _deliver_async(self, sub: _AsyncSubscriber, envelope: LiveEventEnvelope) -> None:
        if sub.closed or sub.loop.is_closed():
            return

        def _enqueue() -> None:
            if sub.closed:
                return
            try:
                sub.queue.put_nowait(envelope)
            except asyncio.QueueFull:
                # Slow subscriber protection: drain backlog and emit stream_reset marker
                sub.overflowed = True
                with self._lock:
                    self._slow_resets += 1
                while not sub.queue.empty():
                    try:
                        sub.queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                reset_ev = LiveEventEnvelope(
                    schema_version=LIVE_EVENT_SCHEMA_VERSION,
                    session_id=self.session_id,
                    session_generation=self.session_generation,
                    event_id=envelope.event_id,
                    sequence=envelope.sequence,
                    event_type=LiveEventType.STREAM_RESET,
                    timestamp=datetime.now(UTC),
                    snapshot_identity=envelope.snapshot_identity,
                    payload={
                        "reason": "slow_subscriber_queue_overflow",
                        "latest_sequence": envelope.sequence,
                        "resync_required": True,
                    },
                )
                try:
                    sub.queue.put_nowait(reset_ev)
                except asyncio.QueueFull:
                    pass

        try:
            sub.loop.call_soon_threadsafe(_enqueue)
        except RuntimeError:
            pass

    def _deliver_sync(self, sub: _SyncSubscriber, envelope: LiveEventEnvelope) -> None:
        if sub.closed:
            return
        try:
            sub.queue.put_nowait(envelope)
        except queue.Full:
            sub.overflowed = True
            with self._lock:
                self._slow_resets += 1
            while True:
                try:
                    sub.queue.get_nowait()
                except queue.Empty:
                    break
            reset_ev = LiveEventEnvelope(
                schema_version=LIVE_EVENT_SCHEMA_VERSION,
                session_id=self.session_id,
                session_generation=self.session_generation,
                event_id=envelope.event_id,
                sequence=envelope.sequence,
                event_type=LiveEventType.STREAM_RESET,
                timestamp=datetime.now(UTC),
                snapshot_identity=envelope.snapshot_identity,
                payload={
                    "reason": "slow_subscriber_queue_overflow",
                    "latest_sequence": envelope.sequence,
                    "resync_required": True,
                },
            )
            try:
                sub.queue.put_nowait(reset_ev)
            except queue.Full:
                pass

    def get_replay_since(
        self, last_event_id: str | None
    ) -> tuple[list[LiveEventEnvelope], bool, str | None]:
        """
        Compute events to replay for a reconnecting subscriber given `Last-Event-ID`.

        Returns `(events_to_replay, needs_stream_reset, reset_reason)`.
        """
        if not last_event_id:
            return [], False, None

        req_gen, req_seq = parse_last_event_id(last_event_id)
        if req_seq is None:
            return [], True, "invalid_last_event_id"

        with self._lock:
            if req_gen is not None and req_gen != self.session_generation:
                return [], True, "session_generation_mismatch"

            if req_seq >= self._sequence:
                return [], False, None

            if not self._replay:
                return [], True, "replay_buffer_empty"

            oldest_seq = self._replay[0].sequence
            if req_seq < oldest_seq - 1:
                return [], True, f"replay_buffer_gap (requested={req_seq}, oldest={oldest_seq})"

            missed = [ev for ev in self._replay if ev.sequence > req_seq]
            return missed, False, None

    def subscribe_async(
        self,
        loop: asyncio.AbstractEventLoop,
        *,
        last_event_id: str | None = None,
    ) -> tuple[str, asyncio.Queue[LiveEventEnvelope | None], list[LiveEventEnvelope], bool, str | None]:
        """Register an AsyncIO subscriber (FastAPI SSE) and atomically fetch replay state."""
        sub_id = f"sub_{uuid.uuid4().hex[:10]}"
        q: asyncio.Queue[LiveEventEnvelope | None] = asyncio.Queue(maxsize=self.max_subscriber_queue)
        sub = _AsyncSubscriber(subscriber_id=sub_id, loop=loop, queue=q)

        with self._lock:
            missed, needs_reset, reset_reason = self._compute_replay_locked(last_event_id)
            if not self._closed:
                self._async_subs[sub_id] = sub
            else:
                q.put_nowait(None)

        return sub_id, q, missed, needs_reset, reset_reason

    def _compute_replay_locked(
        self, last_event_id: str | None
    ) -> tuple[list[LiveEventEnvelope], bool, str | None]:
        if not last_event_id:
            return [], False, None
        req_gen, req_seq = parse_last_event_id(last_event_id)
        if req_seq is None:
            return [], True, "invalid_last_event_id"
        if req_gen is not None and req_gen != self.session_generation:
            return [], True, "session_generation_mismatch"
        if req_seq >= self._sequence:
            return [], False, None
        if not self._replay:
            return [], True, "replay_buffer_empty"
        oldest_seq = self._replay[0].sequence
        if req_seq < oldest_seq - 1:
            return [], True, f"replay_buffer_gap (requested={req_seq}, oldest={oldest_seq})"
        return [ev for ev in self._replay if ev.sequence > req_seq], False, None

    def unsubscribe_async(self, subscriber_id: str) -> None:
        with self._lock:
            sub = self._async_subs.pop(subscriber_id, None)
            if sub is not None:
                sub.closed = True

    def subscribe_sync(self) -> tuple[str, queue.Queue[LiveEventEnvelope | None]]:
        """Register a thread-safe synchronous subscriber (CLI watch mode)."""
        sub_id = f"sync_{uuid.uuid4().hex[:10]}"
        q: queue.Queue[LiveEventEnvelope | None] = queue.Queue(maxsize=self.max_subscriber_queue)
        sub = _SyncSubscriber(subscriber_id=sub_id, queue=q)
        with self._lock:
            if not self._closed:
                self._sync_subs[sub_id] = sub
            else:
                q.put_nowait(None)
        return sub_id, q

    def unsubscribe_sync(self, subscriber_id: str) -> None:
        with self._lock:
            sub = self._sync_subs.pop(subscriber_id, None)
            if sub is not None:
                sub.closed = True

    def close_all(self) -> None:
        """Close all subscriber streams cleanly on session stop or server shutdown."""
        with self._lock:
            self._closed = True
            async_subs = list(self._async_subs.values())
            sync_subs = list(self._sync_subs.values())
            self._async_subs.clear()
            self._sync_subs.clear()

        for sub in async_subs:
            sub.closed = True
            if not sub.loop.is_closed():
                def _signal_close(target_q: asyncio.Queue[LiveEventEnvelope | None] = sub.queue) -> None:
                    try:
                        target_q.put_nowait(None)
                    except asyncio.QueueFull:
                        try:
                            target_q.get_nowait()
                            target_q.put_nowait(None)
                        except Exception:
                            pass

                try:
                    sub.loop.call_soon_threadsafe(_signal_close)
                except RuntimeError:
                    pass

        for ssub in sync_subs:
            ssub.closed = True
            try:
                ssub.queue.put_nowait(None)
            except queue.Full:
                try:
                    ssub.queue.get_nowait()
                    ssub.queue.put_nowait(None)
                except Exception:
                    pass
