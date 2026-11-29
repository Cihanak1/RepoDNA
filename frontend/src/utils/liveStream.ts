import type { LiveAlert, LiveEventEnvelope, LiveEventType } from '../types/live';

export interface StreamSequenceGuardState {
  sessionId: string;
  sessionGeneration: number;
  lastSequence: number;
  seenEventIds: string[];
}

const MAX_SEEN_IDS = 600;

export function createStreamSequenceGuard(
  sessionId: string,
  sessionGeneration: number
): StreamSequenceGuardState {
  return {
    sessionId,
    sessionGeneration,
    lastSequence: 0,
    seenEventIds: [],
  };
}

/**
 * Pure generation & sequence validator for incoming SSE events.
 *
 * Guarantees:
 * - Rejects events belonging to a different session or an older session generation.
 * - Rejects duplicate `event_id` deliveries idempotently.
 * - Rejects out-of-order stale events whose sequence <= lastSequence (except `stream_reset`).
 * - Advances generation cleanly if a higher session_generation arrives via `stream_reset`.
 */
export function evaluateIncomingLiveEvent(
  guard: StreamSequenceGuardState,
  event: LiveEventEnvelope
): { accepted: boolean; reason: string; nextGuard: StreamSequenceGuardState } {
  if (event.session_id !== guard.sessionId) {
    return { accepted: false, reason: 'session_mismatch', nextGuard: guard };
  }
  if (event.session_generation < guard.sessionGeneration) {
    return { accepted: false, reason: 'stale_generation', nextGuard: guard };
  }

  if (event.event_type === 'stream_reset') {
    const nextGen = Math.max(guard.sessionGeneration, event.session_generation);
    const nextSeq =
      event.session_generation > guard.sessionGeneration
        ? event.sequence
        : Math.max(guard.lastSequence, event.sequence);
    return {
      accepted: true,
      reason: 'stream_reset',
      nextGuard: {
        sessionId: guard.sessionId,
        sessionGeneration: nextGen,
        lastSequence: nextSeq,
        seenEventIds: [event.event_id],
      },
    };
  }

  if (guard.seenEventIds.includes(event.event_id)) {
    return { accepted: false, reason: 'duplicate_event', nextGuard: guard };
  }

  if (
    event.session_generation === guard.sessionGeneration &&
    event.sequence <= guard.lastSequence
  ) {
    return { accepted: false, reason: 'out_of_order_stale', nextGuard: guard };
  }

  const nextSeen = [...guard.seenEventIds, event.event_id];
  if (nextSeen.length > MAX_SEEN_IDS) {
    nextSeen.splice(0, nextSeen.length - MAX_SEEN_IDS);
  }

  return {
    accepted: true,
    reason: 'accepted',
    nextGuard: {
      sessionId: guard.sessionId,
      sessionGeneration: event.session_generation,
      lastSequence: event.sequence,
      seenEventIds: nextSeen,
    },
  };
}

/**
 * Deduplicate and merge an incoming alert update into the alert list by stable `alert_id`.
 */
export function upsertLiveAlert(alerts: LiveAlert[], incoming: LiveAlert): LiveAlert[] {
  const idx = alerts.findIndex((a) => a.alert_id === incoming.alert_id);
  const next =
    idx >= 0
      ? alerts.map((a, i) => (i === idx ? incoming : a))
      : [incoming, ...alerts];

  const rank: Record<string, number> = {
    ACTIVE: 0,
    UNKNOWN: 1,
    ACKNOWLEDGED: 2,
    RESOLVED: 3,
  };
  return [...next].sort((a, b) => {
    const rDiff = (rank[a.status] ?? 9) - (rank[b.status] ?? 9);
    if (rDiff !== 0) return rDiff;
    return b.last_observed_at.localeCompare(a.last_observed_at);
  });
}

export const ALL_LIVE_EVENT_TYPES: LiveEventType[] = [
  'session_started',
  'session_state_changed',
  'filesystem_batch',
  'analysis_started',
  'analysis_progress',
  'analysis_completed',
  'analysis_superseded',
  'analysis_failed',
  'architecture_delta',
  'alert_created',
  'alert_resolved',
  'snapshot_published',
  'freshness_changed',
  'reconciliation_required',
  'stream_reset',
  'session_stopped',
];
