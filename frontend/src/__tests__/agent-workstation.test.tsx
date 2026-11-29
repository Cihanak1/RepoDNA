import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import '../i18n';
import { AgentIntelligenceWorkstationView } from '../components/AgentIntelligenceWorkstationView';
import * as client from '../api/client';

describe('AgentIntelligenceWorkstationView', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('compiles a task context pack and displays exact/estimated tokenizer metadata and ranked files', async () => {
    vi.spyOn(client, 'fetchAgentTaskContext').mockResolvedValue({
      schema_version: '0.11.0',
      task: {
        task_id: 'task_abc123',
        raw_text: 'Find cache eviction logic',
        normalized_text: 'find cache eviction logic',
        language_detected: 'en',
        intent: 'PERFORMANCE',
        intent_confidence: 0.78,
        intent_reason: 'Matched deterministic keywords: cache, eviction',
        classification_method: 'deterministic_heuristic',
        explicit_file_paths: [],
        symbol_names: [],
        search_terms: ['cache', 'eviction'],
      },
      freshness: {
        repo_id: 'repo_1',
        repository: 'RepoDNA',
        snapshot_id: 'snap_1234',
        revision: 'WORKING_TREE',
        core_freshness: 'fresh',
        quality_freshness: 'fresh',
        live_session_active: false,
        pending_live_analysis: false,
        generated_at: new Date().toISOString(),
      },
      manifest: {
        manifest_id: 'man_1',
        repo_id: 'repo_1',
        snapshot_id: 'snap_1234',
        task_id: 'task_abc123',
        profile: 'balanced',
        included_block_ids: ['blk_file_1'],
        omitted_block_ids: [],
        deduplicated_evidence_count: 0,
      },
      budget: {
        tokenizer_name: 'heuristic_code_v1',
        tokenizer_version: '0.11.0',
        count_method: 'heuristic_code_chars_lexical',
        exact_or_estimated: 'estimated',
        target_model: 'generic',
        requested_budget: 1024,
        effective_budget: 921,
        counted_tokens: 340,
        safety_margin_pct: 10.0,
        budget_compliant: true,
        required_minimum_budget: 90,
        payload_bytes: 1200,
        budget_scope: 'serialized_payload_only',
        envelope_overhead_note: 'Payload only',
        omitted_sections: [],
        omitted_candidates: 0,
        truncated: false,
        completeness: 1.0,
      },
      trust_boundary: {
        untrusted_data_notice: 'Untrusted data',
        injection_signals_detected: 0,
        injection_signal_notes: [],
        redacted_secrets_count: 0,
        redaction_provenance_note: 'Redaction note',
      },
      blocks: [
        {
          block_id: 'blk_file_1',
          block_type: 'file',
          scope: 'backend/repodna/performance/cache.py',
          snapshot_id: 'snap_1234',
          content_hash: 'h1',
          priority: 88,
          required: false,
          estimated_tokens: 120,
          evidence_ids: ['ev_cache_1'],
          payload: {
            file_id: 'backend/repodna/performance/cache.py',
            score: 48.5,
            confidence: 'high',
            symbols: ['def evict_lru()'],
            why: 'Exact AST symbol match: evict_lru',
          },
        },
      ],
      evidence: [
        {
          evidence_id: 'ev_cache_1',
          repo_id: 'repo_1',
          snapshot_id: 'snap_1234',
          revision: 'WORKING_TREE',
          file_path: 'backend/repodna/performance/cache.py',
          line_start: 10,
          line_end: 20,
          evidence_type: 'symbol_definition',
          symbol_name: 'evict_lru',
          content_hash: 'abc123',
          redacted: false,
          snippet: 'def evict_lru(): pass',
          capability_level: 'FULL_AST',
          status: 'VERIFIED',
          staleness_reason: 'FRESH',
          confidence_reason: 'AST definition',
        },
      ],
      known_unknowns: [],
      suggested_next_inspections: [],
      coverage_summary: {},
      limitations: [],
      rendered_markdown: '# Context Pack',
    });

    render(<AgentIntelligenceWorkstationView analysisId="an_1" repoName="RepoDNA" />);

    fireEvent.change(screen.getByTestId('agent-task-input'), {
      target: { value: 'Find cache eviction logic' },
    });
    fireEvent.click(screen.getByTestId('agent-compile-context-btn'));

    await waitFor(() => {
      expect(screen.getByTestId('agent-intent-badge')).toHaveTextContent('PERFORMANCE');
    });
    expect(screen.getByTestId('agent-tokenizer-badge')).toHaveTextContent('ESTIMATED');
    expect(screen.getByText('backend/repodna/performance/cache.py')).toBeInTheDocument();
  });

  it('switches to preflight, patch, postflight, and diagnostics sections cleanly', async () => {
    vi.spyOn(client, 'fetchAgentPreflight').mockResolvedValue({
      schema_version: '0.11.0',
      freshness: {
        repo_id: 'repo_1',
        repository: 'RepoDNA',
        snapshot_id: 'snap_1',
        revision: 'WORKING_TREE',
        core_freshness: 'fresh',
        quality_freshness: 'fresh',
        live_session_active: false,
        pending_live_analysis: false,
        generated_at: new Date().toISOString(),
      },
      relevant_architectural_boundaries: [],
      directly_affected_modules: ['b.py'],
      transitively_affected_modules: [],
      verified_impacted_symbols: [],
      candidate_impacted_symbols: [],
      related_tests: [],
      existing_quality_findings: [],
      current_architectural_risks: [],
      hypothetical_risks: [
        {
          risk_id: 'hyp_1',
          category: 'hypothetical_circular_dependency',
          severity: 'high',
          is_hypothetical: true,
          description: 'Hypothetical cycle risk',
          involved_modules: ['a.py', 'b.py'],
          evidence_ids: [],
        },
      ],
      suggested_verification_targets: [],
      evidence: [],
      coverage_limitations: [],
      trust_boundary: {
        untrusted_data_notice: 'Untrusted',
        injection_signals_detected: 0,
        injection_signal_notes: [],
        redacted_secrets_count: 0,
        redaction_provenance_note: '',
      },
    });

    vi.spyOn(client, 'fetchAgentPostflight').mockResolvedValue({
      schema_version: '0.11.0',
      verdict: 'PASS',
      verdict_scope_disclaimer: 'Static checks only; does not execute repository tests.',
      repo_id: 'repo_1',
      before_snapshot_id: 'snap_0',
      after_snapshot_id: 'snap_1',
      freshness: {
        repo_id: 'repo_1',
        repository: 'RepoDNA',
        snapshot_id: 'snap_1',
        revision: 'WORKING_TREE',
        core_freshness: 'fresh',
        quality_freshness: 'fresh',
        live_session_active: false,
        pending_live_analysis: false,
        generated_at: new Date().toISOString(),
      },
      actual_changed_files: ['a.py'],
      actual_changed_symbols: [],
      added_dependency_edges: [],
      removed_dependency_edges: [],
      new_cycles: [],
      resolved_cycles: [],
      contract_regressions: [],
      quality_regressions: [],
      resolved_quality_findings: [],
      test_relationship_changes: [],
      coverage_delta: {},
      unexpected_affected_modules: [],
      intent_vs_actual: {},
      stale_evidence_ids: [],
      limitations: [],
      trust_boundary: {
        untrusted_data_notice: 'Untrusted',
        injection_signals_detected: 0,
        injection_signal_notes: [],
        redacted_secrets_count: 0,
        redaction_provenance_note: '',
      },
    });

    vi.spyOn(client, 'fetchAgentDiagnostics').mockResolvedValue({
      schema_version: '0.11.0',
      telemetry_enabled: true,
      external_analytics_enabled: false,
      total_invocations: 5,
      avg_latency_ms: 14.2,
      p95_latency_ms: 28.0,
      total_response_bytes: 4096,
      total_counted_payload_tokens: 900,
      cache_hits: 3,
      cache_misses: 2,
      evidence_validated_total: 4,
      stale_evidence_rejected_total: 1,
      operations_breakdown: { task_context: 5 },
      privacy_notice: 'Local-first numeric metrics only.',
    });

    render(<AgentIntelligenceWorkstationView analysisId="an_1" repoName="RepoDNA" />);

    fireEvent.click(screen.getByTestId('agent-section-preflight'));
    fireEvent.click(screen.getByTestId('agent-run-preflight-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('agent-preflight-result')).toHaveTextContent('HYPOTHETICAL');
    });

    fireEvent.click(screen.getByTestId('agent-section-postflight'));
    fireEvent.click(screen.getByTestId('agent-run-postflight-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('agent-postflight-result')).toHaveTextContent('PASS');
    });

    fireEvent.click(screen.getByTestId('agent-section-diagnostics'));
    await waitFor(() => {
      expect(screen.getByTestId('agent-diagnostics-panel')).toHaveTextContent('DISABLED');
    });
  });
});
