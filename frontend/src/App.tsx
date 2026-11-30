import React, { lazy, Suspense, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertCircle,
} from 'lucide-react';
import {
  acknowledgeLiveAlert,
  ApiError,
  cancelScanJob,
  clearLiveHistory,
  createLiveSession,
  fetchBackendHealth,
  fetchJobProgress,
  fetchJobResultWithRetry,
  fetchLiveAlerts,
  fetchLiveHistory,
  fetchLiveSession,
  fetchLiveSessionSnapshot,
  getExportUrl,
  getLiveEventsUrl,
  pauseLiveSession,
  reconcileLiveSession,
  resumeLiveSession,
  startAsyncScanJob,
  stopLiveSession,
} from './api/client';
import { CommandPaletteDialog } from './components/CommandPaletteDialog';
import { ContractInspector } from './components/ContractInspector';
import { ExplorerSidebar } from './components/ExplorerSidebar';
import { FolderBrowserDialog } from './components/FolderBrowserDialog';
import { GuardianOverview } from './components/GuardianOverview';
import { HeaderBar } from './components/HeaderBar';
import { InspectorPanel } from './components/InspectorPanel';
import { IntelligenceWorkstation } from './components/IntelligenceWorkstation';
import { Launchpad } from './components/Launchpad';
import { LiveWorkstationView } from './components/LiveWorkstationView';
import { CodeQualityWorkstationView } from './components/CodeQualityWorkstationView';
import { AgentIntelligenceWorkstationView } from './components/AgentIntelligenceWorkstationView';
import { WorkspaceIntelligenceView } from './components/WorkspaceIntelligenceView';
import { WorkstationActivityRail, type WorkstationDomain } from './components/WorkstationActivityRail';
import { WorkstationStatusBar } from './components/WorkstationStatusBar';
import { UnifiedFindingsView } from './components/UnifiedFindingsView';
import { ReportCenterView } from './components/ReportCenterView';
import { OnboardingTour } from './components/OnboardingTour';
import { PanelResizer } from './components/PanelResizer';
import { PassportViewer } from './components/PassportViewer';
import { RefactoringAdvisorView } from './components/RefactoringAdvisorView';
import { TimeMachineWorkstation } from './components/TimeMachineWorkstation';
import { readPreference, savePreference, type WorkstationMode } from './utils/preferences';
import { SummaryStrip } from './components/SummaryStrip';
import type {
  LiveAlert,
  LiveArchitectureDelta,
  LiveEventEnvelope,
  LiveHistoryEntry,
  LiveSessionInfo,
  SseConnectionState,
} from './types/live';
import type {
  AnalysisMode,
  AnalysisResult,
  DependencyEdge,
  FileNode,
  ScanLimits,
  ScanProgress,
  SourceType,
} from './types/repodna';
import {
  ALL_LIVE_EVENT_TYPES,
  createStreamSequenceGuard,
  evaluateIncomingLiveEvent,
  upsertLiveAlert,
  type StreamSequenceGuardState,
} from './utils/liveStream';
import {
  filterFiles,
  type GraphDensityMode,
  type GraphGroupingMode,
  type LayoutMode,
} from './utils/graphLayout';

const DependencyGraph = lazy(() => import('./components/DependencyGraph').then(module => ({ default: module.DependencyGraph })));
const HealthReportView = lazy(() => import('./components/HealthReportView').then(module => ({ default: module.HealthReportView })));

export const App: React.FC = () => {
  const { t, i18n } = useTranslation();
  const [defaultWorkspacePath, setDefaultWorkspacePath] = useState<string>('');
  const [sourceType, setSourceType] = useState<SourceType>('local');
  const [targetInput, setTargetInput] = useState<string>('');
  const userEditedTargetRef = useRef<boolean>(false);
  const handleTargetInputChange = useCallback((nextVal: string) => {
    userEditedTargetRef.current = true;
    setTargetInput(nextVal);
  }, []);
  const [branchInput, setBranchInput] = useState<string>('');
  const [limits, setLimits] = useState<ScanLimits>({
    max_files: 2500,
    max_file_size_bytes: 1_048_576,
    max_total_size_bytes: 104_857_600,
    timeout_seconds: 60,
  });
  const [analysisMode, setAnalysisMode] = useState<AnalysisMode>(() =>
    readPreference<AnalysisMode>('analysisMode', 'auto', (v): v is AnalysisMode => v === 'auto' || v === 'full' || v === 'incremental')
  );
  const [useCache, setUseCache] = useState<boolean>(true);
  const [workers, setWorkers] = useState<number | null>(null);
  useEffect(() => { savePreference('analysisMode', analysisMode); }, [analysisMode]);

  const [folderDialogOpen, setFolderDialogOpen] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [activeJob, setActiveJob] = useState<ScanProgress | null>(null);
  const [scanningTargetLabel, setScanningTargetLabel] = useState<string>('');
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [errorBanner, setErrorBanner] = useState<{ code: string; message: string } | null>(null);

  // Workstation Mode (Simple vs Advanced)
  const [workstationMode, setWorkstationMode] = useState<WorkstationMode>(() =>
    readPreference<WorkstationMode>('mode', 'simple', (v): v is WorkstationMode => v === 'simple' || v === 'advanced')
  );
  useEffect(() => { savePreference('mode', workstationMode); }, [workstationMode]);

  const [activeTab, setActiveTab] = useState<
    | 'studio'
    | 'live'
    | 'quality'
    | 'agent'
    | 'workspace'
    | 'findings'
    | 'reportcenter'
    | 'intelligence'
    | 'report'
    | 'guardian'
    | 'contract'
    | 'passport'
    | 'history'
    | 'advisor'
  >('studio');

  const [highContrast, setHighContrast] = useState<boolean>(() =>
    readPreference<boolean>('highContrast', false, (v): v is boolean => typeof v === 'boolean')
  );
  useEffect(() => {
    savePreference('highContrast', highContrast);
    if (typeof document !== 'undefined') {
      if (highContrast) {
        document.documentElement.setAttribute('data-contrast', 'high');
      } else {
        document.documentElement.removeAttribute('data-contrast');
      }
    }
  }, [highContrast]);

  const activeDomain: WorkstationDomain =
    activeTab === 'workspace'
      ? 'workspace'
      : activeTab === 'findings'
      ? 'findings'
      : activeTab === 'reportcenter' || activeTab === 'report'
      ? 'reports'
      : activeTab === 'agent'
      ? 'agent'
      : activeTab === 'live' || activeTab === 'history'
      ? 'changes'
      : activeTab === 'quality' || activeTab === 'intelligence'
      ? 'code'
      : 'architecture';

  const handleSelectDomain = (domain: WorkstationDomain) => {
    if (domain === 'workspace') setActiveTab('workspace');
    else if (domain === 'architecture') setActiveTab('studio');
    else if (domain === 'code') setActiveTab('quality');
    else if (domain === 'findings') setActiveTab('findings');
    else if (domain === 'changes') setActiveTab('live');
    else if (domain === 'agent') setActiveTab('agent');
    else if (domain === 'reports') setActiveTab('reportcenter');
  };

  // Live Architecture Engine state (opt-in only; never auto-starts)
  const [liveSession, setLiveSession] = useState<LiveSessionInfo | null>(null);
  const [liveConnectionState, setLiveConnectionState] = useState<SseConnectionState>('disconnected');
  const [liveHistory, setLiveHistory] = useState<LiveHistoryEntry[]>([]);
  const [liveAlerts, setLiveAlerts] = useState<LiveAlert[]>([]);
  const [liveBusyAction, setLiveBusyAction] = useState<string | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [liveChangedNodeIds, setLiveChangedNodeIds] = useState<Set<string>>(() => new Set());
  const [liveChangedEdgeKeys, setLiveChangedEdgeKeys] = useState<Set<string>>(() => new Set());
  const [removedSelectionNotice, setRemovedSelectionNotice] = useState<string | null>(null);
  const [livePoliteAnnouncement, setLivePoliteAnnouncement] = useState<string>('');

  const eventSourceRef = useRef<EventSource | null>(null);
  const streamGuardRef = useRef<StreamSequenceGuardState | null>(null);
  const lastEventIdRef = useRef<string | null>(null);
  const resyncTimerRef = useRef<number | null>(null);
  const highlightClearTimerRef = useRef<number | null>(null);
  const announceTimerRef = useRef<number | null>(null);
  const [selectedFileId, setSelectedFileId] = useState<string | null>(null);
  const [layoutMode, setLayoutMode] = useState(() => readPreference<LayoutMode>('layout', 'layered', (v): v is LayoutMode => v === 'layered' || v === 'cluster' || v === 'radial'));
  const [densityMode, setDensityMode] = useState(() => readPreference<GraphDensityMode>('density', 'balanced', (v): v is GraphDensityMode => v === 'compact' || v === 'balanced' || v === 'spacious'));
  const [groupingMode, setGroupingMode] = useState(() => readPreference<GraphGroupingMode>('grouping', 'files', (v): v is GraphGroupingMode => v === 'files' || v === 'directories'));
  useEffect(() => { savePreference('layout', layoutMode); }, [layoutMode]);
  useEffect(() => { savePreference('density', densityMode); }, [densityMode]);
  useEffect(() => { savePreference('grouping', groupingMode); }, [groupingMode]);

  const [explorerWidth, setExplorerWidth] = useState(() => readPreference('explorerWidth', 260, (v): v is number => typeof v === 'number' && v >= 220 && v <= 400));
  const [inspectorWidth, setInspectorWidth] = useState(() => readPreference('inspectorWidth', 320, (v): v is number => typeof v === 'number' && v >= 260 && v <= 460));
  const [showExplorer, setShowExplorer] = useState(true);
  const [showInspector, setShowInspector] = useState(true);
  const [focusMode, setFocusMode] = useState(false);
  const [mobileView, setMobileView] = useState<'files' | 'canvas' | 'inspector'>('canvas');
  useEffect(() => { savePreference('explorerWidth', explorerWidth); }, [explorerWidth]);
  useEffect(() => { savePreference('inspectorWidth', inspectorWidth); }, [inspectorWidth]);
  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLElement && (event.target.closest('input,textarea,select,[contenteditable=true],dialog[open]'))) return;
      if (event.key === 'Escape') setFocusMode(false);
      if (event.altKey && event.key.toLowerCase() === 'f') { event.preventDefault(); setFocusMode(v => !v); setMobileView('canvas'); }
      if (event.altKey && event.key.toLowerCase() === 'i') { event.preventDefault(); setShowInspector(v => !v); }
      if (event.altKey && event.key.toLowerCase() === 'm') {
        event.preventDefault();
        setWorkstationMode(v => (v === 'simple' ? 'advanced' : 'simple'));
      }
      if (event.key === '/') { event.preventDefault(); setShowExplorer(true); setMobileView('files'); requestAnimationFrame(() => document.getElementById('explorer-search-input')?.focus()); }
    };
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);
  const selectFile = (id: string) => { setSelectedFileId(id); setMobileView('inspector'); setShowInspector(true); };

  // Explorer & Graph Filters
  const [searchQuery, setSearchQuery] = useState('');
  const deferredSearchQuery = useDeferredValue(searchQuery);
  const [languageFilter, setLanguageFilter] = useState('ALL');
  const [supportFilter, setSupportFilter] = useState('ALL');
  const [cyclesOnly, setCyclesOnly] = useState(false);
  const [hubsOnly, setHubsOnly] = useState(false);
  const [orphansOnly, setOrphansOnly] = useState(false);
  const [focusNeighborhood, setFocusNeighborhood] = useState(false);
  const [highlightCycles, setHighlightCycles] = useState(true);

  const pollTimerRef = useRef<number | null>(null);
  const pollInFlightRef = useRef<boolean>(false);
  const scanSessionIdRef = useRef<number>(0);

  // Global keyboard shortcut Ctrl+K / Cmd+K for Command Palette
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        // Prevent opening palette if another modal dialog is already open (e.g. folder browser, evidence inspector)
        if (typeof document !== 'undefined') {
          const activeOtherDialog = document.querySelector<HTMLDialogElement>(
            'dialog[open]:not([data-testid="command-palette-dialog"])'
          );
          if (activeOtherDialog) {
            return;
          }
        }
        e.preventDefault();
        setCommandPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  // Fetch backend health metadata on mount (does NOT auto-scan any files; never overrides user-edited input)
  useEffect(() => {
    let mounted = true;
    fetchBackendHealth()
      .then((info) => {
        if (!mounted) return;
        setDefaultWorkspacePath(info.default_workspace);
        setTargetInput((prev) => (userEditedTargetRef.current || prev ? prev : info.default_workspace));
      })
      .catch((err) => {
        if (!mounted) return;
        console.warn('Backend /api/health unavailable on mount:', err);
      });
    return () => {
      mounted = false;
    };
  }, []);

  // Clean up any polling timer or live SSE stream on unmount
  useEffect(() => {
    return () => {
      if (pollTimerRef.current !== null) {
        window.clearTimeout(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      if (resyncTimerRef.current !== null) {
        window.clearTimeout(resyncTimerRef.current);
        resyncTimerRef.current = null;
      }
      if (highlightClearTimerRef.current !== null) {
        window.clearTimeout(highlightClearTimerRef.current);
        highlightClearTimerRef.current = null;
      }
      if (announceTimerRef.current !== null) {
        window.clearTimeout(announceTimerRef.current);
        announceTimerRef.current = null;
      }
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
    };
  }, []);

  const queuePoliteAnnouncement = useCallback((message: string) => {
    if (announceTimerRef.current !== null) {
      window.clearTimeout(announceTimerRef.current);
    }
    announceTimerRef.current = window.setTimeout(() => {
      setLivePoliteAnnouncement(message);
    }, 350);
  }, []);

  const applyVerifiedLiveSnapshot = useCallback(
    (nextAnalysis: AnalysisResult) => {
      setResult(nextAnalysis);
      setSelectedFileId((prevSelected) => {
        if (!prevSelected) return nextAnalysis.files[0]?.id ?? null;
        const stillExists = nextAnalysis.files.some((f) => f.id === prevSelected);
        if (stillExists) {
          setRemovedSelectionNotice(null);
          return prevSelected;
        }
        setRemovedSelectionNotice(prevSelected);
        return null;
      });
    },
    []
  );

  const resyncAuthoritativeLiveState = useCallback(
    async (sessionId: string) => {
      try {
        const [info, histResp, alertsResp] = await Promise.all([
          fetchLiveSession(sessionId),
          fetchLiveHistory(sessionId, 50),
          fetchLiveAlerts(sessionId),
        ]);
        setLiveSession(info);
        setLiveHistory(histResp.entries);
        setLiveAlerts(alertsResp.alerts);
        if (info.last_analysis_id) {
          try {
            const snapResp = await fetchLiveSessionSnapshot(sessionId);
            applyVerifiedLiveSnapshot(snapResp.analysis);
          } catch {
            // Snapshot may still be initializing
          }
        }
      } catch (err: unknown) {
        setLiveError(err instanceof Error ? err.message : 'Failed to synchronize live session state.');
      }
    },
    [applyVerifiedLiveSnapshot]
  );

  const scheduleLiveResync = useCallback(
    (sessionId: string) => {
      if (resyncTimerRef.current !== null) {
        window.clearTimeout(resyncTimerRef.current);
      }
      resyncTimerRef.current = window.setTimeout(() => {
        resyncTimerRef.current = null;
        void resyncAuthoritativeLiveState(sessionId);
      }, 120);
    },
    [resyncAuthoritativeLiveState]
  );

  const connectLiveEventStream = useCallback(
    (sessionId: string, sessionGeneration: number) => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      if (typeof EventSource === 'undefined') {
        setLiveConnectionState('disconnected');
        return;
      }

      streamGuardRef.current = createStreamSequenceGuard(sessionId, sessionGeneration);
      setLiveConnectionState('connecting');

      const es = new EventSource(getLiveEventsUrl(sessionId, lastEventIdRef.current));
      eventSourceRef.current = es;

      es.onopen = () => {
        setLiveConnectionState('connected');
        setLiveError(null);
      };

      es.onerror = () => {
        if (es.readyState === EventSource.CLOSED) {
          setLiveConnectionState('disconnected');
        } else {
          setLiveConnectionState('reconnecting');
        }
      };

      const onTypedEvent = (rawEvent: MessageEvent) => {
        try {
          const envelope = JSON.parse(String(rawEvent.data)) as LiveEventEnvelope;
          const guard =
            streamGuardRef.current ??
            createStreamSequenceGuard(envelope.session_id, envelope.session_generation);
          const verdict = evaluateIncomingLiveEvent(guard, envelope);
          if (!verdict.accepted) {
            return;
          }
          streamGuardRef.current = verdict.nextGuard;
          lastEventIdRef.current = envelope.event_id;

          if (envelope.event_type === 'stream_reset') {
            scheduleLiveResync(sessionId);
            return;
          }

          if (envelope.event_type === 'alert_created' || envelope.event_type === 'alert_resolved') {
            const alertObj = envelope.payload as unknown as LiveAlert;
            if (alertObj && alertObj.alert_id) {
              setLiveAlerts((prev) => upsertLiveAlert(prev, alertObj));
              if (envelope.event_type === 'alert_created') {
                queuePoliteAnnouncement(`New live alert: ${alertObj.title}`);
              } else {
                queuePoliteAnnouncement(`Live alert resolved: ${alertObj.title}`);
              }
            }
            return;
          }

          if (envelope.event_type === 'architecture_delta') {
            const deltaObj = envelope.payload as unknown as LiveArchitectureDelta;
            if (deltaObj) {
              const changedNodes = new Set<string>([
                ...(deltaObj.added_modules ?? []),
                ...(deltaObj.renamed_modules ?? []).map((r) => r.new_path),
                ...(deltaObj.added_edges ?? []).map((e) => e.source),
                ...(deltaObj.added_edges ?? []).map((e) => e.target),
                ...(deltaObj.coupling_deltas ?? []).map((c) => c.file_id),
              ]);
              const changedEdges = new Set<string>([
                ...(deltaObj.added_edges ?? []).map((e) => `${e.source}->${e.target}`),
                ...(deltaObj.changed_edges ?? []).map((e) => `${e.source}->${e.target}`),
              ]);
              setLiveChangedNodeIds(changedNodes);
              setLiveChangedEdgeKeys(changedEdges);
              if (highlightClearTimerRef.current !== null) {
                window.clearTimeout(highlightClearTimerRef.current);
              }
              highlightClearTimerRef.current = window.setTimeout(() => {
                setLiveChangedNodeIds(new Set());
                setLiveChangedEdgeKeys(new Set());
              }, 3500);
            }
            return;
          }

          if (envelope.event_type === 'snapshot_published') {
            scheduleLiveResync(sessionId);
            queuePoliteAnnouncement(
              envelope.payload.has_architectural_changes
                ? 'Live architecture snapshot updated with structural changes.'
                : 'Live architecture snapshot verified current.'
            );
            return;
          }

          if (
            envelope.event_type === 'session_state_changed' ||
            envelope.event_type === 'freshness_changed' ||
            envelope.event_type === 'reconciliation_required' ||
            envelope.event_type === 'analysis_completed' ||
            envelope.event_type === 'analysis_failed'
          ) {
            scheduleLiveResync(sessionId);
            return;
          }

          if (envelope.event_type === 'session_stopped') {
            es.close();
            if (eventSourceRef.current === es) {
              eventSourceRef.current = null;
            }
            setLiveConnectionState('disconnected');
            scheduleLiveResync(sessionId);
          }
        } catch {
          // Ignore malformed event payloads safely
        }
      };

      for (const evType of ALL_LIVE_EVENT_TYPES) {
        es.addEventListener(evType, onTypedEvent as EventListener);
      }
    },
    [queuePoliteAnnouncement, scheduleLiveResync]
  );

  const handleStartLiveWatch = async (forcePolling: boolean = false) => {
    const activeTarget = targetInput.trim() || defaultWorkspacePath;
    if (!activeTarget || sourceType !== 'local' || activeTarget === 'demo') {
      setLiveError(t('live.localOnlyNotice'));
      return;
    }
    setLiveBusyAction('start');
    setLiveError(null);
    lastEventIdRef.current = null;
    try {
      const info = await createLiveSession({
        target: activeTarget,
        limits,
        live_limits: { workers },
        force_polling: forcePolling,
        use_cache: useCache,
        persist_history: true,
      });
      setLiveSession(info);
      connectLiveEventStream(info.session_id, info.session_generation);
      scheduleLiveResync(info.session_id);
    } catch (err: unknown) {
      setLiveError(err instanceof Error ? err.message : 'Failed to start live architecture watch.');
    } finally {
      setLiveBusyAction(null);
    }
  };

  const handlePauseLiveWatch = async () => {
    if (!liveSession) return;
    setLiveBusyAction('pause');
    setLiveError(null);
    try {
      const info = await pauseLiveSession(liveSession.session_id);
      setLiveSession(info);
      scheduleLiveResync(info.session_id);
    } catch (err: unknown) {
      setLiveError(err instanceof Error ? err.message : 'Failed to pause live session.');
    } finally {
      setLiveBusyAction(null);
    }
  };

  const handleResumeLiveWatch = async () => {
    if (!liveSession) return;
    setLiveBusyAction('resume');
    setLiveError(null);
    try {
      const info = await resumeLiveSession(liveSession.session_id);
      setLiveSession(info);
      scheduleLiveResync(info.session_id);
    } catch (err: unknown) {
      setLiveError(err instanceof Error ? err.message : 'Failed to resume live session.');
    } finally {
      setLiveBusyAction(null);
    }
  };

  const handleReconcileLiveWatch = async () => {
    if (!liveSession) return;
    setLiveBusyAction('reconcile');
    setLiveError(null);
    try {
      const info = await reconcileLiveSession(liveSession.session_id);
      setLiveSession(info);
      scheduleLiveResync(info.session_id);
    } catch (err: unknown) {
      setLiveError(err instanceof Error ? err.message : 'Failed to trigger reconciliation.');
    } finally {
      setLiveBusyAction(null);
    }
  };

  const handleStopLiveWatch = async () => {
    if (!liveSession) return;
    setLiveBusyAction('stop');
    setLiveError(null);
    try {
      const info = await stopLiveSession(liveSession.session_id);
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      setLiveConnectionState('disconnected');
      setLiveSession(info);
    } catch (err: unknown) {
      setLiveError(err instanceof Error ? err.message : 'Failed to stop live session.');
    } finally {
      setLiveBusyAction(null);
    }
  };

  const handleClearLiveHistory = async () => {
    if (!liveSession) return;
    try {
      await clearLiveHistory(liveSession.session_id);
      setLiveHistory([]);
    } catch (err: unknown) {
      setLiveError(err instanceof Error ? err.message : 'Failed to clear live history.');
    }
  };

  const handleAcknowledgeLiveAlert = async (alertId: string) => {
    if (!liveSession) return;
    try {
      const updated = await acknowledgeLiveAlert(liveSession.session_id, alertId);
      setLiveAlerts((prev) => upsertLiveAlert(prev, updated));
    } catch (err: unknown) {
      setLiveError(err instanceof Error ? err.message : 'Failed to acknowledge alert.');
    }
  };

  const handleCancelJob = async () => {
    scanSessionIdRef.current += 1;
    pollInFlightRef.current = false;
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }

    if (!activeJob) return;
    try {
      await cancelScanJob(activeJob.job_id);
    } catch (err) {
      console.warn('Failed to request scan cancellation:', err);
    } finally {
      setActiveJob(null);
    }
  };

  const handleTriggerScan = async (
    overrideSource?: SourceType,
    overrideTarget?: string
  ) => {
    const activeSource = overrideSource ?? sourceType;
    const activeTarget = (overrideTarget ?? targetInput).trim();

    if (!activeTarget) {
      setErrorBanner({
        code: 'EMPTY_TARGET',
        message: 'Please enter a valid local directory path or HTTPS GitHub repository URL.',
      });
      return;
    }

    setErrorBanner(null);
    setScanningTargetLabel(activeTarget);

    scanSessionIdRef.current += 1;
    const currentSessionId = scanSessionIdRef.current;
    pollInFlightRef.current = false;
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }

    try {
      const job = await startAsyncScanJob({
        source_type: activeSource,
        target: activeTarget,
        branch: activeSource === 'github' && branchInput.trim() ? branchInput.trim() : undefined,
        limits,
        analysis_mode: analysisMode,
        use_cache: useCache,
        workers,
      });

      setActiveJob(job);

      if (job.status === 'completed') {
        const fullResult = await fetchJobResultWithRetry(job.job_id);
        setResult(fullResult);
        setActiveTab('studio');
        setActiveJob(null);
        setSelectedFileId(fullResult.files[0]?.id ?? null);
        return;
      }

      const schedulePoll = (jobId: string, delayMs: number) => {
        if (scanSessionIdRef.current !== currentSessionId) return;
        pollTimerRef.current = window.setTimeout(async () => {
          if (scanSessionIdRef.current !== currentSessionId) return;
          if (pollInFlightRef.current) {
            schedulePoll(jobId, 400);
            return;
          }

          pollInFlightRef.current = true;
          try {
            const status = await fetchJobProgress(jobId);
            if (scanSessionIdRef.current !== currentSessionId) return;

            setActiveJob(status);

            if (status.status === 'completed') {
              pollInFlightRef.current = false;
              const fullResult = await fetchJobResultWithRetry(jobId);
              setResult(fullResult);
              setActiveTab('studio');
              setSelectedFileId(fullResult.files[0]?.id ?? null);
              setActiveJob(null);
              return;
            }

            if (status.status === 'failed') {
              pollInFlightRef.current = false;
              setErrorBanner({
                code: status.error_code ?? 'SCAN_FAILED',
                message: status.error_message ?? 'Scan failed without a detailed error message.',
              });
              setActiveJob(null);
              return;
            }

            if (status.status === 'cancelled') {
              pollInFlightRef.current = false;
              setActiveJob(null);
              return;
            }

            pollInFlightRef.current = false;
            schedulePoll(jobId, 500);
          } catch (pollErr: unknown) {
            pollInFlightRef.current = false;
            if (scanSessionIdRef.current !== currentSessionId) return;

            const isConflict409 =
              pollErr instanceof Error && pollErr.message.includes('409');
            if (isConflict409) {
              schedulePoll(jobId, 1000);
              return;
            }

            setErrorBanner({
              code: 'NETWORK_ERROR',
              message:
                pollErr instanceof Error
                  ? pollErr.message
                  : 'Failed to poll scan job status from backend.',
            });
            setActiveJob(null);
          }
        }, delayMs);
      };

      schedulePoll(job.job_id, 300);
    } catch (err: unknown) {
      if (scanSessionIdRef.current !== currentSessionId) return;
      setErrorBanner({
        code: err instanceof ApiError ? err.code : 'SCAN_INIT_FAILED',
        message: err instanceof Error ? err.message : 'Failed to start scan job.',
      });
      setActiveJob(null);
    }
  };

  const handleResetFilters = () => {
    setSearchQuery('');
    setLanguageFilter('ALL');
    setSupportFilter('ALL');
    setCyclesOnly(false);
    setHubsOnly(false);
    setOrphansOnly(false);
    setFocusNeighborhood(false);
  };

  const handleSelectFileFromReport = (fileId: string) => {
    setSelectedFileId(fileId);
    setActiveTab('studio');
    setMobileView('inspector');
    setShowInspector(true);
  };

  const handleToggleThemeFromPalette = () => {
    const themeBtn = document.querySelector<HTMLButtonElement>('[data-testid="theme-toggle-btn"]');
    themeBtn?.click();
  };

  const { filteredFiles, filteredEdges, neighborIds } = useMemo(() => {
    if (!result) {
      return {
        filteredFiles: [] as FileNode[],
        filteredEdges: [] as DependencyEdge[],
        neighborIds: new Set<string>(),
      };
    }
    return filterFiles(result.files, result.edges, {
      searchQuery: deferredSearchQuery,
      languageFilter,
      supportFilter,
      cyclesOnly,
      hubsOnly,
      orphansOnly,
      focusSelectedNeighborhood: focusNeighborhood,
      selectedFileId,
      highlightCycles,
    });
  }, [
    result,
    deferredSearchQuery,
    languageFilter,
    supportFilter,
    cyclesOnly,
    hubsOnly,
    orphansOnly,
    focusNeighborhood,
    selectedFileId,
    highlightCycles,
  ]);

  const selectedFile = useMemo(() => {
    if (!result || !selectedFileId) return null;
    return result.files.find((f) => f.id === selectedFileId) ?? null;
  }, [result, selectedFileId]);

  return (
    <div className="app-shell flex flex-col bg-canvas text-ink font-sans selection:bg-accent/20">
      <a
        href="#main-workspace"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-1.5 focus:bg-accent focus:text-white focus:rounded focus:outline-none"
      >
        Skip to main content
      </a>

      {/* Workstation Header Bar */}
      <HeaderBar
        sourceType={sourceType}
        onSourceTypeChange={setSourceType}
        targetInput={targetInput}
        onTargetInputChange={handleTargetInputChange}
        branchInput={branchInput}
        onBranchInputChange={setBranchInput}
        limits={limits}
        onLimitsChange={setLimits}
        analysisMode={analysisMode}
        onAnalysisModeChange={setAnalysisMode}
        useCache={useCache}
        onUseCacheChange={setUseCache}
        workers={workers}
        onWorkersChange={setWorkers}
        onTriggerScan={handleTriggerScan}
        onOpenFolderBrowser={() => setFolderDialogOpen(true)}
        activeJob={activeJob}
        onCancelJob={handleCancelJob}
        result={result}
        activeTab={activeTab}
        onTabChange={setActiveTab}
        defaultWorkspacePath={defaultWorkspacePath}
        onOpenCommandPalette={() => setCommandPaletteOpen(true)}
        workstationMode={workstationMode}
        onWorkstationModeChange={setWorkstationMode}
        onOpenTour={() => setTourOpen(true)}
        liveSession={liveSession}
        liveConnectionState={liveConnectionState}
      />

      {/* Centralized debounced polite live-region announcer (prevents screen-reader spam) */}
      <div className="visually-hidden" role="status" aria-live="polite" aria-atomic="true">
        {livePoliteAnnouncement}
      </div>

      {removedSelectionNotice && (
        <div
          role="status"
          data-testid="removed-selection-notice"
          className="bg-warning/10 border-b border-warning/40 px-4 py-1.5 flex items-center justify-between gap-2 text-xs text-warning"
        >
          <span>{t('live.selectedNodeRemoved', { fileId: removedSelectionNotice })}</span>
          <button
            type="button"
            onClick={() => setRemovedSelectionNotice(null)}
            className="px-2 py-0.5 rounded bg-canvas border border-line text-[11px] text-ink cursor-pointer"
          >
            {t('common.dismiss')}
          </button>
        </div>
      )}

      {errorBanner && (
        <div
          role="alert"
          data-testid="error-alert-banner"
          className="bg-danger/10 border-b border-danger/70 px-4 py-2 flex items-center justify-between gap-3 text-xs text-danger"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-danger shrink-0" aria-hidden="true" />
            <span>
              <strong className="font-mono">[{errorBanner.code}]</strong>{' '}
              {t(`errors.${errorBanner.code}`, errorBanner.message)}
            </span>
          </div>
          <button
            type="button"
            onClick={() => setErrorBanner(null)}
            className="px-2 py-0.5 rounded bg-danger-solid hover:bg-danger-solid text-white text-[11px] cursor-pointer"
          >
            {t('common.dismiss')}
          </button>
        </div>
      )}

      {activeJob && result && (
        <div
          role="status"
          data-testid="previous-analysis-banner"
          className="bg-warning/10 border-b border-warning/60 px-4 py-1.5 flex items-center justify-between gap-3 text-xs text-warning"
        >
          <div>
            <strong className="tracking-wide font-bold text-warning mr-2">
              {t('common.previousAnalysis')} ({result.repo_name})
            </strong>
            <span>
              {t('header.viewingPreviousSnapshot')}{' '}
              <code className="font-mono text-warning">{scanningTargetLabel}</code> &mdash;{' '}
              {activeJob.phase_message} ({activeJob.progress_percent.toFixed(0)}%)
              {(activeJob.reused_files || activeJob.reparsed_files) ? (
                <span className="ml-2 font-mono text-[11px]">
                  [{t('performance.reusedShort', { reused: activeJob.reused_files ?? 0, reparsed: activeJob.reparsed_files ?? 0 })}]
                </span>
              ) : null}
            </span>
          </div>
          <span className="text-[11px] font-mono text-warning shrink-0">
            {t('header.updatingAutomatically')}
          </span>
        </div>
      )}

      {result && (
        <SummaryStrip
          result={result}
          cyclesOnly={cyclesOnly}
          onToggleCyclesOnly={() => {
            setCyclesOnly((prev) => !prev);
            setActiveTab('studio');
          }}
          onOpenReportTab={() => setActiveTab('report')}
          isPreviousAnalysis={activeJob !== null}
          workstationMode={workstationMode}
        />
      )}

      <div className="flex-1 flex flex-row overflow-hidden min-h-0">
        {result && (
          <WorkstationActivityRail
            activeDomain={activeDomain}
            onSelectDomain={handleSelectDomain}
            findingsCount={result.health_report?.findings?.length ?? 0}
          />
        )}
        <main id="main-workspace" tabIndex={-1} className="flex-1 flex flex-col overflow-hidden min-w-0">
        {activeTab === 'live' ? (
          <LiveWorkstationView
            sourceType={sourceType}
            targetPath={targetInput || defaultWorkspacePath}
            session={liveSession}
            connectionState={liveConnectionState}
            history={liveHistory}
            alerts={liveAlerts}
            busyAction={liveBusyAction}
            liveError={liveError}
            workstationMode={workstationMode}
            onStartWatch={(fp) => void handleStartLiveWatch(fp)}
            onPauseWatch={() => void handlePauseLiveWatch()}
            onResumeWatch={() => void handleResumeLiveWatch()}
            onReconcileNow={() => void handleReconcileLiveWatch()}
            onStopWatch={() => void handleStopLiveWatch()}
            onClearHistory={() => void handleClearLiveHistory()}
            onAcknowledgeAlert={(id) => void handleAcknowledgeLiveAlert(id)}
            onInspectModuleInStudio={handleSelectFileFromReport}
          />
        ) : !result ? (
          <Launchpad
            workspace={defaultWorkspacePath}
            scanning={activeJob !== null}
            onWorkspace={() => {
              setSourceType('local');
              setTargetInput(defaultWorkspacePath);
              void handleTriggerScan('local', defaultWorkspacePath);
            }}
            onBrowse={() => setFolderDialogOpen(true)}
            onGithub={() => {
              setSourceType('github');
              setTargetInput('https://github.com/');
              document.getElementById('repo-target-input')?.focus();
            }}
            onDemo={() => {
              setSourceType('demo');
              setTargetInput('demo');
              void handleTriggerScan('demo', 'demo');
            }}
          />
        ) : activeTab === 'studio' ? (
          <>
            <div className="workspace-controls" role="toolbar" aria-label="Workspace panels">
              <span className="text-muted text-xs mr-auto hidden sm:block">
                Architecture / {groupingMode === 'files' ? t('workspace.modulesLabel') : t('workspace.packagesLabel')}
              </span>
              {(['files', 'canvas', 'inspector'] as const).map((view) => (
                <button
                  key={view}
                  className="mobile-view"
                  aria-pressed={mobileView === view}
                  onClick={() => setMobileView(view)}
                >
                  {view === 'files'
                    ? t('workspace.filesView')
                    : view === 'canvas'
                    ? t('workspace.canvasView')
                    : t('workspace.inspectorView')}
                </button>
              ))}
              <button
                className="desktop-panel-toggle"
                aria-pressed={showExplorer && !focusMode}
                onClick={() => {
                  setFocusMode(false);
                  setShowExplorer((v) => !v);
                }}
              >
                {t('workspace.explorerToggle')}
              </button>
              <button
                className="desktop-panel-toggle"
                aria-pressed={showInspector && !focusMode}
                title="Toggle inspector (Alt+I)"
                onClick={() => {
                  setFocusMode(false);
                  setShowInspector((v) => !v);
                }}
              >
                {t('workspace.inspectorToggle')}
              </button>
              <button
                aria-pressed={focusMode}
                title="Focus canvas (Alt+F), Escape to exit"
                onClick={() => {
                  setFocusMode((v) => !v);
                  setMobileView('canvas');
                }}
              >
                {focusMode ? t('workspace.exitFocus') : t('workspace.focusCanvas')}
              </button>
            </div>

            <div
              className="workspace-panels"
              data-mobile={mobileView}
              data-explorer={showExplorer && !focusMode}
              data-inspector={showInspector && !focusMode}
              style={
                {
                  '--explorer-width': `${explorerWidth}px`,
                  '--inspector-width': `${inspectorWidth}px`,
                } as React.CSSProperties
              }
            >
              <ExplorerSidebar
                allFiles={result.files}
                filteredFiles={filteredFiles}
                selectedFileId={selectedFileId}
                onSelectFile={selectFile}
                searchQuery={searchQuery}
                onSearchChange={setSearchQuery}
                languageFilter={languageFilter}
                onLanguageFilterChange={setLanguageFilter}
                supportFilter={supportFilter}
                onSupportFilterChange={setSupportFilter}
                cyclesOnly={cyclesOnly}
                onCyclesOnlyChange={setCyclesOnly}
                hubsOnly={hubsOnly}
                onHubsOnlyChange={setHubsOnly}
                orphansOnly={orphansOnly}
                onOrphansOnlyChange={setOrphansOnly}
                onResetFilters={handleResetFilters}
              />

              {showExplorer && !focusMode && (
                <PanelResizer
                  label={t('workspace.resizeExplorer')}
                  value={explorerWidth}
                  min={220}
                  max={400}
                  onChange={setExplorerWidth}
                />
              )}

              <Suspense
                fallback={
                  <div className="graph-workspace grid place-content-center text-xs text-muted" role="status">
                    {t('graph.loading')}
                  </div>
                }
              >
                <DependencyGraph
                  files={filteredFiles}
                  edges={filteredEdges}
                  selectedFileId={selectedFileId}
                  neighborIds={neighborIds}
                  onSelectFile={selectFile}
                  layoutMode={layoutMode}
                  onLayoutModeChange={setLayoutMode}
                  densityMode={densityMode}
                  onDensityModeChange={setDensityMode}
                  groupingMode={groupingMode}
                  onGroupingModeChange={setGroupingMode}
                  focusNeighborhood={focusNeighborhood}
                  onToggleFocusNeighborhood={() => setFocusNeighborhood((prev) => !prev)}
                  highlightCycles={highlightCycles}
                  onToggleHighlightCycles={() => setHighlightCycles((prev) => !prev)}
                  workstationMode={workstationMode}
                  isLiveActive={Boolean(liveSession && liveSession.state !== 'STOPPED')}
                  liveChangedNodeIds={liveChangedNodeIds}
                  liveChangedEdgeKeys={liveChangedEdgeKeys}
                />
              </Suspense>

              {showInspector && !focusMode && (
                <PanelResizer
                  label={t('workspace.resizeInspector')}
                  value={inspectorWidth}
                  min={260}
                  max={460}
                  reverse
                  onChange={setInspectorWidth}
                />
              )}

              <InspectorPanel
                key={selectedFileId}
                packageFiles={
                  groupingMode === 'directories' && selectedFile
                    ? result.files.filter((file) => file.directory === selectedFile.directory)
                    : undefined
                }
                onExpandPackage={() => setGroupingMode('files')}
                selectedFile={selectedFile}
                allCycles={result.cycles}
                allFindings={result.health_report.findings}
                onSelectFile={selectFile}
                workstationMode={workstationMode}
                onOpenAdvisor={() => setActiveTab('advisor')}
              />
            </div>
          </>
        ) : activeTab === 'intelligence' ? (
          <IntelligenceWorkstation
            result={result}
            onSelectFileInStudio={handleSelectFileFromReport}
            workstationMode={workstationMode}
          />
        ) : activeTab === 'report' ? (
          <Suspense fallback={<p role="status" className="p-6 text-xs text-muted">{t('report.loading')}</p>}>
            <HealthReportView
              result={result}
              onSelectFileInStudio={handleSelectFileFromReport}
              workstationMode={workstationMode}
            />
          </Suspense>
        ) : activeTab === 'guardian' ? (
          <GuardianOverview
            result={result}
            defaultWorkspacePath={defaultWorkspacePath}
            workstationMode={workstationMode}
          />
        ) : activeTab === 'contract' ? (
          <ContractInspector
            result={result}
            defaultWorkspacePath={defaultWorkspacePath}
            workstationMode={workstationMode}
          />
        ) : activeTab === 'passport' ? (
          <PassportViewer
            result={result}
            defaultWorkspacePath={defaultWorkspacePath}
            workstationMode={workstationMode}
          />
        ) : activeTab === 'quality' ? (
          <CodeQualityWorkstationView
            analysisId={result?.analysis_id ?? null}
            workstationMode={workstationMode}
            qualityFreshness={liveSession?.quality_freshness ?? null}
            onInspectFileInGraph={handleSelectFileFromReport}
          />
        ) : activeTab === 'agent' ? (
          <AgentIntelligenceWorkstationView
            analysisId={result.analysis_id}
            repoName={result.repo_name}
            workstationMode={workstationMode}
            onInspectModuleInStudio={handleSelectFileFromReport}
          />
        ) : activeTab === 'workspace' ? (
          <WorkspaceIntelligenceView />
        ) : activeTab === 'findings' ? (
          <UnifiedFindingsView
            result={result}
            onInspectFile={handleSelectFileFromReport}
          />
        ) : activeTab === 'reportcenter' ? (
          <ReportCenterView
            result={result}
            onOpenPassport={() => setActiveTab('passport')}
            onOpenHealthReport={() => setActiveTab('report')}
          />
        ) : activeTab === 'advisor' ? (
          <RefactoringAdvisorView
            result={result}
            workstationMode={workstationMode}
            onSelectFileInStudio={handleSelectFileFromReport}
            onNavigateTab={(tab) =>
              setActiveTab(
                tab as
                  | 'studio'
                  | 'intelligence'
                  | 'report'
                  | 'guardian'
                  | 'contract'
                  | 'passport'
                  | 'history'
                  | 'advisor'
              )
            }
          />
        ) : (
          <TimeMachineWorkstation
            result={result}
            workstationMode={workstationMode}
            onSelectFileInStudio={handleSelectFileFromReport}
          />
        )}
        </main>
      </div>

      <WorkstationStatusBar
        repoName={result?.repo_name ?? null}
        totalFiles={result?.total_files ?? 0}
        liveStatus={liveSession ? liveSession.state.toUpperCase() : 'IDLE'}
        workstationMode={workstationMode}
        highContrast={highContrast}
        onToggleMode={() => setWorkstationMode((v) => (v === 'simple' ? 'advanced' : 'simple'))}
        onToggleHighContrast={() => setHighContrast((v) => !v)}
        onResetLayout={() => {
          setExplorerWidth(260);
          setInspectorWidth(340);
          setShowExplorer(true);
          setShowInspector(true);
          setFocusMode(false);
        }}
      />

      {/* Modals & Dialogs */}
      <FolderBrowserDialog
        isOpen={folderDialogOpen}
        initialPath={
          targetInput.startsWith('https://') || targetInput === 'demo'
            ? defaultWorkspacePath
            : targetInput
        }
        onClose={() => setFolderDialogOpen(false)}
        onSelectFolder={(chosenPath) => {
          setSourceType('local');
          setTargetInput(chosenPath);
        }}
      />

      <CommandPaletteDialog
        isOpen={commandPaletteOpen}
        onClose={() => setCommandPaletteOpen(false)}
        files={result ? result.files : []}
        onSelectFile={selectFile}
        onSwitchTab={setActiveTab}
        onToggleTheme={handleToggleThemeFromPalette}
        onChangeLayout={setLayoutMode}
        onChangeGrouping={setGroupingMode}
        onChangeDensity={setDensityMode}
        onToggleCyclesOnly={() => setCyclesOnly((prev) => !prev)}
        onResetFilters={handleResetFilters}
        workstationMode={workstationMode}
        onToggleMode={() => setWorkstationMode((v) => (v === 'simple' ? 'advanced' : 'simple'))}
        onToggleLanguage={() => {
          const next = i18n.language.startsWith('tr') ? 'en' : 'tr';
          void i18n.changeLanguage(next);
          if (typeof document !== 'undefined') {
            document.documentElement.lang = next;
          }
          savePreference('locale', next);
        }}
        onOpenTour={() => setTourOpen(true)}
        onExportReport={
          result
            ? (fmt) => {
                window.open(getExportUrl(result.analysis_id, fmt), '_blank', 'noopener');
              }
            : undefined
        }
        onLoadDemo={() => {
          setSourceType('demo');
          setTargetInput('demo');
          void handleTriggerScan('demo', 'demo');
        }}
      />

      {/* Guided First-Run Tour */}
      <OnboardingTour
        isOpen={tourOpen}
        onClose={() => {
          setTourOpen(false);
          savePreference('onboardingDismissed', true);
        }}
        onTryDemo={() => {
          setSourceType('demo');
          setTargetInput('demo');
          void handleTriggerScan('demo', 'demo');
        }}
      />
    </div>
  );
};
