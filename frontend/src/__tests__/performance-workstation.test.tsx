import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import i18n from '../i18n';
import { SummaryStrip } from '../components/SummaryStrip';
import { HeaderBar } from '../components/HeaderBar';
import * as apiClient from '../api/client';
import { applySelectionToLayout, computeBaseGraphLayout } from '../utils/graphLayout';
import type {
  AnalysisResult,
  CacheStatsReport,
  DependencyEdge,
  FileNode,
  PerformanceMetrics,
} from '../types/repodna';

function buildPerformanceMetrics(overrides: Partial<PerformanceMetrics>): PerformanceMetrics {
  return {
    analysis_mode_requested: 'auto',
    analysis_mode_executed: 'full',
    cache_status: 'miss',
    fallback_reason: null,
    fallback_detail: null,
    snapshot_identity: 'snap-123',
    previous_snapshot_identity: null,
    total_files: 48,
    reused_files: 0,
    reparsed_files: 48,
    added_files: 48,
    modified_files: 0,
    deleted_files: 0,
    renamed_files: 0,
    affected_closure_files: 0,
    cache_hits: 0,
    cache_misses: 48,
    cache_hit_ratio: 0,
    workers_requested: 0,
    workers_used: 1,
    parallel_mode: 'sequential',
    phase_timings_ms: { total_ms: 142 },
    peak_memory_mb: 64,
    ...overrides,
  };
}

function buildAnalysisResult(performance?: PerformanceMetrics): AnalysisResult {
  return {
    analysis_id: 'analysis-perf-test',
    repo_name: 'sample-repo',
    source_type: 'local',
    target_display: '/workspace/sample-repo',
    is_demo: false,
    analyzed_at: '2026-11-29T00:00:00Z',
    duration_ms: 142,
    total_files: 48,
    total_lines_code: 3200,
    total_lines_all: 3820,
    total_size_bytes: 120000,
    languages: [
      {
        language: 'Python',
        support_level: 'full_ast',
        file_count: 48,
        lines_code: 3200,
        lines_total: 3820,
        size_bytes: 120000,
        percentage_of_code: 100,
      },
    ],
    files: [],
    edges: [],
    cycles: [],
    graph_metrics: {
      total_nodes: 48,
      total_edges: 72,
      connected_components: 1,
      scc_count: 0,
      cycle_count: 0,
      nodes_in_cycles: 0,
      orphan_files_count: 1,
      hub_files_count: 2,
      max_fan_in: 8,
      max_fan_out: 7,
      average_instability: 0.44,
      graph_density: 0.032,
    },
    health_report: {
      overall_score: 94.5,
      grade: 'A',
      status: 'scored',
      confidence: 'high',
      confidence_reason: 'Full AST coverage',
      methodology: 'Deterministic rule engine',
      category_scores: [],
      findings: [],
      passed_rules: ['ARCH-001'],
      summary_metrics: {},
    },
    git_insights: {
      is_git_repo: true,
      default_branch: 'main',
      total_commits_scanned: 50,
      unique_contributors: 2,
      recent_commits: [],
      hotspots: [],
      bus_factor_estimate: 2,
    },
    transparency: {
      supported_languages_detected: ['Python'],
      unsupported_languages_detected: [],
      unsupported_files_count: 0,
      ast_file_coverage_pct: 100,
      ast_loc_coverage_pct: 100,
      unresolved_internal_imports_count: 0,
      dynamic_imports_count: 0,
      skipped_files: [],
      truncated_by_limits: false,
      parser_engine_info: { Python: 'tree-sitter' },
    },
    performance,
  };
}

const DEFAULT_LIMITS = {
  max_files: 2500,
  max_file_size_bytes: 1024 * 1024,
  max_total_size_bytes: 100 * 1024 * 1024,
  timeout_seconds: 60,
};

describe('Performance Engine Workstation UI', () => {
  beforeEach(async () => {
    vi.restoreAllMocks();
    await i18n.changeLanguage('en');
    if (typeof HTMLDialogElement !== 'undefined') {
      HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
        this.setAttribute('open', '');
      });
      HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
        this.removeAttribute('open');
        this.dispatchEvent(new Event('close'));
      });
    }
  });

  it('renders compact performance pill in Simple mode and hides Advanced diagnostics', () => {
    const result = buildAnalysisResult(
      buildPerformanceMetrics({
        analysis_mode_requested: 'auto',
        analysis_mode_executed: 'warm_snapshot',
        cache_status: 'hit',
        reused_files: 48,
        reparsed_files: 0,
        workers_used: 1,
        cache_hit_ratio: 1,
      })
    );

    render(
      <SummaryStrip
        result={result}
        cyclesOnly={false}
        onToggleCyclesOnly={vi.fn()}
        onOpenReportTab={vi.fn()}
        workstationMode="simple"
      />
    );

    expect(screen.getByTestId('summary-perf-pill')).toHaveTextContent('Warm Cache • 142 ms');
    expect(screen.queryByTestId('summary-performance-diagnostics')).toBeNull();
  });

  it('renders full Performance Engine diagnostics and fallback reason in Advanced mode (EN & TR)', async () => {
    const result = buildAnalysisResult(
      buildPerformanceMetrics({
        analysis_mode_requested: 'incremental',
        analysis_mode_executed: 'full',
        cache_status: 'partial',
        reused_files: 40,
        reparsed_files: 8,
        workers_used: 4,
        cache_hit_ratio: 0.833,
        fallback_reason: 'resolver_config_changed',
        fallback_detail: 'pyproject.toml changed; running conservative full analysis',
      })
    );

    const { rerender } = render(
      <SummaryStrip
        result={result}
        cyclesOnly={false}
        onToggleCyclesOnly={vi.fn()}
        onOpenReportTab={vi.fn()}
        workstationMode="advanced"
      />
    );

    expect(screen.getByTestId('summary-performance-diagnostics')).toBeInTheDocument();
    expect(screen.getByTestId('perf-cache-status-badge')).toHaveTextContent('Partial');
    expect(screen.getByTestId('summary-performance-diagnostics')).toHaveTextContent('40 reused / 8 parsed');
    expect(screen.getByTestId('summary-performance-diagnostics')).toHaveTextContent('4w');
    expect(screen.getByTestId('perf-fallback-reason')).toHaveTextContent('Fallback: resolver_config_changed');

    await act(async () => {
      await i18n.changeLanguage('tr');
    });
    rerender(
      <SummaryStrip
        result={result}
        cyclesOnly={false}
        onToggleCyclesOnly={vi.fn()}
        onOpenReportTab={vi.fn()}
        workstationMode="advanced"
      />
    );

    expect(screen.getByTestId('perf-cache-status-badge')).toHaveTextContent('Kısmi İsabet');
    expect(screen.getByTestId('summary-performance-diagnostics')).toHaveTextContent('40 önbellek / 8 analiz');
    expect(screen.getByTestId('perf-fallback-reason')).toHaveTextContent('Geri Dönüş: resolver_config_changed');
  });

  it('allows configuring mode, cache, workers and clearing persistent cache from HeaderBar dialog', async () => {
    const mockStats: CacheStatsReport = {
      cache_dir: 'C:/cache/repodna',
      db_path: 'C:/cache/repodna/cache.sqlite3',
      schema_version: 2,
      total_size_bytes: 2 * 1024 * 1024,
      physical_disk_bytes: 2 * 1024 * 1024,
      logical_payload_bytes: 1.25 * 1024 * 1024,
      wal_size_bytes: 0,
      free_pages_bytes: 0,
      quota_bytes: 512 * 1024 * 1024,
      usage_pct: 0.4,
      total_file_artifacts: 120,
      total_brain_artifacts: 120,
      total_repo_snapshots: 2,
      total_workspaces: 1,
      corrupted_entries_recovered: 0,
      workspaces: [],
    };
    const emptyStats: CacheStatsReport = {
      ...mockStats,
      total_size_bytes: 0,
      physical_disk_bytes: 0,
      logical_payload_bytes: 0,
      usage_pct: 0,
      total_file_artifacts: 0,
      total_brain_artifacts: 0,
      total_repo_snapshots: 0,
      total_workspaces: 0,
    };

    const fetchSpy = vi
      .spyOn(apiClient, 'fetchCacheStats')
      .mockResolvedValueOnce(mockStats)
      .mockResolvedValueOnce(emptyStats);
    const clearSpy = vi.spyOn(apiClient, 'clearPerformanceCache').mockResolvedValueOnce({
      cleared: true,
      deleted_entries: 242,
      scope: 'all',
    });

    const onAnalysisModeChange = vi.fn();
    const onUseCacheChange = vi.fn();
    const onWorkersChange = vi.fn();

    render(
      <HeaderBar
        sourceType="local"
        onSourceTypeChange={vi.fn()}
        targetInput="/workspace/demo"
        onTargetInputChange={vi.fn()}
        branchInput=""
        onBranchInputChange={vi.fn()}
        limits={DEFAULT_LIMITS}
        onLimitsChange={vi.fn()}
        analysisMode="auto"
        onAnalysisModeChange={onAnalysisModeChange}
        useCache={true}
        onUseCacheChange={onUseCacheChange}
        workers={null}
        onWorkersChange={onWorkersChange}
        onTriggerScan={vi.fn()}
        onOpenFolderBrowser={vi.fn()}
        activeJob={null}
        onCancelJob={vi.fn()}
        result={buildAnalysisResult()}
        activeTab="studio"
        onTabChange={vi.fn()}
        defaultWorkspacePath="/workspace/demo"
        onOpenCommandPalette={vi.fn()}
        workstationMode="advanced"
        onWorkstationModeChange={vi.fn()}
      />
    );

    fireEvent.click(screen.getByTestId('toggle-source-controls-btn'));
    fireEvent.click(screen.getByTestId('open-guardrails-btn'));

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId('cache-stats-summary')).toHaveTextContent(
        '2 snaps • 120 files • 2.00 MB (1.25 MB payload) (0.4%)'
      );
    });

    fireEvent.change(screen.getByTestId('perf-mode-select'), { target: { value: 'full' } });
    expect(onAnalysisModeChange).toHaveBeenCalledWith('full');

    fireEvent.change(screen.getByTestId('perf-workers-input'), { target: { value: '4' } });
    expect(onWorkersChange).toHaveBeenCalledWith(4);

    fireEvent.click(screen.getByTestId('perf-use-cache-toggle'));
    expect(onUseCacheChange).toHaveBeenCalledWith(false);

    fireEvent.click(screen.getByTestId('clear-cache-btn'));
    await waitFor(() => {
      expect(clearSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId('cache-clear-status')).toHaveTextContent('Cache cleared (242 entries removed).');
      expect(screen.getByTestId('cache-stats-summary')).toHaveTextContent(
        '0 snaps • 0 files • 0.00 MB (0.00 MB payload) (0%)'
      );
    });
  });

  it('displays error feedback cleanly when clearing persistent cache fails', async () => {
    vi.spyOn(apiClient, 'fetchCacheStats').mockRejectedValueOnce(new Error('offline'));
    vi.spyOn(apiClient, 'clearPerformanceCache').mockRejectedValueOnce(new Error('boom'));

    render(
      <HeaderBar
        sourceType="local"
        onSourceTypeChange={vi.fn()}
        targetInput="/workspace/demo"
        onTargetInputChange={vi.fn()}
        branchInput=""
        onBranchInputChange={vi.fn()}
        limits={DEFAULT_LIMITS}
        onLimitsChange={vi.fn()}
        analysisMode="auto"
        useCache={true}
        workers={null}
        onTriggerScan={vi.fn()}
        onOpenFolderBrowser={vi.fn()}
        activeJob={null}
        onCancelJob={vi.fn()}
        result={buildAnalysisResult()}
        activeTab="studio"
        onTabChange={vi.fn()}
        defaultWorkspacePath="/workspace/demo"
        onOpenCommandPalette={vi.fn()}
        workstationMode="advanced"
      />
    );

    fireEvent.click(screen.getByTestId('toggle-source-controls-btn'));
    fireEvent.click(screen.getByTestId('open-guardrails-btn'));
    fireEvent.click(screen.getByTestId('clear-cache-btn'));

    await waitFor(() => {
      expect(screen.getByTestId('cache-clear-status')).toHaveTextContent('Failed to clear cache.');
    });
  });

  it('reuses base graph geometry across selection changes and discloses compact edge truncation', () => {
    const files: FileNode[] = Array.from({ length: 45 }, (_, idx) => ({
      id: `src/mod_${idx}.py`,
      name: `mod_${idx}.py`,
      directory: 'src',
      extension: '.py',
      language: 'Python',
      support_level: 'full_ast',
      size_bytes: 500,
      lines_total: 20,
      lines_code: 15,
      lines_comment: 2,
      lines_blank: 3,
      imports_internal: idx > 0 ? [`src/mod_${idx - 1}.py`] : [],
      imported_by: idx < 44 ? [`src/mod_${idx + 1}.py`] : [],
      imports_external: [],
      unresolved_imports: [],
      symbols: [],
      fan_in: idx < 44 ? 1 : 0,
      fan_out: idx > 0 ? 1 : 0,
      instability: 0.5,
      in_cycle: false,
      cycle_ids: [],
      is_orphan: false,
      is_hub: false,
      git_commits: 1,
      secret_warnings: [],
    }));
    const edges: DependencyEdge[] = Array.from({ length: 44 }, (_, idx) => ({
      id: `src/mod_${idx + 1}.py->src/mod_${idx}.py`,
      source: `src/mod_${idx + 1}.py`,
      target: `src/mod_${idx}.py`,
      import_names: ['fn'],
      line: 1,
      in_cycle: false,
    }));

    const base = computeBaseGraphLayout(files, edges, 'layered', 'compact', 'files');
    const viewA = applySelectionToLayout(base, 'src/mod_5.py', new Set(['src/mod_4.py', 'src/mod_6.py']), true, 'compact', 'files');
    const viewB = applySelectionToLayout(base, 'src/mod_20.py', new Set(['src/mod_19.py', 'src/mod_21.py']), true, 'compact', 'files');

    // Node geometry remains identical across selections without recomputing positions
    expect(viewA.nodes.map((n) => n.position)).toEqual(viewB.nodes.map((n) => n.position));
    expect(viewA.edgesTruncatedInCompact).toBe(true);
    expect(viewA.totalAvailableEdges).toBe(44);
    expect(viewA.edges.length).toBe(2);
    expect(viewB.edges.length).toBe(2);
  });
});
