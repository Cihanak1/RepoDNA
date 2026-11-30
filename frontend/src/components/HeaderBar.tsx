import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  BookOpen,
  Command,
  Compass,
  Download,
  FileCode2,
  FolderOpen,
  GitBranch,
  Github,
  Globe,
  History,
  Layers,
  Moon,
  Play,
  Radio,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Sun,
  X,
} from 'lucide-react';
import { clearPerformanceCache, fetchCacheStats, getExportUrl } from '../api/client';
import type { LiveSessionInfo, SseConnectionState } from '../types/live';
import type {
  AnalysisMode,
  AnalysisResult,
  CacheStatsReport,
  ScanLimits,
  ScanProgress,
  SourceType,
} from '../types/repodna';
import { deriveCompactLiveBadge } from './LiveWorkstationView';
import { savePreference, type WorkstationMode } from '../utils/preferences';
import { APP_VERSION } from '../version';

interface HeaderBarProps {
  sourceType: SourceType;
  onSourceTypeChange: (st: SourceType) => void;
  targetInput: string;
  onTargetInputChange: (val: string) => void;
  branchInput: string;
  onBranchInputChange: (val: string) => void;
  limits: ScanLimits;
  onLimitsChange: (limits: ScanLimits) => void;
  analysisMode?: AnalysisMode;
  onAnalysisModeChange?: (mode: AnalysisMode) => void;
  useCache?: boolean;
  onUseCacheChange?: (enabled: boolean) => void;
  workers?: number | null;
  onWorkersChange?: (workers: number | null) => void;
  onTriggerScan: (overrideSource?: SourceType, overrideTarget?: string) => void;
  onOpenFolderBrowser: () => void;
  activeJob: ScanProgress | null;
  onCancelJob: () => void;
  result: AnalysisResult | null;
  activeTab:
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
    | 'advisor';
  onTabChange: (
    tab:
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
  ) => void;
  defaultWorkspacePath: string;
  onOpenCommandPalette: () => void;
  workstationMode?: WorkstationMode;
  onWorkstationModeChange?: (mode: WorkstationMode) => void;
  onOpenTour?: () => void;
  liveSession?: LiveSessionInfo | null;
  liveConnectionState?: SseConnectionState;
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  sourceType,
  onSourceTypeChange,
  targetInput,
  onTargetInputChange,
  branchInput,
  onBranchInputChange,
  limits,
  onLimitsChange,
  analysisMode = 'auto',
  onAnalysisModeChange,
  useCache = true,
  onUseCacheChange,
  workers = null,
  onWorkersChange,
  onTriggerScan,
  onOpenFolderBrowser,
  activeJob,
  onCancelJob,
  result,
  activeTab,
  onTabChange,
  defaultWorkspacePath,
  onOpenCommandPalette,
  workstationMode = 'simple',
  onWorkstationModeChange,
  onOpenTour,
  liveSession = null,
  liveConnectionState = 'disconnected',
}) => {
  const { t, i18n } = useTranslation();
  const limitsDialogRef = useRef<HTMLDialogElement | null>(null);
  const [sourceOpen, setSourceOpen] = useState(false);
  const [limitsOpen, setLimitsOpen] = useState(false);
  const [cacheStats, setCacheStats] = useState<CacheStatsReport | null>(null);
  const [cacheClearing, setCacheClearing] = useState(false);
  const [cacheMsg, setCacheMsg] = useState<string | null>(null);
  const [renderedScheme, setRenderedScheme] = useState<'light' | 'dark'>('dark');
  const [exportStatusMsg, setExportStatusMsg] = useState<string | null>(null);

  const isTr = Boolean(i18n?.language?.startsWith('tr'));
  const selectLanguage = (target: 'en' | 'tr') => {
    void i18n.changeLanguage(target);
    if (typeof document !== 'undefined') {
      document.documentElement.lang = target;
    }
    savePreference('locale', target);
  };

  const toggleMode = (mode: WorkstationMode) => {
    onWorkstationModeChange?.(mode);
    savePreference('mode', mode);
  };

  const handleExportClick = async (event: React.MouseEvent<HTMLAnchorElement>, fmt: 'json' | 'html') => {
    event.preventDefault();
    if (!result) return;
    setExportStatusMsg(`Preparing ${fmt.toUpperCase()} report…`);
    try {
      const response = await fetch(getExportUrl(result.analysis_id, fmt));
      if (!response.ok) throw new Error('Export failed');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `repodna-${result.repo_name}.${fmt}`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setExportStatusMsg(`Exported ${fmt.toUpperCase()} report — download started`);
    } catch {
      setExportStatusMsg('Export failed. Check the backend connection and try again.');
    }
  };

  // Synchronize theme toggle with <meta name="color-scheme"> and OS preference per modern-web-guidance
  useEffect(() => {
    const computeCurrentRendered = (): 'light' | 'dark' => {
      const explicit = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]')?.content;
      if (explicit === 'light' || explicit === 'dark') return explicit;
      try {
        const stored = localStorage.getItem('color-scheme');
        if (stored === 'light' || stored === 'dark') return stored;
      } catch {
        // ignore storage errors
      }
      if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
        return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
      }
      return 'dark';
    };

    const syncScheme = () => {
      const current = computeCurrentRendered();
      setRenderedScheme(current);
      if (current === 'dark') {
        document.documentElement.classList.add('dark');
        document.documentElement.setAttribute('data-theme', 'dark');
      } else {
        document.documentElement.classList.remove('dark');
        document.documentElement.setAttribute('data-theme', 'light');
      }
    };

    syncScheme();

    const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
    let observer: MutationObserver | null = null;
    if (meta && typeof MutationObserver !== 'undefined') {
      observer = new MutationObserver(syncScheme);
      observer.observe(meta, { attributes: true, attributeFilter: ['content'] });
    }

    window.addEventListener('storage', syncScheme);

    let mq: MediaQueryList | null = null;
    let onMqChange: (() => void) | null = null;
    if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
      mq = window.matchMedia('(prefers-color-scheme: dark)');
      onMqChange = () => {
        const explicit = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]')?.content;
        if (!explicit) {
          syncScheme();
        }
      };
      mq.addEventListener('change', onMqChange);
    }

    return () => {
      observer?.disconnect();
      window.removeEventListener('storage', syncScheme);
      if (mq && onMqChange) {
        mq.removeEventListener('change', onMqChange);
      }
    };
  }, []);

  const handleToggleTheme = () => {
    const nextScheme: 'light' | 'dark' = renderedScheme === 'dark' ? 'light' : 'dark';
    setRenderedScheme(nextScheme);

    let meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
    if (!meta) {
      meta = document.createElement('meta');
      meta.name = 'color-scheme';
      document.head.appendChild(meta);
    }
    meta.content = nextScheme;

    if (nextScheme === 'dark') {
      document.documentElement.classList.add('dark');
      document.documentElement.setAttribute('data-theme', 'dark');
    } else {
      document.documentElement.classList.remove('dark');
      document.documentElement.setAttribute('data-theme', 'light');
    }

    try {
      localStorage.setItem('color-scheme', nextScheme);
    } catch {
      // ignore storage errors
    }
  };

  useEffect(() => {
    const dialog = limitsDialogRef.current;
    if (!dialog) return;
    if (limitsOpen && !dialog.open) {
      dialog.showModal();
      setCacheMsg(null);
      fetchCacheStats()
        .then((stats) => setCacheStats(stats))
        .catch(() => setCacheStats(null));
    } else if (!limitsOpen && dialog.open) {
      dialog.close();
    }
  }, [limitsOpen]);

  const handleClearCache = async () => {
    setCacheClearing(true);
    setCacheMsg(null);
    try {
      const res = await clearPerformanceCache();
      setCacheMsg(t('performance.cacheCleared', { count: res.deleted_entries }));
      const refreshed = await fetchCacheStats();
      setCacheStats(refreshed);
    } catch {
      setCacheMsg(t('performance.cacheClearFailed'));
    } finally {
      setCacheClearing(false);
    }
  };

  useEffect(() => {
    const dialog = limitsDialogRef.current;
    if (!dialog) return;
    const onClose = () => {
      dialog.returnValue = '';
      setLimitsOpen(false);
    };
    dialog.addEventListener('close', onClose);

    let onBackdropClick: ((e: MouseEvent) => void) | null = null;
    if (!('closedBy' in HTMLDialogElement.prototype)) {
      onBackdropClick = (event: MouseEvent) => {
        if (event.target !== dialog) return;
        const rect = dialog.getBoundingClientRect();
        const inside =
          rect.top <= event.clientY &&
          event.clientY <= rect.top + rect.height &&
          rect.left <= event.clientX &&
          event.clientX <= rect.left + rect.width;
        if (!inside) dialog.close();
      };
      dialog.addEventListener('click', onBackdropClick);
    }
    return () => {
      dialog.removeEventListener('close', onClose);
      if (onBackdropClick) dialog.removeEventListener('click', onBackdropClick);
    };
  }, []);

  const isScanning =
    activeJob !== null &&
    !['completed', 'cancelled', 'failed'].includes(activeJob.status);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onTriggerScan();
  };

  return (
    <header className="app-header border-b border-line bg-canvas px-4 py-2 flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        {/* Brand Identity */}
        <div className="flex items-center gap-2.5">
          <div className="brand-symbol">
            <Activity className="w-5 h-5 text-white" aria-hidden="true" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-base font-bold tracking-tight m-0 text-ink">{t('header.title')}</h1>
              <span className="text-[11px] font-mono tracking-wide px-2 py-0.5 rounded-full bg-accent/15 text-accent border border-accent/30">
                v{APP_VERSION}
              </span>
              {result?.is_demo && (
                <span
                  data-testid="demo-mode-badge"
                  className="text-[11px] font-semibold tracking-wide px-2.5 py-0.5 rounded-full bg-warning/20 text-warning border border-warning/40"
                >
                  {t('header.demoBadge')}
                </span>
              )}
              {liveSession && liveSession.state !== 'STOPPED' && (
                <button
                  type="button"
                  data-testid="header-live-status-pill"
                  onClick={() => onTabChange('live')}
                  className={`text-[11px] font-mono font-semibold px-2 py-0.5 rounded-full border flex items-center gap-1 cursor-pointer ${
                    liveSession.freshness === 'VERIFIED_CURRENT'
                      ? 'bg-success/15 text-success border-success/40'
                      : liveSession.state === 'DEGRADED' || liveSession.state === 'FAILED'
                      ? 'bg-danger/15 text-danger border-danger/40'
                      : liveSession.state === 'PAUSED'
                      ? 'bg-warning/15 text-warning border-warning/40'
                      : 'bg-accent/15 text-accent border-accent/40'
                  }`}
                  title={`${t('live.freshnessLabel')}: ${t(`live.freshness.${liveSession.freshness}`)} (${t(`live.connection.${liveConnectionState}`)})`}
                >
                  <Radio className="w-3 h-3" aria-hidden="true" />
                  <span>{t(`live.status.${deriveCompactLiveBadge(liveSession)}`)}</span>
                </button>
              )}
            </div>
            <p className="header-description text-[11px] text-muted m-0">
              {t('header.subtitle')}
            </p>
          </div>
        </div>

        {/* Navigation & Controls */}
        <div className="flex items-center gap-2 flex-wrap">
          {/* Workstation Mode Switcher (Simple / Advanced) */}
          <div
            role="group"
            aria-label={t('common.switchMode')}
            className="flex items-center bg-panel p-0.5 rounded-lg border border-line"
          >
            <button
              type="button"
              data-testid="mode-simple-btn"
              onClick={() => toggleMode('simple')}
              aria-pressed={workstationMode === 'simple'}
              className={`px-2.5 py-1 rounded-md text-xs font-medium cursor-pointer transition ${
                workstationMode === 'simple'
                  ? 'bg-accent-solid text-white shadow-sm'
                  : 'text-muted hover:text-ink'
              }`}
            >
              {t('common.simpleMode')}
            </button>
            <button
              type="button"
              data-testid="mode-advanced-btn"
              onClick={() => toggleMode('advanced')}
              aria-pressed={workstationMode === 'advanced'}
              className={`px-2.5 py-1 rounded-md text-xs font-medium cursor-pointer transition ${
                workstationMode === 'advanced'
                  ? 'bg-accent-solid text-white shadow-sm'
                  : 'text-muted hover:text-ink'
              }`}
            >
              {t('common.advancedMode')}
            </button>
          </div>

          {/* Primary View Navigation */}
          <nav aria-label="Workspace views" className="flex flex-wrap items-center bg-panel p-0.5 rounded-lg border border-line">
            <button
              type="button"
              data-testid="tab-studio-btn"
              aria-label={t('header.studioTab')}
              title={t('header.studioTab')}
              onClick={() => onTabChange('studio')}
              aria-pressed={activeTab === 'studio'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'studio'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <FileCode2 className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('header.studioTab')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-live-btn"
              aria-label={t('live.tabLabel', 'Live')}
              title={t('live.title', 'Live Architecture Engine')}
              onClick={() => onTabChange('live')}
              aria-pressed={activeTab === 'live'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'live'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <Radio className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('live.tabLabel', 'Live')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-quality-btn"
              aria-label={t('quality.tabLabel', 'Quality')}
              title={t('quality.title', 'Code Quality Workstation')}
              onClick={() => onTabChange('quality')}
              aria-pressed={activeTab === 'quality'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'quality'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('quality.tabLabel', 'Quality')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-agent-btn"
              aria-label={t('agent.tabLabel', 'Agent')}
              title={t('agent.title', 'AI Agent Intelligence Workstation')}
              onClick={() => onTabChange('agent')}
              aria-pressed={activeTab === 'agent'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'agent'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('agent.tabLabel', 'Agent')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-workspace-btn"
              aria-label={t('workspace.tabLabel', 'Workspaces')}
              title={t('workspace.title', 'Multi-Repository Workspace Intelligence')}
              onClick={() => onTabChange('workspace')}
              aria-pressed={activeTab === 'workspace'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'workspace'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <Layers className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('workspace.tabLabel', 'Workspaces')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-intelligence-btn"
              aria-label={t('header.intelligenceTab', 'Intelligence')}
              title={t('header.intelligenceTab', 'Intelligence')}
              onClick={() => onTabChange('intelligence')}
              aria-pressed={activeTab === 'intelligence'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'intelligence'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('header.intelligenceTab', 'Intelligence')}</span>
            </button>

            <button
              type="button"
              data-testid="tab-report-btn"
              aria-label={t('header.reportTab')}
              title={t('header.reportTab')}
              onClick={() => onTabChange('report')}
              aria-pressed={activeTab === 'report'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'report'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('header.reportTab')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-guardian-btn"
              aria-label={t('header.guardianTab', 'Guardian')}
              title={t('header.guardianTab', 'Guardian')}
              onClick={() => onTabChange('guardian')}
              aria-pressed={activeTab === 'guardian'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'guardian'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <ShieldAlert className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
              <span className="hidden md:inline">{t('header.guardianTab', 'Guardian')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-contract-btn"
              aria-label={t('header.contractTab', 'Contract')}
              title={t('header.contractTab', 'Contract')}
              onClick={() => onTabChange('contract')}
              aria-pressed={activeTab === 'contract'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'contract'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('header.contractTab', 'Contract')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-passport-btn"
              aria-label={t('header.passportTab', 'Passport')}
              title={t('header.passportTab', 'Passport')}
              onClick={() => onTabChange('passport')}
              aria-pressed={activeTab === 'passport'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'passport'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <Globe className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('header.passportTab', 'Passport')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-history-btn"
              aria-label={t('header.historyTab', 'Time Machine')}
              title={t('header.historyTab', 'Time Machine')}
              onClick={() => onTabChange('history')}
              aria-pressed={activeTab === 'history'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'history'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <History className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('header.historyTab', 'Time Machine')}</span>
            </button>
            <button
              type="button"
              data-testid="tab-advisor-btn"
              aria-label={t('header.advisorTab', 'Refactoring Advisor')}
              title={t('header.advisorTab', 'Refactoring Advisor')}
              onClick={() => onTabChange('advisor')}
              aria-pressed={activeTab === 'advisor'}
              className={`px-2.5 py-1 min-h-7 min-w-7 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 transition cursor-pointer ${
                activeTab === 'advisor'
                  ? 'bg-accent-solid text-white shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden md:inline">{t('header.advisorTab', 'Advisor')}</span>
            </button>
          </nav>

          {/* Command Palette */}
          <button
            type="button"
            data-testid="open-command-palette-btn"
            onClick={onOpenCommandPalette}
            title={`${t('header.commandPalette')} (Ctrl+K)`}
            className="px-2.5 py-1.5 rounded-lg bg-panel hover:bg-raised border border-line text-xs font-medium text-ink flex items-center gap-1.5 cursor-pointer"
          >
            <Command className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
            <span className="hidden sm:inline">{t('header.commandPalette')}</span>
            <kbd className="px-1.5 py-0.5 rounded bg-raised text-[11px] font-mono text-muted border border-line">
              Ctrl+K
            </kbd>
          </button>

          {/* Consolidated Export Control */}
          {result && (
            <div className="flex items-center bg-panel border border-line rounded-lg p-0.5 text-xs">
              <span className="px-2 text-muted font-medium flex items-center gap-1">
                <Download className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
                <span className="hidden md:inline">{t('common.export')}</span>
              </span>
              <a
                href={getExportUrl(result.analysis_id, 'json')}
                download={`repodna-${result.repo_name}.json`}
                onClick={(event) => void handleExportClick(event, 'json')}
                className="px-2 py-0.5 hover:bg-raised rounded text-ink font-medium no-underline"
              >
                Export JSON
              </a>
              <span className="text-line mx-0.5" aria-hidden="true">|</span>
              <a
                href={getExportUrl(result.analysis_id, 'html')}
                download={`repodna-${result.repo_name}.html`}
                onClick={(event) => void handleExportClick(event, 'html')}
                className="px-2 py-0.5 hover:bg-raised rounded text-ink font-medium no-underline"
              >
                Export HTML
              </a>
              {exportStatusMsg && (
                <span
                  role="status"
                  data-testid="export-status-badge"
                  className="ml-1 px-1.5 py-0.5 rounded bg-success/20 border border-success/40 text-success text-[11px] font-medium"
                >
                  {exportStatusMsg}
                </span>
              )}
            </div>
          )}

          {/* Language Switcher */}
          <div
            role="group"
            aria-label={t('common.language')}
            data-testid="lang-toggle-btn"
            className="flex items-center bg-panel p-0.5 rounded-lg border border-line text-xs font-mono font-bold"
          >
            <button
              type="button"
              data-testid="lang-tr-btn"
              onClick={() => selectLanguage('tr')}
              aria-pressed={isTr}
              className={`px-2 py-0.5 rounded cursor-pointer transition ${
                isTr ? 'bg-accent-solid text-white shadow-sm' : 'text-muted hover:text-ink'
              }`}
            >
              TR
            </button>
            <button
              type="button"
              data-testid="lang-en-btn"
              onClick={() => selectLanguage('en')}
              aria-pressed={!isTr}
              className={`px-2 py-0.5 rounded cursor-pointer transition ${
                !isTr ? 'bg-accent-solid text-white shadow-sm' : 'text-muted hover:text-ink'
              }`}
            >
              EN
            </button>
          </div>

          {/* Guided Tour Replay */}
          {onOpenTour && (
            <button
              type="button"
              data-testid="open-tour-btn"
              onClick={onOpenTour}
              title={t('common.help')}
              aria-label={t('common.help')}
              className="p-1.5 rounded-lg bg-panel hover:bg-raised border border-line text-ink cursor-pointer flex items-center gap-1 text-xs"
            >
              <Compass className="w-4 h-4 text-accent" aria-hidden="true" />
              <span className="hidden lg:inline">{t('common.help')}</span>
            </button>
          )}

          {/* Theme Toggle */}
          <button
            type="button"
            data-testid="theme-toggle-btn"
            onClick={handleToggleTheme}
            className="p-1.5 rounded-lg bg-panel hover:bg-raised border border-line text-ink cursor-pointer flex items-center gap-1.5 text-xs"
          >
            {renderedScheme === 'dark' ? (
              <>
                <Sun className="w-4 h-4 text-warning" aria-hidden="true" />
                <span className="visually-hidden">{t('common.themeLight')}</span>
              </>
            ) : (
              <>
                <Moon className="w-4 h-4 text-accent" aria-hidden="true" />
                <span className="visually-hidden">{t('common.themeDark')}</span>
              </>
            )}
          </button>
        </div>
      </div>

      {result && (
        <div className="repository-identity">
          <GitBranch size={15} aria-hidden="true" className="text-accent shrink-0" />
          <strong title={result.repo_name}>{result.repo_name}</strong>
          <span>
            {isScanning
              ? t('common.loading')
              : result.is_demo
              ? t('header.sampleBadge')
              : t('header.analyzeRepo')}
          </span>
          <button
            type="button"
            data-testid="toggle-source-controls-btn"
            className="ml-auto text-xs text-accent cursor-pointer"
            aria-expanded={sourceOpen}
            onClick={() => setSourceOpen((v) => !v)}
          >
            {sourceOpen ? t('header.hideControls') : t('header.changeRepo')}
          </button>
        </div>
      )}

      {/* Repository Target Acquisition Bar (Collapsible after scan) */}
      {(!result || sourceOpen || isScanning) && (
        <form onSubmit={handleSubmit} className="flex flex-wrap items-center gap-2 pt-1">
          <div role="group" aria-label="Source type" className="flex items-center bg-panel p-0.5 rounded-lg border border-line">
            <button
              type="button"
              onClick={() => {
                onSourceTypeChange('local');
                if (targetInput === 'demo' || targetInput.startsWith('https://')) {
                  onTargetInputChange(defaultWorkspacePath);
                }
              }}
              aria-pressed={sourceType === 'local'}
              className={`px-2.5 py-1 rounded-md text-xs font-medium flex items-center gap-1 cursor-pointer ${
                sourceType === 'local' ? 'bg-raised text-accent border border-line' : 'text-muted hover:text-ink'
              }`}
            >
              <FolderOpen className="w-3.5 h-3.5" aria-hidden="true" />
              {t('header.sourceLocal')}
            </button>
            <button
              type="button"
              onClick={() => {
                onSourceTypeChange('github');
                if (!targetInput.startsWith('https://github.com/')) {
                  onTargetInputChange('https://github.com/Cihanak1/AImage');
                }
              }}
              aria-pressed={sourceType === 'github'}
              className={`px-2.5 py-1 rounded-md text-xs font-medium flex items-center gap-1 cursor-pointer ${
                sourceType === 'github' ? 'bg-raised text-accent border border-line' : 'text-muted hover:text-ink'
              }`}
            >
              <Github className="w-3.5 h-3.5" aria-hidden="true" />
              {t('header.sourceGithub')}
            </button>
            <button
              type="button"
              onClick={() => {
                onSourceTypeChange('demo');
                onTargetInputChange('demo');
                onTriggerScan('demo', 'demo');
              }}
              aria-pressed={sourceType === 'demo'}
              className={`px-2.5 py-1 rounded-md text-xs font-medium flex items-center gap-1 cursor-pointer ${
                sourceType === 'demo' ? 'bg-warning/20 text-warning border border-warning/40' : 'text-muted hover:text-ink'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
              {t('header.sourceDemo')}
            </button>
          </div>

          <div className="flex-1 min-w-0 flex items-center gap-1.5">
            <label htmlFor="repo-target-input" className="visually-hidden">
              {sourceType === 'github' ? 'Public HTTPS GitHub Repository URL' : 'Local Repository Directory Path'}
            </label>
            <input
              id="repo-target-input"
              name="repository"
              autoComplete="off"
              spellCheck={false}
              type="text"
              value={targetInput}
              onChange={(e) => onTargetInputChange(e.target.value)}
              placeholder={
                sourceType === 'github'
                  ? 'https://github.com/owner/repository'
                  : 'Enter local repository directory path...'
              }
              className="flex-1 bg-panel border border-line rounded-lg px-3 py-1.5 text-xs font-mono text-ink placeholder:text-muted"
            />

            {sourceType === 'local' && (
              <button
                type="button"
                onClick={onOpenFolderBrowser}
                className="px-2.5 py-1.5 rounded-lg bg-panel hover:bg-raised border border-line text-xs font-medium text-ink flex items-center gap-1 shrink-0 cursor-pointer"
              >
                <FolderOpen className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
                {t('launchpad.browseFolder')}
              </button>
            )}

            {sourceType === 'github' && (
              <div className="flex items-center gap-1">
                <label htmlFor="repo-branch-input" className="visually-hidden">
                  Git Branch (optional)
                </label>
                <GitBranch className="w-3.5 h-3.5 text-muted" aria-hidden="true" />
                <input
                  id="repo-branch-input"
                  type="text"
                  value={branchInput}
                  onChange={(e) => onBranchInputChange(e.target.value)}
                  placeholder={t('header.branchOptional')}
                  className="w-28 bg-panel border border-line rounded-lg px-2 py-1.5 text-xs font-mono text-ink placeholder:text-muted"
                />
              </div>
            )}
          </div>

          <button
            type="button"
            data-testid="open-guardrails-btn"
            onClick={() => setLimitsOpen(true)}
            className="px-2.5 py-1.5 rounded-lg bg-panel hover:bg-raised border border-line text-xs font-medium text-muted flex items-center gap-1.5 cursor-pointer"
          >
            <Settings2 className="w-3.5 h-3.5 text-muted" aria-hidden="true" />
            {t('header.guardrails')} ({limits.max_files} files / {limits.timeout_seconds}s)
          </button>

          {isScanning ? (
            <button
              type="button"
              onClick={onCancelJob}
              className="px-3.5 py-1.5 rounded-lg bg-danger-solid hover:bg-danger-solid text-white text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
            >
              <Square className="w-3.5 h-3.5" aria-hidden="true" />
              {t('common.cancel')}
            </button>
          ) : (
            <button
              type="submit"
              data-testid="analyze-submit-btn"
              className="px-4 py-1.5 rounded-lg bg-accent-solid hover:bg-accent-solid text-white text-xs font-semibold flex items-center gap-1.5 shadow-sm shadow-sky-500/20 cursor-pointer"
            >
              <Play className="w-3.5 h-3.5" aria-hidden="true" />
              {t('header.analyzeRepo')}
            </button>
          )}
        </form>
      )}

      {/* Guardrails Dialog */}
      <dialog
        ref={limitsDialogRef}
        aria-labelledby="limits-dialog-title"
        className="backdrop:bg-black/60 rounded-xl bg-canvas border border-line p-0 text-ink max-w-md w-full shadow-2xl m-auto"
      >
        <div className="p-4 space-y-4">
          <div className="flex items-center justify-between border-b border-line pb-2">
            <h2 id="limits-dialog-title" className="text-sm font-bold flex items-center gap-2 m-0">
              <Settings2 className="w-4 h-4 text-accent" aria-hidden="true" />
              Scan Guardrails &amp; Safety Limits
            </h2>
            <button
              type="button"
              onClick={() => limitsDialogRef.current?.close()}
              aria-label="Close dialog"
              className="p-1 rounded-md hover:bg-raised text-muted hover:text-ink cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="flex flex-col gap-1">
              <label htmlFor="limit-max-files" className="font-medium text-muted">
                Max Files Limit
              </label>
              <input
                id="limit-max-files"
                type="number"
                min={10}
                max={20000}
                value={limits.max_files}
                onChange={(e) =>
                  onLimitsChange({
                    ...limits,
                    max_files: Math.max(10, Math.min(20000, Number(e.target.value) || 2500)),
                  })
                }
                className="bg-panel border border-line rounded-lg px-2.5 py-1.5 font-mono text-ink"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="limit-max-file-bytes" className="font-medium text-muted">
                Max Single File Size (KB)
              </label>
              <input
                id="limit-max-file-bytes"
                type="number"
                min={16}
                max={10240}
                value={Math.round(limits.max_file_size_bytes / 1024)}
                onChange={(e) =>
                  onLimitsChange({
                    ...limits,
                    max_file_size_bytes: Math.max(16, Math.min(10240, Number(e.target.value) || 1024)) * 1024,
                  })
                }
                className="bg-panel border border-line rounded-lg px-2.5 py-1.5 font-mono text-ink"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="limit-timeout-sec" className="font-medium text-muted">
                Timeout (Seconds)
              </label>
              <input
                id="limit-timeout-sec"
                type="number"
                min={5}
                max={300}
                value={limits.timeout_seconds}
                onChange={(e) =>
                  onLimitsChange({
                    ...limits,
                    timeout_seconds: Math.max(5, Math.min(300, Number(e.target.value) || 60)),
                  })
                }
                className="bg-panel border border-line rounded-lg px-2.5 py-1.5 font-mono text-ink"
              />
            </div>
          </div>

          {/* Performance Engine & Persistent Cache Controls */}
          <div className="border-t border-line pt-3 space-y-3 text-xs" data-testid="performance-settings-section">
            <h3 className="text-xs font-bold text-ink m-0">{t('performance.sectionTitle')}</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="flex flex-col gap-1">
                <label htmlFor="perf-analysis-mode" className="font-medium text-muted">
                  {t('performance.modeLabel')}
                </label>
                <select
                  id="perf-analysis-mode"
                  data-testid="perf-mode-select"
                  value={analysisMode}
                  onChange={(e) => onAnalysisModeChange?.(e.target.value as AnalysisMode)}
                  className="bg-panel border border-line rounded-lg px-2.5 py-1.5 text-ink cursor-pointer"
                >
                  <option value="auto">{t('performance.modeAuto')}</option>
                  <option value="incremental">{t('performance.modeIncremental')}</option>
                  <option value="full">{t('performance.modeFull')}</option>
                </select>
              </div>

              <div className="flex flex-col gap-1">
                <label htmlFor="perf-workers-input" className="font-medium text-muted">
                  {t('performance.workersLabel')}
                </label>
                <input
                  id="perf-workers-input"
                  data-testid="perf-workers-input"
                  type="number"
                  min={1}
                  max={32}
                  placeholder="Auto"
                  value={workers ?? ''}
                  onChange={(e) => {
                    const v = e.target.value.trim();
                    onWorkersChange?.(v ? Math.max(1, Math.min(32, Number(v) || 1)) : null);
                  }}
                  className="bg-panel border border-line rounded-lg px-2.5 py-1.5 font-mono text-ink"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 cursor-pointer text-ink">
              <input
                type="checkbox"
                data-testid="perf-use-cache-toggle"
                checked={useCache}
                onChange={(e) => onUseCacheChange?.(e.target.checked)}
                className="accent-sky-500 cursor-pointer"
              />
              <span>{t('performance.useCacheLabel')}</span>
            </label>

            <div className="p-2.5 rounded-lg bg-panel border border-line flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="font-semibold text-muted">{t('performance.cacheStatsTitle')}</div>
                {cacheStats ? (
                  <div className="font-mono text-[11px] text-ink mt-0.5" data-testid="cache-stats-summary">
                    {cacheStats.total_repo_snapshots} snaps &bull; {cacheStats.total_file_artifacts} files &bull;{' '}
                    {((cacheStats.physical_disk_bytes ?? cacheStats.total_size_bytes) / (1024 * 1024)).toFixed(2)} MB
                    {typeof cacheStats.logical_payload_bytes === 'number' && (
                      <> ({(cacheStats.logical_payload_bytes / (1024 * 1024)).toFixed(2)} MB payload)</>
                    )}{' '}
                    ({cacheStats.usage_pct}%)
                  </div>
                ) : (
                  <div className="text-[11px] text-muted mt-0.5">{t('performance.cacheEmpty')}</div>
                )}
              </div>
              <button
                type="button"
                data-testid="clear-cache-btn"
                disabled={cacheClearing}
                onClick={() => void handleClearCache()}
                className="px-2.5 py-1.5 rounded-lg bg-raised hover:bg-danger/15 border border-line text-xs font-medium text-ink hover:text-danger cursor-pointer shrink-0 disabled:opacity-50"
              >
                {cacheClearing ? t('performance.clearingCache') : t('performance.clearCacheBtn')}
              </button>
            </div>
            {cacheMsg && (
              <div role="status" data-testid="cache-clear-status" className="text-[11px] text-accent font-medium">
                {cacheMsg}
              </div>
            )}
          </div>

          <div className="flex justify-end pt-2 border-t border-line">
            <button
              type="button"
              onClick={() => limitsDialogRef.current?.close()}
              className="px-4 py-1.5 rounded-lg bg-accent-solid hover:bg-accent-solid text-white text-xs font-semibold cursor-pointer"
            >
              {t('common.close')}
            </button>
          </div>
        </div>
      </dialog>
    </header>
  );
};
