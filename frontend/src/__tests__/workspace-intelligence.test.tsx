import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { WorkspaceIntelligenceView } from '../components/WorkspaceIntelligenceView';
import * as api from '../api/client';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (_key: string, fallback?: string) => fallback ?? _key,
    i18n: { language: 'en' },
  }),
}));

const MOCK_WORKSPACE_RESULT = {
  schema_version: '1.0',
  workspace_id: 'ws_demo',
  workspace_name: 'Demo Multi-Repo Workspace',
  snapshot: {
    workspace_id: 'ws_demo',
    workspace_snapshot_id: 'wsv_123456',
    manifest_fingerprint: 'mf_abc',
    policy_fingerprint: 'pf_abc',
    consistency_status: 'VERIFIED_VECTOR',
    consistency_note: 'Snapshot vector verified across 2 repositories.',
    created_at: '2026-11-30T00:00:00Z',
    repositories: [
      {
        repository_id: 'repo_backend',
        alias: 'backend-api',
        display_name: 'backend-api',
        canonical_path: '/tmp/backend-api',
        status: 'AVAILABLE',
        snapshot_id: 'snap_1',
        commit_sha: 'abc1234',
        is_dirty: false,
        is_worktree: false,
        remote_url: null,
        languages: ['python'],
        total_files: 12,
        health_score: 92.5,
        health_grade: 'A',
        error_message: null,
        reused_from_cache: false,
        duration_ms: 42,
      },
      {
        repository_id: 'repo_frontend',
        alias: 'web-client',
        display_name: 'web-client',
        canonical_path: '/tmp/web-client',
        status: 'AVAILABLE',
        snapshot_id: 'snap_2',
        commit_sha: 'def5678',
        is_dirty: false,
        is_worktree: false,
        remote_url: null,
        languages: ['typescript'],
        total_files: 18,
        health_score: 88.0,
        health_grade: 'B',
        error_message: null,
        reused_from_cache: true,
        duration_ms: 3,
      },
    ],
    available_count: 2,
    missing_or_failed_count: 0,
  },
  packages: [],
  version_findings: [],
  services: [],
  contracts: [
    {
      contract_id: 'ct_1',
      format: 'openapi_3',
      support_status: 'SUPPORTED',
      title: 'Auth API',
      version: '1.0.0',
      repository_id: 'repo_backend',
      repository_alias: 'backend-api',
      file_path: 'openapi.yaml',
      fingerprint: 'fp_1',
      operations: [
        {
          path: '/api/login',
          method: 'POST',
          operation_id: 'login',
          required_params: [],
          optional_params: [],
          request_required_props: ['email'],
          request_props: { email: 'string' },
          response_statuses: ['200'],
        },
      ],
      limitations: [],
    },
  ],
  topology: {
    workspace_id: 'ws_demo',
    nodes: [],
    edges: [
      {
        edge_id: 'e_ver',
        source_repository_id: 'repo_frontend',
        source_alias: 'web-client',
        target_repository_id: 'repo_backend',
        target_alias: 'backend-api',
        source_symbol_or_file: 'src/api.ts',
        target_symbol_or_file: 'openapi.yaml',
        kind: 'HTTP_API_CONSUMER',
        resolution_status: 'VERIFIED',
        confidence: 0.9,
        evidence: ['openapi.yaml'],
        snapshot_vector_id: 'wsv_123456',
        note: 'Verified OpenAPI consumer edge',
      },
      {
        edge_id: 'e_cand',
        source_repository_id: 'repo_frontend',
        source_alias: 'web-client',
        target_repository_id: 'repo_backend',
        target_alias: 'backend-api',
        source_symbol_or_file: 'package.json',
        target_symbol_or_file: 'pyproject.toml',
        kind: 'CANDIDATE_RELATIONSHIP',
        resolution_status: 'CANDIDATE',
        confidence: 0.45,
        evidence: ['name match'],
        snapshot_vector_id: 'wsv_123456',
        note: 'Candidate name match',
      },
    ],
    verified_cycles: [],
    candidate_cycles: [],
    coverage_note: 'Static graph coverage only.',
  },
  policy_report: {
    workspace_id: 'ws_demo',
    verdict: 'PASS',
    findings: [],
    evaluated_rules: 2,
    incomplete_reason: null,
  },
  duration_ms: 45,
  reused_repositories: 1,
  recomputed_repositories: 1,
  limitations: [],
};

describe('WorkspaceIntelligenceView', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('analyzes a workspace manifest, filters verified edges, and computes cross-repo impact', async () => {
    vi.spyOn(api, 'analyzeWorkspace').mockResolvedValue(MOCK_WORKSPACE_RESULT);
    vi.spyOn(api, 'fetchWorkspaceImpact').mockResolvedValue({
      workspace_id: 'ws_demo',
      changed_repository_id: 'repo_backend',
      changed_alias: 'backend-api',
      changed_targets: [],
      direct_impacts: [
        {
          repository_id: 'repo_frontend',
          repository_alias: 'web-client',
          impact_level: 'DIRECT_VERIFIED',
          hop_distance: 1,
          via_edge_ids: ['e_ver'],
          candidate_symbols: [],
          related_tests: [],
          evidence: ['openapi.yaml'],
        },
      ],
      transitive_impacts: [],
      compatibility_findings: [],
      truncated: false,
      limitations: [],
    });

    render(<WorkspaceIntelligenceView initialManifestPath="examples/repodna-workspace.yml" />);

    fireEvent.click(screen.getByTestId('ws-analyze-btn'));

    await waitFor(() => {
      expect(screen.getByText('Demo Multi-Repo Workspace')).toBeInTheDocument();
    });

    expect(screen.getByTestId('ws-policy-verdict')).toHaveTextContent('PASS');
    expect(screen.getByTestId('ws-consistency-status')).toHaveTextContent('VERIFIED_VECTOR');

    // Topology verified-only filter
    fireEvent.click(screen.getByTestId('ws-subtab-topology'));
    expect(screen.getAllByTestId('ws-edge-row')).toHaveLength(2);
    fireEvent.click(screen.getByTestId('ws-verified-only-toggle'));
    expect(screen.getAllByTestId('ws-edge-row')).toHaveLength(1);

    // Contracts tab
    fireEvent.click(screen.getByTestId('ws-subtab-contracts'));
    expect(screen.getByText(/Auth API/)).toBeInTheDocument();

    // Impact tab
    fireEvent.click(screen.getByTestId('ws-subtab-impact'));
    fireEvent.click(screen.getByTestId('ws-compute-impact-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ws-impact-results')).toHaveTextContent('DIRECT_VERIFIED');
    });
  });
});
