import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import {
  DEFAULT_LAYOUT_PREFS,
  readLayoutPrefs,
  readRecentWorkspaces,
  recordRecentWorkspace,
  removeRecentWorkspace,
  resetLayoutPrefs,
  saveLayoutPrefs,
} from '../utils/preferences';
import { WorkstationActivityRail } from '../components/WorkstationActivityRail';
import { WorkstationStatusBar } from '../components/WorkstationStatusBar';
import { UnifiedFindingsView } from '../components/UnifiedFindingsView';
import { ReportCenterView } from '../components/ReportCenterView';
import * as api from '../api/client';
import type { AnalysisResult } from '../types/repodna';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (_key: string, fallback?: string) => fallback ?? _key,
    i18n: { language: 'en' },
  }),
}));

const SAMPLE_ANALYSIS = {
  analysis_id: 'ana_v14',
  repo_name: 'demo-repo',
  total_files: 14,
  total_lines_code: 420,
  files: [],
  cycles: [],
  health_report: {
    overall_score: 86.5,
    grade: 'B',
    confidence: 'high',
    findings: [
      {
        rule_id: 'ARCH-001',
        title: 'Circular dependency detected',
        description: 'Cycle between a.py and b.py',
        severity: 'critical',
        affected_files: ['src/a.py'],
      },
    ],
  },
} as unknown as AnalysisResult;

describe('v0.14.0 Professional Workstation — Preferences, Shell, Findings & Reports', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage?.clear?.();
  });

  it('persists versioned layout preferences safely and recovers from corrupted storage', () => {
    saveLayoutPrefs({
      ...DEFAULT_LAYOUT_PREFS,
      leftPanelWidth: 320,
      highContrast: true,
    });
    const loaded = readLayoutPrefs();
    expect(loaded.leftPanelWidth).toBe(320);
    expect(loaded.highContrast).toBe(true);

    // Corrupt storage must not crash app
    window.localStorage.setItem('repodna.layout.v2', '{bad-json');
    expect(readLayoutPrefs()).toEqual(DEFAULT_LAYOUT_PREFS);

    const reset = resetLayoutPrefs();
    expect(reset).toEqual(DEFAULT_LAYOUT_PREFS);
  });

  it('records and removes recent workspace entries without mutating disk', () => {
    recordRecentWorkspace({ id: 'ws1', label: 'Demo Repo', kind: 'single', target: '/repo/demo' });
    expect(readRecentWorkspaces()).toHaveLength(1);
    removeRecentWorkspace('ws1');
    expect(readRecentWorkspaces()).toHaveLength(0);
  });

  it('renders Activity Rail and Status Bar with keyboard-accessible domain controls', () => {
    const onSelect = vi.fn();
    render(
      <WorkstationActivityRail activeDomain="architecture" onSelectDomain={onSelect} findingsCount={4} />
    );
    fireEvent.click(screen.getByTestId('rail-findings-btn'));
    expect(onSelect).toHaveBeenCalledWith('findings');

    const onMode = vi.fn();
    const onContrast = vi.fn();
    const onReset = vi.fn();
    render(
      <WorkstationStatusBar
        repoName="demo-repo"
        totalFiles={14}
        liveStatus="IDLE"
        workstationMode="simple"
        highContrast={false}
        onToggleMode={onMode}
        onToggleHighContrast={onContrast}
        onResetLayout={onReset}
      />
    );
    fireEvent.click(screen.getByTestId('statusbar-contrast-toggle'));
    expect(onContrast).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId('statusbar-reset-layout'));
    expect(onReset).toHaveBeenCalledTimes(1);
  });

  it('unifies architecture and quality findings with filtering and file inspection', async () => {
    vi.spyOn(api, 'fetchQualityFindings').mockResolvedValue({
      items: [
        {
          finding_id: 'qf_1',
          rule_id: 'QUAL-001',
          category: 'complexity',
          severity: 'warning',
          status: 'active',
          title: 'High cyclomatic complexity',
          explanation: 'Function exceeds threshold',
          file_path: 'src/engine.py',
          start_line: 42,
        },
      ],
    } as never);

    const onInspect = vi.fn();
    render(<UnifiedFindingsView result={SAMPLE_ANALYSIS} onInspectFile={onInspect} />);

    await waitFor(() => {
      expect(screen.getAllByTestId('unified-finding-row')).toHaveLength(2);
    });

    fireEvent.change(screen.getByTestId('findings-source-filter'), { target: { value: 'architecture' } });
    expect(screen.getAllByTestId('unified-finding-row')).toHaveLength(1);

    fireEvent.click(screen.getByText('src/a.py'));
    expect(onInspect).toHaveBeenCalledWith('src/a.py');
  });

  it('renders Report Center with real export endpoints and provenance', () => {
    const onPassport = vi.fn();
    const onReport = vi.fn();
    render(
      <ReportCenterView
        result={SAMPLE_ANALYSIS}
        onOpenPassport={onPassport}
        onOpenHealthReport={onReport}
      />
    );
    expect(screen.getByTestId('report-download-json')).toHaveAttribute('href', expect.stringContaining('ana_v14'));
    expect(screen.getByTestId('report-download-sarif')).toHaveAttribute('href', expect.stringContaining('format=sarif'));
    fireEvent.click(screen.getByTestId('report-open-passport'));
    expect(onPassport).toHaveBeenCalledTimes(1);
  });
});
