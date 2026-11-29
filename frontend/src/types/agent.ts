export interface FreshnessMetadata {
  repo_id: string;
  repository: string;
  snapshot_id: string;
  revision: string;
  core_freshness: string;
  quality_freshness: string;
  live_session_active: boolean;
  pending_live_analysis: boolean;
  generated_at: string;
}

export interface TrustBoundaryMetadata {
  untrusted_data_notice: string;
  injection_signals_detected: number;
  injection_signal_notes: string[];
  redacted_secrets_count: number;
  redaction_provenance_note: string;
}

export interface ContextBudget {
  tokenizer_name: string;
  tokenizer_version: string;
  count_method: string;
  exact_or_estimated: 'exact' | 'estimated';
  target_model: string;
  requested_budget: number;
  effective_budget: number;
  counted_tokens: number;
  safety_margin_pct: number;
  budget_compliant: boolean;
  required_minimum_budget: number;
  payload_bytes: number;
  budget_scope: string;
  envelope_overhead_note: string;
  omitted_sections: string[];
  omitted_candidates: number;
  truncated: boolean;
  completeness: number;
}

export interface AgentTask {
  task_id: string;
  raw_text: string;
  normalized_text: string;
  language_detected: string;
  intent: string;
  intent_confidence: number;
  intent_reason: string;
  classification_method: string;
  explicit_file_paths: string[];
  symbol_names: string[];
  search_terms: string[];
}

export interface ContextBlock {
  block_id: string;
  block_type: string;
  scope: string;
  snapshot_id: string;
  content_hash: string;
  priority: number;
  required: boolean;
  estimated_tokens: number;
  evidence_ids: string[];
  payload: Record<string, unknown>;
}

export interface AgentEvidenceReference {
  evidence_id: string;
  repo_id: string;
  snapshot_id: string;
  revision: string;
  file_path: string;
  line_start: number;
  line_end: number;
  evidence_type: string;
  symbol_name?: string | null;
  content_hash: string;
  redacted: boolean;
  redacted_snippet_hash?: string | null;
  snippet: string;
  capability_level: string;
  status: 'VERIFIED' | 'STALE' | 'UNAVAILABLE' | 'PARTIAL' | 'INVALID';
  staleness_reason: string;
  confidence_reason: string;
}

export interface ContextManifest {
  manifest_id: string;
  repo_id: string;
  snapshot_id: string;
  task_id: string;
  profile: string;
  included_block_ids: string[];
  omitted_block_ids: string[];
  deduplicated_evidence_count: number;
  continuation_cursor?: string | null;
}

export interface ContextPack {
  schema_version: string;
  task: AgentTask;
  freshness: FreshnessMetadata;
  manifest: ContextManifest;
  budget: ContextBudget;
  trust_boundary: TrustBoundaryMetadata;
  blocks: ContextBlock[];
  evidence: AgentEvidenceReference[];
  known_unknowns: string[];
  suggested_next_inspections: string[];
  coverage_summary: Record<string, unknown>;
  limitations: string[];
  rendered_markdown: string;
}

export interface RepositoryMapSymbol {
  symbol_id: string;
  name: string;
  qualified_name: string;
  kind: string;
  signature: string;
  line_start: number;
  line_end: number;
  evidence_id?: string | null;
}

export interface RepositoryMapModule {
  file_id: string;
  language: string;
  lines_code: number;
  fan_in: number;
  fan_out: number;
  is_entrypoint: boolean;
  is_hub: boolean;
  in_cycle: boolean;
  layer?: string | null;
  relevance_score: number;
  exported_symbols: RepositoryMapSymbol[];
  key_dependencies: string[];
  related_tests: string[];
  quality_signals: string[];
}

export interface RepositoryMap {
  schema_version: string;
  mode: string;
  freshness: FreshnessMetadata;
  supported_languages: string[];
  partial_static_languages: string[];
  unsupported_languages: string[];
  entrypoints: string[];
  architectural_boundaries: string[];
  modules: RepositoryMapModule[];
  evidence: AgentEvidenceReference[];
  budget: ContextBudget;
  coverage_limitations: string[];
  trust_boundary: TrustBoundaryMetadata;
}

export interface ContextExpansionResponse {
  schema_version: string;
  target_type: string;
  target_id: string;
  status: string;
  freshness: FreshnessMetadata;
  budget: ContextBudget;
  trust_boundary: TrustBoundaryMetadata;
  blocks: ContextBlock[];
  evidence: AgentEvidenceReference[];
  message: string;
}

export interface HypotheticalRisk {
  risk_id: string;
  category: string;
  severity: string;
  is_hypothetical: boolean;
  description: string;
  involved_modules: string[];
  evidence_ids: string[];
}

export interface ImpactPlan {
  schema_version: string;
  freshness: FreshnessMetadata;
  relevant_architectural_boundaries: string[];
  directly_affected_modules: string[];
  transitively_affected_modules: string[];
  verified_impacted_symbols: Array<Record<string, unknown>>;
  candidate_impacted_symbols: Array<Record<string, unknown>>;
  related_tests: string[];
  existing_quality_findings: Array<Record<string, unknown>>;
  current_architectural_risks: Array<Record<string, unknown>>;
  hypothetical_risks: HypotheticalRisk[];
  suggested_verification_targets: string[];
  evidence: AgentEvidenceReference[];
  coverage_limitations: string[];
  trust_boundary: TrustBoundaryMetadata;
}

export interface PatchFileChange {
  file_path: string;
  old_path?: string | null;
  change_type: string;
  added_lines: number;
  deleted_lines: number;
  hunk_count: number;
  added_symbols: string[];
  removed_symbols: string[];
  potential_signature_changes: string[];
  added_imports: string[];
  removed_imports: string[];
  projection_applied: boolean;
  projection_error?: string | null;
}

export interface PatchInspectionReport {
  schema_version: string;
  freshness: FreshnessMetadata;
  hypothetical_snapshot_id: string;
  read_only_guarantee: boolean;
  patch_bytes: number;
  total_files: number;
  total_hunks: number;
  total_added_lines: number;
  total_deleted_lines: number;
  file_changes: PatchFileChange[];
  unsupported_files: string[];
  rejected_paths: string[];
  relevant_architectural_constraints: string[];
  relevant_quality_risks: string[];
  hypothetical_risks: HypotheticalRisk[];
  limitations: string[];
  trust_boundary: TrustBoundaryMetadata;
}

export interface VerificationResult {
  schema_version: string;
  verdict: 'PASS' | 'WARNING' | 'FAIL' | 'INCONCLUSIVE';
  verdict_scope_disclaimer: string;
  repo_id: string;
  before_snapshot_id?: string | null;
  after_snapshot_id: string;
  freshness: FreshnessMetadata;
  actual_changed_files: string[];
  actual_changed_symbols: string[];
  added_dependency_edges: Array<[string, string]>;
  removed_dependency_edges: Array<[string, string]>;
  new_cycles: string[][];
  resolved_cycles: string[][];
  contract_regressions: Array<Record<string, unknown>>;
  quality_regressions: Array<Record<string, unknown>>;
  resolved_quality_findings: Array<Record<string, unknown>>;
  test_relationship_changes: string[];
  coverage_delta: Record<string, unknown>;
  unexpected_affected_modules: string[];
  intent_vs_actual: Record<string, unknown>;
  stale_evidence_ids: string[];
  limitations: string[];
  trust_boundary: TrustBoundaryMetadata;
}

export interface EvidenceVerificationResult {
  schema_version: string;
  evidence_id: string;
  status: 'VERIFIED' | 'STALE' | 'UNAVAILABLE' | 'PARTIAL' | 'INVALID';
  freshness: FreshnessMetadata;
  evidence?: AgentEvidenceReference | null;
  details: string;
  semantic_disclaimer: string;
}

export interface AgentTelemetrySummary {
  schema_version: string;
  telemetry_enabled: boolean;
  external_analytics_enabled: boolean;
  total_invocations: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  total_response_bytes: number;
  total_counted_payload_tokens: number;
  cache_hits: number;
  cache_misses: number;
  evidence_validated_total: number;
  stale_evidence_rejected_total: number;
  operations_breakdown: Record<string, number>;
  privacy_notice: string;
}
