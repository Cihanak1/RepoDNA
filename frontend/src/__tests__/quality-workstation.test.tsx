import '../i18n';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { CodeQualityWorkstationView } from '../components/CodeQualityWorkstationView';

const mockOverview = {
  schema_version: 1,
  engine_version: '0.10.0',
  analysis_id: 'an_test_1',
  repo_name: 'sample-cs',
  snapshot_identity: 'snap_abc',
  ruleset_fingerprint: 'qr_1234567890abcdef',
  cache_hit: false,
  duration_ms: 42,
  supported_files_count: 5,
  unsupported_files_count: 1,
  syntax_error_files_count: 0,
  total_findings: 2,
  active_findings: 2,
  suppressed_findings: 0,
  severity_distribution: { critical: 0, warning: 1, info: 1 },
  category_distribution: { complexity: 1, unused_code: 1 },
  complexity_hotspots: [
    {
      symbol_id: 'sym_1',
      symbol_name: 'ProcessOrder',
      qualified_name: 'App.OrderService.ProcessOrder',
      file_path: 'OrderService.cs',
      language: 'C#',
      line_start: 12,
      line_end: 64,
      cyclomatic_complexity: 18,
      nesting_weighted_complexity: 26,
      max_nesting_depth: 4,
      logical_sloc: 48,
      function_length: 53,
      parameter_count: 3,
      branch_count: 17,
      return_count: 4,
      methodology: 'mccabe_cyclomatic_v1+repodna_nesting_weighted_v1',
      capability: 'supported',
      has_syntax_error: false,
      contributors: [
        { construct_kind: 'if_statement', line: 18, cyclomatic_delta: 1, nesting_depth: 0, nesting_weighted_delta: 1 },
      ],
      evidence_id: 'ev_1',
    },
  ],
  duplicates_summary: {
    total_clone_groups: 1,
    total_duplicated_locations: 2,
    total_duplicated_tokens: 120,
    incomplete_coverage: false,
    top_groups: [],
  },
  unused_candidates_count: 1,
  security_signals_count: 0,
  test_mapping_summary: {
    total_test_files: 1,
    total_production_files: 4,
    direct_mapped_count: 1,
    indirect_mapped_count: 0,
    naming_candidate_count: 0,
    no_observed_relationship_count: 3,
    unknown_unsupported_count: 0,
    ecosystems_detected: ['xUnit'],
    disclosure: 'Static test mapping only — NOT runtime coverage.',
  },
  technical_debt: {
    methodology: 'repodna_explainable_debt_index_v1',
    formula: 'weighted sum',
    total_debt_index: 3.5,
    coverage_pct: 83.3,
    confidence: 'high',
    limitations: ['Not an hour estimate.'],
    hotspots: [],
  },
  language_capabilities: [],
  phase_durations_ms: { complexity: 4.2 },
  limitations: ['Static AST analysis only.'],
};

describe('CodeQualityWorkstationView', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders empty state honestly when no analysis is loaded', () => {
    render(
      <CodeQualityWorkstationView
        analysisId={null}
        workstationMode="simple"
        onInspectFileInGraph={vi.fn()}
      />
    );
    expect(screen.getByTestId('quality-empty-state')).toBeInTheDocument();
  });

  it('renders overview metrics, Unknown (not 0) for unsupported complexity, and switches sub-tabs', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
      const u = String(url);
      if (u.includes('/complexity')) {
        return new Response(
          JSON.stringify({
            analysis_id: 'an_test_1',
            total: 1,
            offset: 0,
            limit: 50,
            items: [
              {
                ...mockOverview.complexity_hotspots[0],
                symbol_id: 'sym_unsup',
                symbol_name: 'LegacyFn',
                qualified_name: 'LegacyFn',
                cyclomatic_complexity: null,
                max_nesting_depth: null,
                parameter_count: null,
                capability: 'unsupported',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (u.includes('/test-map')) {
        return new Response(
          JSON.stringify({
            analysis_id: 'an_test_1',
            total: 0,
            offset: 0,
            limit: 50,
            disclosure: 'Static test mapping only — NOT runtime coverage.',
            items: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return new Response(JSON.stringify(mockOverview), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    });

    const onInspect = vi.fn();
    render(
      <CodeQualityWorkstationView
        analysisId="an_test_1"
        workstationMode="advanced"
        qualityFreshness="VERIFIED_CURRENT"
        onInspectFileInGraph={onInspect}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('quality-overview-panel')).toBeInTheDocument();
    });
    expect(screen.getByText('qr_1234567890abcdef')).toBeInTheDocument();
    expect(screen.getByTestId('quality-freshness-badge')).toHaveTextContent('VERIFIED_CURRENT');
    expect(screen.getByText('App.OrderService.ProcessOrder')).toBeInTheDocument();

    // Switch to Complexity tab -> verify null renders as Unknown (never 0)
    fireEvent.click(screen.getByTestId('quality-subtab-complexity'));
    await waitFor(() => {
      expect(screen.getByText('LegacyFn')).toBeInTheDocument();
    });
    expect(screen.getAllByText('Unknown').length).toBeGreaterThanOrEqual(1);

    // Switch to Test Relationships -> verify non-runtime-coverage disclosure
    fireEvent.click(screen.getByTestId('quality-subtab-tests'));
    await waitFor(() => {
      expect(screen.getByText(/NOT runtime coverage/i)).toBeInTheDocument();
    });

    expect(fetchMock).toHaveBeenCalled();
  });
});
