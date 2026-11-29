import '../i18n';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { LiveWorkstationView } from '../components/LiveWorkstationView';
import type { LiveAlert, LiveEventEnvelope, LiveHistoryEntry, LiveSessionInfo } from '../types/live';
import type { DependencyEdge, FileNode } from '../types/repodna';
import { computeBaseGraphLayout, mergeIncrementalBaseLayout } from '../utils/graphLayout';
import {
  createStreamSequenceGuard,
  evaluateIncomingLiveEvent,
  upsertLiveAlert,
} from '../utils/liveStream';

function makeFile(id: string): FileNode {
  return {
    id,
    name: id.split('/').pop() ?? id,
    directory: id.includes('/') ? id.split('/').slice(0, -1).join('/') : '',
    extension: '.py',
    language: 'Python',
    support_level: 'full_ast',
    size_bytes: 200,
    lines_total: 20,
    lines_code: 15,
    lines_comment: 2,
    lines_blank: 3,
    imports_internal: [],
    imported_by: [],
    imports_external: [],
    unresolved_imports: [],
    symbols: [],
    fan_in: 0,
    fan_out: 0,
    instability: 0,
    in_cycle: false,
    cycle_ids: [],
    is_orphan: false,
    is_hub: false,
    git_commits: 0,
    secret_warnings: [],
  };
}

function makeSession(overrides: Partial<LiveSessionInfo> = {}): LiveSessionInfo {
  return {
    session_id: 'live_abc123',
    workspace_identity: 'repo_1234',
    repo_name: 'sample-repo',
    canonical_root: '/workspace/sample-repo',
    session_generation: 1,
    state: 'WATCHING',
    freshness: 'VERIFIED_CURRENT',
    last_verified_snapshot_identity: 'git:abc123:deadbeef',
    last_analysis_id: 'an_1',
    latest_observed_change_generation: 3,
    published_change_generation: 3,
    pending_changes_count: 0,
    pending_paths_preview: [],
    analysis_in_progress: false,
    watcher_backend: 'native_watchfiles',
    health_status: 'healthy',
    active_alerts_count: 1,
    limits: {
      debounce_ms: 350,
      max_batch_wait_ms: 2000,
      max_pending_events: 2000,
      max_replay_events: 500,
      max_subscriber_queue: 256,
      max_history_entries: 200,
      max_history_bytes: 8 * 1024 * 1024,
      max_event_payload_bytes: 65536,
      reconcile_interval_seconds: 60,
      poll_interval_ms: 500,
      idle_timeout_seconds: 3600,
      max_observer_restarts: 5,
      workers: null,
    },
    diagnostics: {
      watcher_backend: 'native_watchfiles',
      watcher_alive: true,
      watcher_restarts: 0,
      pending_events_count: 0,
      queue_high_water_mark: 4,
      overflow_count: 0,
      total_raw_events: 12,
      total_batches_flushed: 3,
      total_analyses_completed: 3,
      total_analyses_superseded: 1,
      total_analyses_failed: 0,
      total_reconciliations: 3,
      active_subscribers: 1,
      slow_subscriber_resets: 0,
      last_analysis_duration_ms: 85,
      last_reused_files: 9,
      last_reparsed_files: 1,
      last_analysis_phase: 'idle',
      current_analysis_progress_pct: 100,
      history_entries_count: 1,
      history_estimated_bytes: 1024,
    },
    created_at: '2026-11-29T10:00:00Z',
    last_active_at: '2026-11-29T10:01:00Z',
    last_verified_at: '2026-11-29T10:01:00Z',
    ...overrides,
  };
}

function makeAlert(overrides: Partial<LiveAlert> = {}): LiveAlert {
  return {
    alert_id: 'alert_cycle_1',
    category: 'NEW_CYCLE',
    severity: 'critical',
    confidence: 'high',
    title: 'New circular dependency (2 hops)',
    explanation: 'Cycle detected across a.py -> b.py -> a.py.',
    affected_modules: ['a.py', 'b.py'],
    before_snapshot_identity: 'snap_1',
    after_snapshot_identity: 'snap_2',
    evidence_refs: ['cycle:CYC-1', 'module:a.py'],
    first_observed_at: '2026-11-29T10:01:00Z',
    last_observed_at: '2026-11-29T10:01:00Z',
    status: 'ACTIVE',
    resolution_state: 'unresolved',
    is_underlying_issue_present: true,
    occurrence_count: 1,
    ...overrides,
  };
}

describe('Live SSE Sequence Guard & Alert Deduplication', () => {
  it('rejects out-of-order, duplicate, and stale-generation events while honoring stream_reset', () => {
    let guard = createStreamSequenceGuard('live_1', 2);

    const ev5: LiveEventEnvelope = {
      schema_version: '1.0',
      session_id: 'live_1',
      session_generation: 2,
      event_id: '2:5',
      sequence: 5,
      event_type: 'snapshot_published',
      timestamp: '2026-11-29T10:00:00Z',
      payload: {},
    };
    const r1 = evaluateIncomingLiveEvent(guard, ev5);
    expect(r1.accepted).toBe(true);
    guard = r1.nextGuard;

    // Duplicate event rejected idempotently
    expect(evaluateIncomingLiveEvent(guard, ev5).accepted).toBe(false);

    // Out-of-order lower sequence rejected
    const ev3: LiveEventEnvelope = { ...ev5, event_id: '2:3', sequence: 3 };
    const rOutOfOrder = evaluateIncomingLiveEvent(guard, ev3);
    expect(rOutOfOrder.accepted).toBe(false);
    expect(rOutOfOrder.reason).toBe('out_of_order_stale');

    // Older session generation rejected
    const evOldGen: LiveEventEnvelope = { ...ev5, session_generation: 1, event_id: '1:99', sequence: 99 };
    const rOldGen = evaluateIncomingLiveEvent(guard, evOldGen);
    expect(rOldGen.accepted).toBe(false);
    expect(rOldGen.reason).toBe('stale_generation');

    // Stream reset advances sequence cleanly
    const evReset: LiveEventEnvelope = {
      ...ev5,
      session_generation: 3,
      event_id: '3:1',
      sequence: 1,
      event_type: 'stream_reset',
    };
    const rReset = evaluateIncomingLiveEvent(guard, evReset);
    expect(rReset.accepted).toBe(true);
    expect(rReset.nextGuard.sessionGeneration).toBe(3);
  });

  it('deduplicates repeated alerts by alert_id and preserves ordering', () => {
    const a1 = makeAlert({ alert_id: 'alert_1', status: 'ACTIVE', occurrence_count: 1 });
    const a1Updated = makeAlert({ alert_id: 'alert_1', status: 'ACKNOWLEDGED', occurrence_count: 2 });
    const list1 = upsertLiveAlert([], a1);
    const list2 = upsertLiveAlert(list1, a1Updated);
    expect(list2).toHaveLength(1);
    expect(list2[0].status).toBe('ACKNOWLEDGED');
    expect(list2[0].occurrence_count).toBe(2);
  });
});

describe('Stable Incremental Live Graph Layout', () => {
  it('preserves surviving node positions when adding or removing modules', () => {
    const fA = makeFile('src/a.py');
    const fB = makeFile('src/b.py');
    const fC = makeFile('src/c.py');
    const eAB: DependencyEdge = {
      id: 'src/a.py->src/b.py',
      source: 'src/a.py',
      target: 'src/b.py',
      import_names: ['b'],
      line: 1,
      in_cycle: false,
    };

    const initial = computeBaseGraphLayout([fA, fB], [eAB], 'layered', 'balanced', 'files');
    const posABefore = initial.positions.get('src/a.py');
    const posBBefore = initial.positions.get('src/b.py');
    expect(posABefore).toBeDefined();
    expect(posBBefore).toBeDefined();

    // Add node C connected to B -> A and B must keep exact coordinates!
    const eBC: DependencyEdge = {
      id: 'src/b.py->src/c.py',
      source: 'src/b.py',
      target: 'src/c.py',
      import_names: ['c'],
      line: 2,
      in_cycle: false,
    };
    const afterAdd = mergeIncrementalBaseLayout(initial, [fA, fB, fC], [eAB, eBC], 'layered', 'balanced', 'files');
    expect(afterAdd.positions.get('src/a.py')).toEqual(posABefore);
    expect(afterAdd.positions.get('src/b.py')).toEqual(posBBefore);
    expect(afterAdd.positions.get('src/c.py')).toBeDefined();

    // Remove node B -> A and C keep exact coordinates, B removed cleanly
    const posC = afterAdd.positions.get('src/c.py');
    const afterRemove = mergeIncrementalBaseLayout(afterAdd, [fA, fC], [], 'layered', 'balanced', 'files');
    expect(afterRemove.positions.get('src/a.py')).toEqual(posABefore);
    expect(afterRemove.positions.get('src/c.py')).toEqual(posC);
    expect(afterRemove.positions.has('src/b.py')).toBe(false);
  });
});

describe('LiveWorkstationView Component', () => {
  it('renders separate SSE connection and freshness status, timeline, alerts, and Advanced diagnostics', () => {
    const onPause = vi.fn();
    const onReconcile = vi.fn();
    const onStop = vi.fn();
    const onAck = vi.fn();
    const onInspect = vi.fn();

    const historyEntry: LiveHistoryEntry = {
      entry_id: 'hist_1',
      session_id: 'live_abc123',
      session_generation: 1,
      event_kind: 'live_update',
      timestamp: '2026-11-29T10:01:00Z',
      change_generation: 3,
      changed_file_count: 1,
      changed_paths_preview: ['a.py'],
      analysis_duration_ms: 85,
      reused_files: 9,
      reparsed_files: 1,
      snapshot_identity: 'git:abc123:deadbeef',
      snapshot_available: true,
      freshness: 'VERIFIED_CURRENT',
      has_architectural_changes: true,
      new_alert_ids: ['alert_cycle_1'],
      resolved_alert_ids: [],
      summary: 'Architectural delta: cycles +1 new/-0 resolved.',
    };

    render(
      <LiveWorkstationView
        sourceType="local"
        targetPath="/workspace/sample-repo"
        session={makeSession()}
        connectionState="connected"
        history={[historyEntry]}
        alerts={[makeAlert()]}
        busyAction={null}
        liveError={null}
        workstationMode="advanced"
        onStartWatch={vi.fn()}
        onPauseWatch={onPause}
        onResumeWatch={vi.fn()}
        onReconcileNow={onReconcile}
        onStopWatch={onStop}
        onClearHistory={vi.fn()}
        onAcknowledgeAlert={onAck}
        onInspectModuleInStudio={onInspect}
      />
    );

    expect(screen.getByTestId('live-compact-status-badge')).toBeInTheDocument();
    expect(screen.getByTestId('live-sse-connection-badge')).toBeInTheDocument();
    expect(screen.getByTestId('live-advanced-diagnostics')).toBeInTheDocument();
    expect(screen.getByTestId('live-timeline-panel')).toHaveTextContent('Architectural delta: cycles +1 new/-0 resolved.');
    expect(screen.getByTestId('live-alerts-panel')).toHaveTextContent('New circular dependency (2 hops)');

    fireEvent.click(screen.getByTestId('live-pause-btn'));
    expect(onPause).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId('live-reconcile-btn'));
    expect(onReconcile).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId('ack-alert-alert_cycle_1'));
    expect(onAck).toHaveBeenCalledWith('alert_cycle_1');

    fireEvent.click(screen.getAllByText('a.py')[0]);
    expect(onInspect).toHaveBeenCalledWith('a.py');
  });

  it('shows honest paused freshness warning and resume control when paused', () => {
    const onResume = vi.fn();
    render(
      <LiveWorkstationView
        sourceType="local"
        targetPath="/workspace/sample-repo"
        session={makeSession({ state: 'PAUSED', freshness: 'STALE' })}
        connectionState="connected"
        history={[]}
        alerts={[makeAlert({ status: 'ACKNOWLEDGED', is_underlying_issue_present: true })]}
        busyAction={null}
        liveError={null}
        workstationMode="simple"
        onStartWatch={vi.fn()}
        onPauseWatch={vi.fn()}
        onResumeWatch={onResume}
        onReconcileNow={vi.fn()}
        onStopWatch={vi.fn()}
        onClearHistory={vi.fn()}
        onAcknowledgeAlert={vi.fn()}
        onInspectModuleInStudio={vi.fn()}
      />
    );

    expect(screen.getByTestId('live-paused-disclosure')).toBeInTheDocument();
    expect(screen.queryByTestId('live-advanced-diagnostics')).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId('live-resume-btn'));
    expect(onResume).toHaveBeenCalledTimes(1);
  });
});
