// Typed models for RepoDNA v0.13.0 Multi-Repository Workspace Intelligence

export interface RepositorySnapshotRef {
  repository_id: string;
  alias: string;
  display_name: string;
  canonical_path: string;
  status: string;
  snapshot_id: string | null;
  commit_sha: string | null;
  is_dirty: boolean;
  is_worktree: boolean;
  remote_url: string | null;
  languages: string[];
  total_files: number;
  health_score: number | null;
  health_grade: string | null;
  error_message: string | null;
  reused_from_cache: boolean;
  duration_ms: number;
}

export interface WorkspaceSnapshot {
  workspace_id: string;
  workspace_snapshot_id: string;
  manifest_fingerprint: string;
  policy_fingerprint: string;
  consistency_status: string;
  consistency_note: string;
  created_at: string;
  repositories: RepositorySnapshotRef[];
  available_count: number;
  missing_or_failed_count: number;
}

export interface CrossRepositoryEdge {
  edge_id: string;
  source_repository_id: string;
  source_alias: string;
  target_repository_id: string;
  target_alias: string;
  source_symbol_or_file: string;
  target_symbol_or_file: string;
  kind: string;
  resolution_status: string;
  confidence: number;
  evidence: string[];
  snapshot_vector_id: string;
  note: string;
}

export interface WorkspaceCycle {
  cycle_id: string;
  repository_aliases: string[];
  repository_ids: string[];
  verified_only: boolean;
  edge_ids: string[];
}

export interface WorkspaceTopologyGraph {
  workspace_id: string;
  nodes: Array<Record<string, unknown>>;
  edges: CrossRepositoryEdge[];
  verified_cycles: WorkspaceCycle[];
  candidate_cycles: WorkspaceCycle[];
  coverage_note: string;
}

export interface ServiceIdentity {
  service_id: string;
  repository_id: string;
  repository_alias: string;
  name: string;
  language: string;
  framework: string;
  entry_points: string[];
  provided_endpoints: Array<{
    endpoint_id: string;
    method: string;
    path: string;
    source_file: string;
    line: number;
  }>;
  consumed_endpoints: Array<{
    endpoint_id: string;
    method: string;
    path: string;
    source_file: string;
    line: number;
  }>;
  contract_ids: string[];
  config_references: string[];
  confidence: number;
  limitations: string[];
}

export interface ContractOperation {
  path: string;
  method: string;
  operation_id: string | null;
  required_params: string[];
  optional_params: string[];
  request_required_props: string[];
  request_props: Record<string, string>;
  response_statuses: string[];
}

export interface ContractDefinition {
  contract_id: string;
  format: string;
  support_status: string;
  title: string;
  version: string;
  repository_id: string;
  repository_alias: string;
  file_path: string;
  fingerprint: string;
  operations: ContractOperation[];
  limitations: string[];
}

export interface WorkspacePolicyFinding {
  rule_id: string;
  kind: string;
  severity: string;
  verdict: string;
  message: string;
  source_alias: string | null;
  target_alias: string | null;
  evidence: string[];
}

export interface WorkspacePolicyReport {
  workspace_id: string;
  verdict: string;
  findings: WorkspacePolicyFinding[];
  evaluated_rules: number;
  incomplete_reason: string | null;
}

export interface VersionConstraintFinding {
  source_repository_id: string;
  source_alias: string;
  target_repository_id: string | null;
  target_alias: string | null;
  ecosystem: string;
  package_name: string;
  declared_constraint: string;
  provider_version: string | null;
  status: string;
  reason: string;
  evidence: string[];
}

export interface WorkspaceAnalysisResult {
  schema_version: string;
  workspace_id: string;
  workspace_name: string;
  snapshot: WorkspaceSnapshot;
  packages: Array<{
    package_key: string;
    ecosystem: string;
    name: string;
    version: string | null;
    repository_alias: string;
    manifest_file: string;
  }>;
  version_findings: VersionConstraintFinding[];
  services: ServiceIdentity[];
  contracts: ContractDefinition[];
  topology: WorkspaceTopologyGraph;
  policy_report: WorkspacePolicyReport;
  duration_ms: number;
  reused_repositories: number;
  recomputed_repositories: number;
  limitations: string[];
}

export interface WorkspaceImpactItem {
  repository_id: string;
  repository_alias: string;
  impact_level: string;
  hop_distance: number;
  via_edge_ids: string[];
  candidate_symbols: string[];
  related_tests: string[];
  evidence: string[];
}

export interface WorkspaceImpactReport {
  workspace_id: string;
  changed_repository_id: string;
  changed_alias: string;
  changed_targets: string[];
  direct_impacts: WorkspaceImpactItem[];
  transitive_impacts: WorkspaceImpactItem[];
  compatibility_findings: Array<{
    finding_id: string;
    provider_alias: string;
    endpoint: string;
    change_type: string;
    classification: string;
    message: string;
    limitation: string;
  }>;
  truncated: boolean;
  limitations: string[];
}

export interface WorkspaceContextBlock {
  block_id: string;
  repository_id: string;
  repository_alias: string;
  category: string;
  title: string;
  content: string;
  estimated_tokens: number;
  evidence: string[];
}

export interface WorkspaceContextPack {
  workspace_id: string;
  workspace_snapshot_id: string;
  task: string;
  token_budget: number;
  used_tokens: number;
  tokenizer_mode: string;
  blocks: WorkspaceContextBlock[];
  omitted_count: number;
  limitations: string[];
}

export interface WorkspaceFreshnessResponse {
  workspace_id: string;
  workspace_snapshot_id: string;
  consistency_status: string;
}
