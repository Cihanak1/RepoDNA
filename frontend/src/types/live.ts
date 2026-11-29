import type { AnalysisResult, ScanLimits, SeverityLevel } from './repodna';

export type LiveSessionState =
  | 'STARTING'
  | 'WATCHING'
  | 'DEBOUNCING'
  | 'ANALYZING'
  | 'PAUSED'
  | 'DEGRADED'
  | 'STOPPING'
  | 'STOPPED'
  | 'FAILED';

export type FreshnessLevel =
  | 'VERIFIED_CURRENT'
  | 'CHANGE_PENDING'
  | 'ANALYZING'
  | 'STALE'
  | 'UNKNOWN'
  | 'DEGRADED';

export type WatcherBackend = 'native_watchfiles' | 'polling_fallback' | 'disabled';

export type SseConnectionState =
  | 'disconnected'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'error';

export type LiveEventType =
  | 'session_started'
  | 'session_state_changed'
  | 'filesystem_batch'
  | 'analysis_started'
  | 'analysis_progress'
  | 'analysis_completed'
  | 'analysis_superseded'
  | 'analysis_failed'
  | 'architecture_delta'
  | 'alert_created'
  | 'alert_resolved'
  | 'snapshot_published'
  | 'freshness_changed'
  | 'reconciliation_required'
  | 'stream_reset'
  | 'session_stopped';

export type AlertCategory =
  | 'NEW_CYCLE'
  | 'CONTRACT_REGRESSION'
  | 'COUPLING_INCREASE'
  | 'COVERAGE_REGRESSION'
  | 'RESOLVER_FAILURE'
  | 'STALE_ANALYSIS'
  | 'WATCHER_DEGRADED';

export type AlertStatus = 'ACTIVE' | 'ACKNOWLEDGED' | 'RESOLVED' | 'UNKNOWN';

export interface LiveResourceLimits {
  debounce_ms: number;
  max_batch_wait_ms: number;
  max_pending_events: number;
  max_replay_events: number;
  max_subscriber_queue: number;
  max_history_entries: number;
  max_history_bytes: number;
  max_event_payload_bytes: number;
  reconcile_interval_seconds: number;
  poll_interval_ms: number;
  idle_timeout_seconds: number;
  max_observer_restarts: number;
  workers: number | null;
}

export interface LiveSessionCreateRequest {
  target: string;
  limits?: ScanLimits;
  live_limits?: Partial<LiveResourceLimits>;
  force_polling?: boolean;
  use_cache?: boolean;
  persist_history?: boolean;
}

export interface LiveHealthDiagnostics {
  watcher_backend: WatcherBackend;
  watcher_alive: boolean;
  watcher_restarts: number;
  last_error?: string | null;
  degraded_reason?: string | null;
  pending_events_count: number;
  queue_high_water_mark: number;
  overflow_count: number;
  total_raw_events: number;
  total_batches_flushed: number;
  total_analyses_completed: number;
  total_analyses_superseded: number;
  total_analyses_failed: number;
  total_reconciliations: number;
  active_subscribers: number;
  slow_subscriber_resets: number;
  last_analysis_duration_ms: number;
  last_reused_files: number;
  last_reparsed_files: number;
  last_reconciliation_at?: string | null;
  last_analysis_phase: string;
  current_analysis_progress_pct: number;
  history_entries_count: number;
  history_estimated_bytes: number;
}

export interface LiveSessionInfo {
  session_id: string;
  workspace_identity: string;
  repo_name: string;
  canonical_root: string;
  session_generation: number;
  state: LiveSessionState;
  freshness: FreshnessLevel;
  last_verified_snapshot_identity?: string | null;
  last_analysis_id?: string | null;
  quality_freshness?: FreshnessLevel;
  quality_findings_count?: number;
  latest_observed_change_generation: number;
  published_change_generation: number;
  pending_changes_count: number;
  pending_paths_preview: string[];
  analysis_in_progress: boolean;
  watcher_backend: WatcherBackend;
  health_status: 'healthy' | 'degraded' | 'stopped' | 'failed';
  active_alerts_count: number;
  limits: LiveResourceLimits;
  diagnostics: LiveHealthDiagnostics;
  created_at: string;
  last_active_at: string;
  last_verified_at?: string | null;
  owner_pid?: number | null;
}

export interface EdgeChangeItem {
  source: string;
  target: string;
  change_type: 'added' | 'removed' | 'changed';
  import_names_before: string[];
  import_names_after: string[];
  in_cycle: boolean;
}

export interface RenamedModuleDelta {
  old_path: string;
  new_path: string;
  confidence: number;
  status: 'verified' | 'candidate';
  reason: string;
}

export interface CycleDeltaSummary {
  id: string;
  nodes: string[];
  length: number;
  severity: SeverityLevel;
  description: string;
}

export interface CouplingHotspotDelta {
  file_id: string;
  fan_in_before: number;
  fan_in_after: number;
  fan_in_delta: number;
  fan_out_before: number;
  fan_out_after: number;
  fan_out_delta: number;
  instability_before: number;
  instability_after: number;
  instability_delta: number;
  is_new_hotspot: boolean;
}

export interface ContractDeltaItem {
  rule_id: string;
  rule_title: string;
  severity: string;
  source_file: string;
  target_file: string;
  line: number;
  message: string;
}

export interface SymbolDeltaItem {
  file_id: string;
  symbol_name: string;
  kind: string;
  change_type: 'added' | 'removed' | 'changed';
  line_before?: number | null;
  line_after?: number | null;
}

export interface LiveArchitectureDelta {
  delta_id: string;
  before_snapshot_identity?: string | null;
  after_snapshot_identity: string;
  computed_at: string;
  has_architectural_changes: boolean;
  confidence: string;
  completeness: 'complete' | 'partial' | 'truncated';
  caveats: string[];
  added_modules: string[];
  removed_modules: string[];
  renamed_modules: RenamedModuleDelta[];
  added_edges: EdgeChangeItem[];
  removed_edges: EdgeChangeItem[];
  changed_edges: EdgeChangeItem[];
  new_cycles: CycleDeltaSummary[];
  resolved_cycles: CycleDeltaSummary[];
  persisting_cycles_count: number;
  new_contract_violations: ContractDeltaItem[];
  resolved_contract_violations: ContractDeltaItem[];
  coupling_deltas: CouplingHotspotDelta[];
  new_high_coupling_hotspots: string[];
  symbol_changes: SymbolDeltaItem[];
  public_interface_changes: SymbolDeltaItem[];
  health_score_before?: number | null;
  health_score_after?: number | null;
  health_score_delta?: number | null;
  ast_coverage_before_pct: number;
  ast_coverage_after_pct: number;
  coverage_delta_pct: number;
  coverage_regressed: boolean;
  coverage_recovered: boolean;
  evidence_freshness_changed: boolean;
  summary_text: string;
}

export interface LiveAlert {
  alert_id: string;
  category: AlertCategory;
  severity: SeverityLevel;
  confidence: string;
  title: string;
  explanation: string;
  affected_modules: string[];
  before_snapshot_identity?: string | null;
  after_snapshot_identity?: string | null;
  evidence_refs: string[];
  first_observed_at: string;
  last_observed_at: string;
  resolved_at?: string | null;
  acknowledged_at?: string | null;
  status: AlertStatus;
  resolution_state: string;
  is_underlying_issue_present: boolean;
  occurrence_count: number;
}

export interface LiveHistoryEntry {
  entry_id: string;
  session_id: string;
  session_generation: number;
  event_kind: string;
  timestamp: string;
  change_generation: number;
  changed_file_count: number;
  changed_paths_preview: string[];
  analysis_duration_ms: number;
  analysis_mode_executed?: string | null;
  reused_files: number;
  reparsed_files: number;
  snapshot_identity?: string | null;
  previous_snapshot_identity?: string | null;
  snapshot_available: boolean;
  freshness: FreshnessLevel;
  has_architectural_changes: boolean;
  new_alert_ids: string[];
  resolved_alert_ids: string[];
  delta?: LiveArchitectureDelta | null;
  summary: string;
}

export interface LiveTimelineResponse {
  session_id: string;
  workspace_identity: string;
  total_entries: number;
  max_entries: number;
  entries: LiveHistoryEntry[];
}

export interface LiveAlertsResponse {
  session_id: string;
  workspace_identity: string;
  active_count: number;
  acknowledged_count: number;
  resolved_count: number;
  unknown_count: number;
  alerts: LiveAlert[];
}

export interface LiveSnapshotResponse {
  session_id: string;
  session_generation: number;
  state: LiveSessionState;
  freshness: FreshnessLevel;
  snapshot_identity?: string | null;
  published_change_generation: number;
  latest_observed_change_generation: number;
  analysis: AnalysisResult;
}

export interface LiveEventEnvelope {
  schema_version: string;
  session_id: string;
  session_generation: number;
  event_id: string;
  sequence: number;
  event_type: LiveEventType;
  timestamp: string;
  snapshot_identity?: string | null;
  payload: Record<string, unknown>;
}
