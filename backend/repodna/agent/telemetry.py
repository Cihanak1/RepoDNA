"""Local-First, Privacy-Preserving Agent Telemetry Collector for RepoDNA v0.11.0.

Guarantees:
- Strictly local-first (zero external analytics endpoints).
- Can be disabled via `REPODNA_AGENT_TELEMETRY=0` or `enabled=False`.
- Never stores user prompts, source code, file contents, or secrets.
- Bounded in-memory ring buffer with explicit clear.
- Clearly separates local payload token counts from LLM provider billing token usage.
"""

from __future__ import annotations

import math
import os
import threading
from collections import Counter, deque

from repodna.agent.models import (
    AgentTelemetryEvent,
    AgentTelemetrySummary,
)

MAX_TELEMETRY_EVENTS = 500


class AgentTelemetryCollector:
    """Thread-safe bounded local-first telemetry collector."""

    def __init__(self, enabled: bool | None = None, max_events: int = MAX_TELEMETRY_EVENTS) -> None:
        if enabled is None:
            env_val = os.environ.get("REPODNA_AGENT_TELEMETRY", "1").strip().lower()
            enabled = env_val not in ("0", "false", "no", "off")
        self._enabled = enabled
        self._max_events = max(10, min(max_events, 2000))
        self._events: deque[AgentTelemetryEvent] = deque(maxlen=self._max_events)
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = enabled

    def record(self, event: AgentTelemetryEvent) -> None:
        """Records a numeric diagnostic event when telemetry is enabled."""
        if not self._enabled:
            return
        with self._lock:
            self._events.append(event)

    def clear(self) -> int:
        """Clears all recorded local telemetry events."""
        with self._lock:
            n = len(self._events)
            self._events.clear()
            return n

    def summary(self, limit_recent: int = 20) -> AgentTelemetrySummary:
        """Returns aggregated local diagnostics without leaking prompts or source code."""
        with self._lock:
            events = list(self._events)
            is_enabled = self._enabled

        if not events:
            return AgentTelemetrySummary(
                telemetry_enabled=is_enabled,
                external_analytics_enabled=False,
                total_invocations=0,
            )

        latencies = sorted(e.latency_ms for e in events)
        avg_lat = round(sum(latencies) / len(latencies), 2)
        p95_idx = min(len(latencies) - 1, max(0, math.ceil(0.95 * len(latencies)) - 1))
        p95_lat = round(latencies[p95_idx], 2)

        ops = Counter(e.operation for e in events)
        return AgentTelemetrySummary(
            telemetry_enabled=is_enabled,
            external_analytics_enabled=False,
            total_invocations=len(events),
            avg_latency_ms=avg_lat,
            p95_latency_ms=p95_lat,
            total_response_bytes=sum(e.response_bytes for e in events),
            total_counted_payload_tokens=sum(e.counted_tokens for e in events),
            cache_hits=sum(1 for e in events if e.cache_hit),
            cache_misses=sum(1 for e in events if not e.cache_hit),
            evidence_validated_total=sum(e.evidence_validated for e in events),
            stale_evidence_rejected_total=sum(e.stale_evidence_rejected for e in events),
            operations_breakdown=dict(ops),
            recent_events=events[-max(1, min(limit_recent, 100)) :],
        )


_GLOBAL_TELEMETRY = AgentTelemetryCollector()


def get_agent_telemetry() -> AgentTelemetryCollector:
    """Returns the process-local bounded telemetry collector."""
    return _GLOBAL_TELEMETRY
