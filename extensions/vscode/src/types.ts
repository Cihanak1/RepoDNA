/**
 * Shared TypeScript contracts for RepoDNA VS Code Extension (Ecosystem Protocol v1.0).
 */

export const CLIENT_PROTOCOL_VERSION = '1.0';

export interface EcosystemHandshake {
  service: string;
  product_version: string;
  protocol_version: string;
  min_protocol_version: string;
  compatible: boolean;
  compatibility_message: string;
  read_only: boolean;
  local_first: boolean;
  zero_execution: boolean;
  mcp_tool_count: number;
  auth_required?: boolean;
  instance_proof?: string | null;
  capabilities: Record<string, unknown>;
}

export interface FileNodeDTO {
  id: string;
  language: string;
  lines_code: number;
  fan_in: number;
  fan_out: number;
  instability: number;
  is_hub: boolean;
  in_cycle: boolean;
  imports_internal: string[];
  imported_by: string[];
}

export interface AnalysisResultDTO {
  analysis_id: string;
  repo_name: string;
  total_files: number;
  total_lines_code: number;
  files: FileNodeDTO[];
  cycles: Array<{ id: string; nodes: string[] }>;
  health_report: {
    overall_score: number | null;
    grade: string;
    confidence: string;
    findings: Array<{
      rule_id: string;
      severity: string;
      title: string;
      remediation: string;
      affected_files: string[];
    }>;
  };
}

export interface QualityFindingDTO {
  finding_id: string;
  rule_id: string;
  category: string;
  severity: string;
  confidence: string;
  file_path: string;
  line_start: number;
  line_end: number;
  symbol_name?: string | null;
  explanation: string;
  status: string;
}

export interface AgentContextPackDTO {
  task: {
    task_id: string;
    intent: string;
    intent_confidence: number;
    classification_method: string;
  };
  freshness: {
    snapshot_id: string;
    revision: string;
  };
  budget: {
    tokenizer_name: string;
    exact_or_estimated: 'exact' | 'estimated';
    requested_budget: number;
    counted_tokens: number;
    budget_compliant: boolean;
  };
  blocks: Array<{
    block_id: string;
    block_type: string;
    scope: string;
    payload: Record<string, unknown>;
  }>;
  rendered_markdown: string;
}

export interface WorkspaceState {
  folderUri: string;
  folderPath: string;
  generation: number;
  analysisId: string | null;
  analysis: AnalysisResultDTO | null;
  qualityFindings: QualityFindingDTO[];
  lastContextPack: AgentContextPackDTO | null;
  liveSessionId: string | null;
  liveSessionOwnedByExtension: boolean;
  liveFreshness: string;
  qualityFreshness: string;
  lastError: string | null;
}
