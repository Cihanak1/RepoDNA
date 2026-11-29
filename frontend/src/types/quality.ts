export type QualityConfidence = 'high' | 'medium' | 'low' | 'unknown';
export type FindingStatus = 'ACTIVE' | 'ACKNOWLEDGED' | 'RESOLVED' | 'SUPPRESSED' | 'UNKNOWN';
export type FindingCategory =
  | 'complexity'
  | 'duplication'
  | 'unused_code'
  | 'test_gap'
  | 'security_signal'
  | 'coupling'
  | 'coverage';

export interface ComplexityContributor {
  construct_kind: string;
  line: number;
  cyclomatic_delta: number;
  nesting_depth: number;
  nesting_weighted_delta: number;
}

export interface SymbolComplexityMetric {
  symbol_id: string;
  symbol_name: string;
  qualified_name: string | null;
  file_path: string;
  language: string;
  line_start: number;
  line_end: number;
  cyclomatic_complexity: number | null;
  nesting_weighted_complexity: number | null;
  max_nesting_depth: number | null;
  logical_sloc: number | null;
  function_length: number;
  parameter_count: number | null;
  branch_count: number | null;
  return_count: number | null;
  methodology: string;
  capability: 'supported' | 'partial' | 'unsupported';
  has_syntax_error: boolean;
  contributors: ComplexityContributor[];
  evidence_id: string | null;
}

export interface CloneLocation {
  file_path: string;
  line_start: number;
  line_end: number;
  token_start: number;
  token_count: number;
  language: string;
  evidence_id: string | null;
}

export interface CloneGroup {
  clone_group_id: string;
  clone_type: 'type_1_exact' | 'type_2_normalized';
  language: string;
  occurrence_count: number;
  token_count: number;
  normalized_fingerprint: string;
  confidence: QualityConfidence;
  locations: CloneLocation[];
  exclusion_reason: string | null;
  explanation: string;
}

export interface UnusedCodeCandidate {
  candidate_id: string;
  symbol_id: string | null;
  symbol_name: string;
  qualified_name: string | null;
  file_path: string;
  language: string;
  line_start: number;
  line_end: number;
  category: string;
  incoming_reference_count: number;
  applicable_exclusions: string[];
  analysis_scope: string;
  confidence: QualityConfidence;
  evidence_id: string | null;
  explanation: string;
  known_limitations: string[];
}

export interface TestMappingEntry {
  production_file: string;
  production_symbol_id: string | null;
  production_symbol_name: string | null;
  language: string;
  relationship_kind:
    | 'direct_static_reference'
    | 'indirect_static_reference'
    | 'naming_candidate'
    | 'no_observed_relationship'
    | 'unknown_unsupported';
  mapped_test_files: string[];
  mapped_test_symbols: string[];
  ecosystems_detected: string[];
  confidence: QualityConfidence;
  explanation: string;
}

export interface QualityFinding {
  finding_id: string;
  rule_id: string;
  rule_version: string;
  category: FindingCategory;
  severity: 'critical' | 'warning' | 'info';
  confidence: QualityConfidence;
  language: string;
  symbol_id: string | null;
  symbol_name: string | null;
  file_path: string;
  line_start: number;
  line_end: number;
  evidence_ids: string[];
  explanation: string;
  metric_values: Record<string, unknown>;
  snapshot_identity: string | null;
  ruleset_fingerprint: string;
  coverage_status: string;
  suggested_action: string;
  status: FindingStatus;
  suppression_reason: string | null;
}

export interface TechnicalDebtItem {
  file_path: string;
  symbol_name: string | null;
  language: string;
  debt_index: number;
  contributing_signals: string[];
  finding_ids: string[];
  suggested_action: string;
}

export interface TechnicalDebtSummary {
  methodology: string;
  formula: string;
  total_debt_index: number;
  coverage_pct: number;
  confidence: QualityConfidence;
  limitations: string[];
  hotspots: TechnicalDebtItem[];
}

export interface QualityOverviewResponse {
  schema_version: number;
  engine_version: string;
  analysis_id: string;
  repo_name: string;
  snapshot_identity: string | null;
  ruleset_fingerprint: string;
  cache_hit: boolean;
  duration_ms: number;
  supported_files_count: number;
  unsupported_files_count: number;
  syntax_error_files_count: number;
  total_findings: number;
  active_findings: number;
  suppressed_findings: number;
  severity_distribution: { critical: number; warning: number; info: number };
  category_distribution: Record<string, number>;
  complexity_hotspots: SymbolComplexityMetric[];
  duplicates_summary: {
    total_clone_groups: number;
    total_duplicated_locations: number;
    total_duplicated_tokens: number;
    incomplete_coverage: boolean;
    top_groups: CloneGroup[];
  };
  unused_candidates_count: number;
  security_signals_count: number;
  test_mapping_summary: {
    total_test_files: number;
    total_production_files: number;
    direct_mapped_count: number;
    indirect_mapped_count: number;
    naming_candidate_count: number;
    no_observed_relationship_count: number;
    unknown_unsupported_count: number;
    ecosystems_detected: string[];
    disclosure: string;
  };
  technical_debt: TechnicalDebtSummary;
  language_capabilities: Array<Record<string, unknown>>;
  phase_durations_ms: Record<string, number>;
  limitations: string[];
}

export interface PaginatedResponse<T> {
  analysis_id: string;
  total: number;
  offset: number;
  limit: number;
  items: T[];
  disclosure?: string;
  incomplete_coverage?: boolean;
  incomplete_reason?: string | null;
}

export interface SymbolImpactItem {
  symbol_name: string;
  qualified_name: string | null;
  file_path: string;
  language: string;
  change_kind: string;
  is_potential_breaking: boolean;
  breaking_reason: string | null;
  verified_impacted_files: string[];
  candidate_impacted_files: string[];
  complexity_before: number | null;
  complexity_after: number | null;
  explanation: string;
}

export interface SymbolImpactReport {
  before_snapshot_identity: string | null;
  after_snapshot_identity: string | null;
  total_changes: number;
  potential_breaking_count: number;
  coverage_loss_detected: boolean;
  items: SymbolImpactItem[];
  summary_text: string;
}
