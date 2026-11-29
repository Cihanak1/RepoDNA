import React, { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Pause,
  Play,
  Radio,
  RefreshCw,
  ShieldAlert,
  Square,
  Trash2,
  Wifi,
  WifiOff,
} from 'lucide-react';
import type {
  AlertStatus,
  FreshnessLevel,
  LiveAlert,
  LiveHistoryEntry,
  LiveSessionInfo,
  SseConnectionState,
} from '../types/live';
import type { SourceType } from '../types/repodna';
import type { WorkstationMode } from '../utils/preferences';

interface LiveWorkstationViewProps {
  sourceType: SourceType;
  targetPath: string;
  session: LiveSessionInfo | null;
  connectionState: SseConnectionState;
  history: LiveHistoryEntry[];
  alerts: LiveAlert[];
  busyAction: string | null;
  liveError: string | null;
  workstationMode: WorkstationMode;
  onStartWatch: (forcePolling?: boolean) => void;
  onPauseWatch: () => void;
  onResumeWatch: () => void;
  onReconcileNow: () => void;
  onStopWatch: () => void;
  onClearHistory: () => void;
  onAcknowledgeAlert: (alertId: string) => void;
  onInspectModuleInStudio: (fileId: string) => void;
}

export function deriveCompactLiveBadge(
  session: LiveSessionInfo | null
): 'OFF' | 'WATCHING' | 'UPDATING' | 'PAUSED' | 'STALE' | 'DEGRADED' {
  if (!session || session.state === 'STOPPED') return 'OFF';
  if (session.state === 'FAILED' || session.state === 'DEGRADED' || session.freshness === 'DEGRADED') {
    return 'DEGRADED';
  }
  if (session.state === 'PAUSED') return 'PAUSED';
  if (
    session.state === 'STARTING' ||
    session.state === 'ANALYZING' ||
    session.state === 'DEBOUNCING' ||
    session.analysis_in_progress ||
    session.freshness === 'ANALYZING' ||
    session.freshness === 'CHANGE_PENDING'
  ) {
    return 'UPDATING';
  }
  if (session.freshness === 'STALE' || session.freshness === 'UNKNOWN') {
    return 'STALE';
  }
  return 'WATCHING';
}

function freshnessToneClass(freshness: FreshnessLevel | undefined): string {
  switch (freshness) {
    case 'VERIFIED_CURRENT':
      return 'bg-success/15 text-success border-success/40';
    case 'ANALYZING':
    case 'CHANGE_PENDING':
      return 'bg-accent/15 text-accent border-accent/40';
    case 'DEGRADED':
      return 'bg-danger/15 text-danger border-danger/40';
    case 'STALE':
    case 'UNKNOWN':
    default:
      return 'bg-warning/15 text-warning border-warning/40';
  }
}

function severityToneClass(severity: string): string {
  if (severity === 'critical') return 'bg-danger/15 text-danger border-danger/40';
  if (severity === 'warning') return 'bg-warning/15 text-warning border-warning/40';
  return 'bg-panel text-muted border-line';
}

export const LiveWorkstationView: React.FC<LiveWorkstationViewProps> = ({
  sourceType,
  targetPath,
  session,
  connectionState,
  history,
  alerts,
  busyAction,
  liveError,
  workstationMode,
  onStartWatch,
  onPauseWatch,
  onResumeWatch,
  onReconcileNow,
  onStopWatch,
  onClearHistory,
  onAcknowledgeAlert,
  onInspectModuleInStudio,
}) => {
  const { t } = useTranslation();
  const [alertFilter, setAlertFilter] = useState<'ALL' | AlertStatus>('ALL');
  const [forcePolling, setForcePolling] = useState(false);

  const isRunning =
    session !== null &&
    session.state !== 'STOPPED' &&
    session.state !== 'FAILED';
  const isPaused = session?.state === 'PAUSED';
  const canStartLocal = sourceType === 'local' && targetPath.trim().length > 0 && targetPath !== 'demo';

  const compactBadge = deriveCompactLiveBadge(session);

  const filteredAlerts = useMemo(() => {
    if (alertFilter === 'ALL') return alerts;
    return alerts.filter((a) => a.status === alertFilter);
  }, [alerts, alertFilter]);

  const activeAlertsCount = useMemo(
    () => alerts.filter((a) => a.status === 'ACTIVE' || a.status === 'UNKNOWN').length,
    [alerts]
  );

  const latestDeltaEntry = useMemo(
    () => history.find((h) => h.delta && h.has_architectural_changes) ?? history[0] ?? null,
    [history]
  );

  return (
    <div
      data-testid="live-workstation-view"
      className="flex-1 overflow-auto bg-canvas text-ink"
    >
      {/* Top Control & Honesty Disclosure Strip */}
      <section className="border-b border-line bg-panel px-4 py-3">
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Radio className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
              <h2 className="text-sm font-semibold m-0 text-ink">
                {t('live.title')}
              </h2>
              <span
                data-testid="live-compact-status-badge"
                className={`text-[11px] font-mono font-semibold px-2 py-0.5 rounded border ${freshnessToneClass(
                  session?.freshness
                )}`}
              >
                {t(`live.status.${compactBadge}`)}
              </span>

              {/* Separate SSE Stream Connection Indicator (never conflated with freshness) */}
              <span
                data-testid="live-sse-connection-badge"
                className={`text-[11px] font-mono px-2 py-0.5 rounded border flex items-center gap-1 ${
                  connectionState === 'connected'
                    ? 'bg-panel text-ink border-line'
                    : connectionState === 'reconnecting' || connectionState === 'connecting'
                    ? 'bg-warning/15 text-warning border-warning/40'
                    : 'bg-panel text-muted border-line'
                }`}
              >
                {connectionState === 'connected' ? (
                  <Wifi className="w-3 h-3 text-success" aria-hidden="true" />
                ) : (
                  <WifiOff className="w-3 h-3 text-muted" aria-hidden="true" />
                )}
                <span>{t(`live.connection.${connectionState}`)}</span>
              </span>
            </div>

            <p className="text-xs text-muted mt-1 mb-0">
              {session
                ? `${session.repo_name} — ${t('live.freshnessLabel')}: ${t(
                    `live.freshness.${session.freshness}`
                  )}`
                : canStartLocal
                ? t('live.optInSubtitle')
                : t('live.localOnlyNotice')}
            </p>
          </div>

          {/* Primary Opt-In Session Controls */}
          <div className="flex flex-wrap items-center gap-2">
            {!isRunning ? (
              <>
                {workstationMode === 'advanced' && (
                  <label className="flex items-center gap-1.5 text-xs text-muted px-2 py-1 rounded border border-line bg-canvas cursor-pointer">
                    <input
                      type="checkbox"
                      checked={forcePolling}
                      onChange={(e) => setForcePolling(e.target.checked)}
                    />
                    <span>{t('live.forcePolling')}</span>
                  </label>
                )}
                <button
                  type="button"
                  data-testid="live-start-btn"
                  disabled={!canStartLocal || busyAction !== null}
                  onClick={() => onStartWatch(forcePolling)}
                  className="px-3 py-1.5 min-h-8 rounded-md bg-accent-solid text-white text-xs font-semibold flex items-center gap-1.5 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  <Play className="w-3.5 h-3.5" aria-hidden="true" />
                  {busyAction === 'start' ? t('live.starting') : t('live.startWatch')}
                </button>
              </>
            ) : (
              <>
                {isPaused ? (
                  <button
                    type="button"
                    data-testid="live-resume-btn"
                    disabled={busyAction !== null}
                    onClick={onResumeWatch}
                    className="px-3 py-1.5 min-h-8 rounded-md bg-accent-solid text-white text-xs font-semibold flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
                  >
                    <Play className="w-3.5 h-3.5" aria-hidden="true" />
                    {t('live.resume')}
                  </button>
                ) : (
                  <button
                    type="button"
                    data-testid="live-pause-btn"
                    disabled={busyAction !== null}
                    onClick={onPauseWatch}
                    className="px-3 py-1.5 min-h-8 rounded-md bg-canvas hover:bg-raised border border-line text-ink text-xs font-medium flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
                  >
                    <Pause className="w-3.5 h-3.5" aria-hidden="true" />
                    {t('live.pause')}
                  </button>
                )}

                <button
                  type="button"
                  data-testid="live-reconcile-btn"
                  disabled={busyAction !== null || isPaused}
                  onClick={onReconcileNow}
                  className="px-3 py-1.5 min-h-8 rounded-md bg-canvas hover:bg-raised border border-line text-ink text-xs font-medium flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
                >
                  <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                  {t('live.reconcileNow')}
                </button>

                <button
                  type="button"
                  data-testid="live-stop-btn"
                  disabled={busyAction !== null}
                  onClick={onStopWatch}
                  className="px-3 py-1.5 min-h-8 rounded-md bg-danger-solid text-white text-xs font-semibold flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
                >
                  <Square className="w-3.5 h-3.5" aria-hidden="true" />
                  {t('live.stopWatch')}
                </button>
              </>
            )}
          </div>
        </div>
      </section>

      {liveError && (
        <div
          role="alert"
          data-testid="live-error-banner"
          className="border-b border-danger/50 bg-danger/10 px-4 py-2 text-xs text-danger"
        >
          <div className="max-w-7xl mx-auto flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{liveError}</span>
          </div>
        </div>
      )}

      {/* Honest Freshness vs Connection Disclosure */}
      {session && isPaused && (
        <div
          data-testid="live-paused-disclosure"
          className="border-b border-warning/40 bg-warning/10 px-4 py-2 text-xs text-warning"
        >
          <div className="max-w-7xl mx-auto">
            {t('live.pausedFreshnessWarning')}
          </div>
        </div>
      )}

      {session && session.diagnostics.degraded_reason && (
        <div
          data-testid="live-degraded-disclosure"
          className="border-b border-danger/40 bg-danger/10 px-4 py-2 text-xs text-danger"
        >
          <div className="max-w-7xl mx-auto">
            {t('live.degradedPrefix')}: {session.diagnostics.degraded_reason}
          </div>
        </div>
      )}

      <div className="max-w-7xl mx-auto px-4 py-4 space-y-5">
        {/* Summary Row (Simple vs Advanced) */}
        <section aria-label={t('live.summarySection')} className="border border-line rounded-md bg-panel">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-line">
            <div className="p-3">
              <div className="text-[11px] text-muted">{t('live.watchStateLabel')}</div>
              <div className="text-sm font-semibold mt-0.5 text-ink" data-testid="live-summary-state">
                {session ? t(`live.status.${compactBadge}`) : t('live.status.OFF')}
              </div>
              <div className="text-[11px] text-muted mt-0.5 font-mono">
                {session ? t(`live.freshness.${session.freshness}`) : t('live.notStarted')}
              </div>
            </div>

            <div className="p-3">
              <div className="text-[11px] text-muted">{t('live.lastVerifiedLabel')}</div>
              <div className="text-sm font-semibold mt-0.5 text-ink font-mono">
                {session?.last_verified_at
                  ? new Date(session.last_verified_at).toLocaleTimeString()
                  : '—'}
              </div>
              <div className="text-[11px] text-muted mt-0.5 font-mono truncate" title={session?.last_verified_snapshot_identity ?? ''}>
                {session?.last_verified_snapshot_identity
                  ? session.last_verified_snapshot_identity.slice(0, 26)
                  : t('live.noSnapshotYet')}
              </div>
            </div>

            <div className="p-3">
              <div className="text-[11px] text-muted">{t('live.lastDeltaLabel')}</div>
              <div className="text-xs font-medium mt-0.5 text-ink line-clamp-2" data-testid="live-summary-delta">
                {latestDeltaEntry ? latestDeltaEntry.summary : t('live.noChangesYet')}
              </div>
            </div>

            <div className="p-3">
              <div className="text-[11px] text-muted">{t('live.activeRisksLabel')}</div>
              <div
                data-testid="live-active-risks-count"
                className={`text-sm font-semibold mt-0.5 font-mono ${
                  activeAlertsCount > 0 ? 'text-danger' : 'text-success'
                }`}
              >
                {activeAlertsCount}
              </div>
              <div className="text-[11px] text-muted mt-0.5">
                {activeAlertsCount > 0
                  ? t('live.reviewAlertsBelow')
                  : t('live.noActiveRisks')}
              </div>
            </div>
          </div>

          {/* Advanced Diagnostics Table */}
          {workstationMode === 'advanced' && session && (
            <div
              data-testid="live-advanced-diagnostics"
              className="border-t border-line bg-canvas px-3 py-2.5 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs"
            >
              <div>
                <div className="text-[11px] text-muted">{t('live.diag.backend')}</div>
                <div className="font-mono text-ink">{session.watcher_backend}</div>
              </div>
              <div>
                <div className="text-[11px] text-muted">{t('live.diag.pendingFiles')}</div>
                <div className="font-mono text-ink">
                  {session.pending_changes_count} (hwm: {session.diagnostics.queue_high_water_mark})
                </div>
              </div>
              <div>
                <div className="text-[11px] text-muted">{t('live.diag.phase')}</div>
                <div className="font-mono text-ink">
                  {session.diagnostics.last_analysis_phase} ({session.diagnostics.last_analysis_duration_ms} ms)
                </div>
              </div>
              <div>
                <div className="text-[11px] text-muted">{t('live.diag.reuseRatio')}</div>
                <div className="font-mono text-ink">
                  {session.diagnostics.last_reused_files} / {session.diagnostics.last_reparsed_files}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-muted">{t('live.diag.generation')}</div>
                <div className="font-mono text-ink">
                  g{session.session_generation} · {session.published_change_generation}/{session.latest_observed_change_generation}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-muted">{t('live.diag.batchesReconciles')}</div>
                <div className="font-mono text-ink">
                  {session.diagnostics.total_batches_flushed}b · {session.diagnostics.total_reconciliations}r · {session.diagnostics.overflow_count}ovf
                </div>
              </div>
            </div>
          )}
        </section>

        {/* Main Split: Working-Tree Live Timeline + Live Guardian Alerts */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
          {/* Live Working-Tree Timeline */}
          <section
            aria-labelledby="live-timeline-heading"
            data-testid="live-timeline-panel"
            className="border border-line rounded-md bg-panel"
          >
            <div className="flex items-center justify-between px-3 py-2.5 border-b border-line">
              <div className="flex items-center gap-2">
                <Clock className="w-4 h-4 text-accent" aria-hidden="true" />
                <h3 id="live-timeline-heading" className="text-xs font-semibold m-0 text-ink">
                  {t('live.timelineTitle')} ({history.length})
                </h3>
              </div>
              {session && history.length > 0 && (
                <button
                  type="button"
                  data-testid="live-clear-history-btn"
                  onClick={onClearHistory}
                  className="px-2 py-1 rounded text-[11px] text-muted hover:text-ink hover:bg-raised flex items-center gap-1 cursor-pointer"
                >
                  <Trash2 className="w-3 h-3" aria-hidden="true" />
                  {t('live.clearHistory')}
                </button>
              )}
            </div>

            {history.length === 0 ? (
              <div className="p-4 text-xs text-muted">
                {t('live.timelineEmpty')}
              </div>
            ) : (
              <ol className="divide-y divide-line m-0 p-0 list-none max-h-[520px] overflow-auto">
                {history.map((entry) => {
                  const delta = entry.delta;
                  const focusableModules = Array.from(
                    new Set([
                      ...(delta?.added_modules ?? []),
                      ...(delta?.added_edges.map((e) => e.source) ?? []),
                      ...(delta?.new_cycles.flatMap((c) => c.nodes) ?? []),
                      ...(entry.changed_paths_preview ?? []),
                    ])
                  ).slice(0, 6);

                  return (
                    <li key={entry.entry_id} className="p-3 space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-canvas border border-line text-ink">
                            {entry.event_kind}
                          </span>
                          <span className="text-[11px] font-mono text-muted">
                            {new Date(entry.timestamp).toLocaleTimeString()}
                          </span>
                          {entry.analysis_duration_ms > 0 && (
                            <span className="text-[11px] font-mono text-muted">
                              {entry.analysis_duration_ms} ms
                            </span>
                          )}
                        </div>
                        <span className="text-[11px] font-mono text-muted">
                          {entry.changed_file_count} {t('live.filesShort')}
                          {!entry.snapshot_available && ` · ${t('live.snapshotUnavailable')}`}
                        </span>
                      </div>

                      <p className="text-xs text-ink m-0">{entry.summary}</p>

                      {delta && delta.has_architectural_changes && (
                        <div className="flex flex-wrap gap-1.5 text-[11px] font-mono">
                          {delta.new_cycles.length > 0 && (
                            <span className="px-1.5 py-0.5 rounded bg-danger/15 text-danger">
                              +{delta.new_cycles.length} {t('live.cyclesLabel')}
                            </span>
                          )}
                          {delta.resolved_cycles.length > 0 && (
                            <span className="px-1.5 py-0.5 rounded bg-success/15 text-success">
                              -{delta.resolved_cycles.length} {t('live.cyclesLabel')}
                            </span>
                          )}
                          {(delta.added_edges.length > 0 || delta.removed_edges.length > 0) && (
                            <span className="px-1.5 py-0.5 rounded bg-canvas border border-line text-muted">
                              edges +{delta.added_edges.length}/-{delta.removed_edges.length}
                            </span>
                          )}
                          {delta.public_interface_changes.length > 0 && (
                            <span className="px-1.5 py-0.5 rounded bg-canvas border border-line text-muted">
                              {delta.public_interface_changes.length} {t('live.symbolsLabel')}
                            </span>
                          )}
                        </div>
                      )}

                      {focusableModules.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {focusableModules.map((modId) => (
                            <button
                              key={`${entry.entry_id}-${modId}`}
                              type="button"
                              onClick={() => onInspectModuleInStudio(modId)}
                              className="px-1.5 py-0.5 rounded bg-canvas hover:bg-raised border border-line text-[11px] font-mono text-accent cursor-pointer"
                            >
                              {modId}
                            </button>
                          ))}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ol>
            )}
          </section>

          {/* Live Guardian Alerts Panel */}
          <section
            aria-labelledby="live-alerts-heading"
            data-testid="live-alerts-panel"
            className="border border-line rounded-md bg-panel"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 border-b border-line">
              <div className="flex items-center gap-2">
                <ShieldAlert className="w-4 h-4 text-accent" aria-hidden="true" />
                <h3 id="live-alerts-heading" className="text-xs font-semibold m-0 text-ink">
                  {t('live.alertsTitle')} ({filteredAlerts.length})
                </h3>
              </div>

              <div role="group" aria-label={t('live.filterAlerts')} className="flex items-center gap-1 text-[11px]">
                {(['ALL', 'ACTIVE', 'ACKNOWLEDGED', 'RESOLVED'] as const).map((st) => (
                  <button
                    key={st}
                    type="button"
                    aria-pressed={alertFilter === st}
                    onClick={() => setAlertFilter(st)}
                    className={`px-2 py-0.5 rounded cursor-pointer ${
                      alertFilter === st
                        ? 'bg-accent-solid text-white'
                        : 'text-muted hover:text-ink hover:bg-raised'
                    }`}
                  >
                    {t(`live.alertFilter.${st}`)}
                  </button>
                ))}
              </div>
            </div>

            {filteredAlerts.length === 0 ? (
              <div className="p-4 text-xs text-muted flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-success shrink-0" aria-hidden="true" />
                <span>{t('live.alertsEmpty')}</span>
              </div>
            ) : (
              <ul className="divide-y divide-line m-0 p-0 list-none max-h-[520px] overflow-auto">
                {filteredAlerts.map((alert) => (
                  <li
                    key={alert.alert_id}
                    data-testid={`live-alert-${alert.alert_id}`}
                    data-alert-status={alert.status}
                    data-alert-category={alert.category}
                    className="p-3 space-y-2"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded border ${severityToneClass(
                            alert.severity
                          )}`}
                        >
                          {alert.severity.toUpperCase()}
                        </span>
                        <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-canvas border border-line text-ink">
                          {alert.category}
                        </span>
                        <span className="text-[11px] font-mono text-muted">
                          {alert.status}
                        </span>
                      </div>

                      {alert.status === 'ACTIVE' && (
                        <button
                          type="button"
                          data-testid={`ack-alert-${alert.alert_id}`}
                          onClick={() => onAcknowledgeAlert(alert.alert_id)}
                          className="px-2 py-0.5 rounded bg-canvas hover:bg-raised border border-line text-[11px] text-ink cursor-pointer"
                        >
                          {t('live.acknowledge')}
                        </button>
                      )}
                    </div>

                    <div>
                      <div className="text-xs font-semibold text-ink">{alert.title}</div>
                      <p className="text-xs text-muted mt-0.5 mb-0">{alert.explanation}</p>
                      {alert.status === 'ACKNOWLEDGED' && alert.is_underlying_issue_present && (
                        <p className="text-[11px] text-warning mt-1 mb-0">
                          {t('live.acknowledgedStillPresent')}
                        </p>
                      )}
                    </div>

                    {alert.affected_modules.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {alert.affected_modules.slice(0, 6).map((modId) => (
                          <button
                            key={`${alert.alert_id}-${modId}`}
                            type="button"
                            onClick={() => onInspectModuleInStudio(modId)}
                            className="px-1.5 py-0.5 rounded bg-canvas hover:bg-raised border border-line text-[11px] font-mono text-accent cursor-pointer"
                          >
                            {modId}
                          </button>
                        ))}
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-muted">
                      <span>{t('live.confidenceLabel')}: {alert.confidence}</span>
                      {alert.evidence_refs.length > 0 && (
                        <span className="truncate">
                          {t('live.evidenceLabel')}: {alert.evidence_refs.slice(0, 2).join(', ')}
                        </span>
                      )}
                      <span>
                        <Activity className="w-3 h-3 inline mr-0.5" aria-hidden="true" />
                        ×{alert.occurrence_count}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
};
