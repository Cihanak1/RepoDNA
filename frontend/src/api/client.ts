import type {
  CloneGroup,
  PaginatedResponse,
  QualityFinding,
  QualityOverviewResponse,
  SymbolComplexityMetric,
  SymbolImpactReport,
  TestMappingEntry,
  UnusedCodeCandidate,
} from '../types/quality';
import type {
  HistoricalCommitsResponse,
  HistoricalDiffResult,
  HistoricalEvidenceBlobResponse,
  HistoricalSnapshot,
  TimelineResult,
} from '../types/history';
import type { RefactoringAdvisorReport } from '../types/advisor';
import type {
  LiveAlert,
  LiveAlertsResponse,
  LiveSessionCreateRequest,
  LiveSessionInfo,
  LiveSnapshotResponse,
  LiveTimelineResponse,
} from '../types/live';
import type {
  AgentContextResponse,
  AnalysisResult,
  ArchitectureContract,
  CacheStatsReport,
  DirectoryBrowseResponse,
  EvidenceLedgerResponse,
  EvidenceReference,
  GuardianReport,
  HealthCheckResponse,
  PerformanceMetrics,
  RepositoryPassport,
  RepositoryPassportV2,
  ScanProgress,
  ScanRequest,
  SearchResponse,
  SymbolQueryResponse,
  SymbolTraceResult,
} from '../types/repodna';

const API_BASE = '/api';

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(code: string, message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }
}

async function handleResponse<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let code = 'HTTP_ERROR';
    let message = `Request failed with status ${resp.status}`;
    try {
      const data = await resp.json();
      if (data?.detail && typeof data.detail === 'object') {
        code = data.detail.code || code;
        message = data.detail.message || message;
      } else if (typeof data?.detail === 'string') {
        message = data.detail;
      }
    } catch {
      // fallback
    }
    throw new ApiError(code, message, resp.status);
  }
  return resp.json() as Promise<T>;
}

export async function fetchBackendHealth(): Promise<HealthCheckResponse> {
  const resp = await fetch(`${API_BASE}/health`);
  return handleResponse<HealthCheckResponse>(resp);
}

export async function startAsyncScanJob(request: ScanRequest): Promise<ScanProgress> {
  const resp = await fetch(`${API_BASE}/jobs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  return handleResponse<ScanProgress>(resp);
}

export async function fetchJobProgress(jobId: string): Promise<ScanProgress> {
  const resp = await fetch(`${API_BASE}/jobs/${encodeURIComponent(jobId)}`);
  return handleResponse<ScanProgress>(resp);
}

export async function cancelScanJob(jobId: string): Promise<ScanProgress> {
  const resp = await fetch(`${API_BASE}/jobs/${encodeURIComponent(jobId)}/cancel`, {
    method: 'POST',
  });
  return handleResponse<ScanProgress>(resp);
}

export async function fetchJobResult(jobId: string): Promise<AnalysisResult> {
  const resp = await fetch(`${API_BASE}/jobs/${encodeURIComponent(jobId)}/result`);
  return handleResponse<AnalysisResult>(resp);
}

export async function fetchJobResultWithRetry(
  jobId: string,
  options?: { maxRetries?: number; baseDelayMs?: number }
): Promise<AnalysisResult> {
  const maxRetries = options?.maxRetries ?? 5;
  const baseDelayMs = options?.baseDelayMs ?? 80;

  let attempt = 0;
  while (true) {
    try {
      return await fetchJobResult(jobId);
    } catch (err) {
      const isTransientNotReady =
        err instanceof ApiError &&
        (err.status === 409 || err.code === 'RESULT_NOT_READY');

      if (!isTransientNotReady || attempt >= maxRetries) {
        throw err;
      }

      const backoffMs = baseDelayMs * Math.pow(2, attempt);
      attempt += 1;
      await new Promise<void>((resolve) => window.setTimeout(resolve, backoffMs));
    }
  }
}

export async function runSyncScan(request: ScanRequest): Promise<AnalysisResult> {
  const resp = await fetch(`${API_BASE}/scan`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  return handleResponse<AnalysisResult>(resp);
}

export async function browseDirectories(path?: string): Promise<DirectoryBrowseResponse> {
  const qs = path ? `?path=${encodeURIComponent(path)}` : '';
  const resp = await fetch(`${API_BASE}/fs/browse${qs}`);
  return handleResponse<DirectoryBrowseResponse>(resp);
}

export function getExportUrl(analysisId: string, format: 'json' | 'html'): string {
  return `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/export/${format}`;
}

export async function fetchRepositoryPassport(
  analysisId: string,
  maxModules: number = 150
): Promise<RepositoryPassport> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/passport?max_modules=${maxModules}`
  );
  return handleResponse<RepositoryPassport>(resp);
}

export async function fetchArchitectureContract(path: string = '.'): Promise<ArchitectureContract | null> {
  try {
    const resp = await fetch(`${API_BASE}/contract?path=${encodeURIComponent(path)}`);
    if (resp.status === 404) return null;
    return await handleResponse<ArchitectureContract>(resp);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

export async function assessPRGuardian(params: {
  target: string;
  base_ref: string;
  head_ref: string;
  mode?: string;
}): Promise<GuardianReport> {
  const resp = await fetch(`${API_BASE}/guardian/assess`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  return handleResponse<GuardianReport>(resp);
}

// ----------------------------------------------------------------------------
// Repository Brain API Calls (v0.5.0)
// ----------------------------------------------------------------------------

export async function searchBrainCode(
  analysisId: string,
  params: {
    query: string;
    limit?: number;
    kind?: string;
    path_filter?: string;
    language?: string;
  }
): Promise<SearchResponse> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/brain/search`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  return handleResponse<SearchResponse>(resp);
}

export async function fetchBrainSymbols(
  analysisId: string,
  params?: {
    name?: string;
    kind?: string;
    language?: string;
    file_path?: string;
    container?: string;
    limit?: number;
  }
): Promise<SymbolQueryResponse> {
  const qs = new URLSearchParams();
  if (params?.name) qs.set('name', params.name);
  if (params?.kind) qs.set('kind', params.kind);
  if (params?.language) qs.set('language', params.language);
  if (params?.file_path) qs.set('file_path', params.file_path);
  if (params?.container) qs.set('container', params.container);
  if (params?.limit) qs.set('limit', String(params.limit));

  const queryStr = qs.toString() ? `?${qs.toString()}` : '';
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/brain/symbols${queryStr}`
  );
  return handleResponse<SymbolQueryResponse>(resp);
}

export async function traceBrainSymbol(
  analysisId: string,
  symbolId: string
): Promise<SymbolTraceResult> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/brain/symbols/${encodeURIComponent(symbolId)}/trace`
  );
  return handleResponse<SymbolTraceResult>(resp);
}

export async function fetchBrainEvidence(
  analysisId: string,
  params?: {
    evidence_id?: string;
    file_path?: string;
    symbol_name?: string;
    evidence_type?: string;
    check_staleness?: boolean;
    limit?: number;
  }
): Promise<EvidenceLedgerResponse> {
  const qs = new URLSearchParams();
  if (params?.evidence_id) qs.set('evidence_id', params.evidence_id);
  if (params?.file_path) qs.set('file_path', params.file_path);
  if (params?.symbol_name) qs.set('symbol_name', params.symbol_name);
  if (params?.evidence_type) qs.set('evidence_type', params.evidence_type);
  if (params?.check_staleness !== undefined) qs.set('check_staleness', String(params.check_staleness));
  if (params?.limit) qs.set('limit', String(params.limit));

  const queryStr = qs.toString() ? `?${qs.toString()}` : '';
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/brain/evidence${queryStr}`
  );
  return handleResponse<EvidenceLedgerResponse>(resp);
}

export async function fetchBrainEvidenceItem(
  analysisId: string,
  evidenceId: string,
  checkStaleness: boolean = true
): Promise<EvidenceReference> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/brain/evidence/${encodeURIComponent(evidenceId)}?check_staleness=${checkStaleness}`
  );
  return handleResponse<EvidenceReference>(resp);
}

export async function buildBrainContext(
  analysisId: string,
  params: {
    mode?: string;
    query?: string;
    target_files?: string[];
    max_tokens?: number;
    max_chars?: number;
    minimal_contract?: boolean;
  }
): Promise<AgentContextResponse> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/brain/context`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  return handleResponse<AgentContextResponse>(resp);
}

export async function fetchRepositoryPassportV2(
  analysisId: string,
  maxModules: number = 150
): Promise<RepositoryPassportV2> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/passport/v2?max_modules=${maxModules}`
  );
  return handleResponse<RepositoryPassportV2>(resp);
}

export async function validatePassportJson(manifestJson: string): Promise<{
  valid: boolean;
  schema_version: string;
  repo_name: string;
  git_revision: string;
  primary_languages: string[];
  violations: string[];
}> {
  const resp = await fetch(`${API_BASE}/passport/validate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ manifest_json: manifestJson }),
  });
  return handleResponse<{
    valid: boolean;
    schema_version: string;
    repo_name: string;
    git_revision: string;
    primary_languages: string[];
    violations: string[];
  }>(resp);
}

export async function migratePassportV1ToV2(manifestJson: string): Promise<RepositoryPassportV2> {
  const resp = await fetch(`${API_BASE}/passport/migrate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ manifest_json: manifestJson }),
  });
  return handleResponse<RepositoryPassportV2>(resp);
}

export async function fetchHistoricalCommits(
  analysisId: string,
  limit: number = 50,
  offset: number = 0
): Promise<HistoricalCommitsResponse> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/history/commits?limit=${limit}&offset=${offset}`
  );
  return handleResponse<HistoricalCommitsResponse>(resp);
}

export async function fetchHistoricalSnapshot(
  analysisId: string,
  commitSha: string,
  useCache: boolean = true
): Promise<HistoricalSnapshot> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/history/snapshots`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ commit_sha: commitSha, use_cache: useCache }),
    }
  );
  return handleResponse<HistoricalSnapshot>(resp);
}

export async function fetchHistoricalDiff(
  analysisId: string,
  baseCommitSha: string,
  headCommitSha: string
): Promise<HistoricalDiffResult> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/history/diff`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        base_commit_sha: baseCommitSha,
        head_commit_sha: headCommitSha,
      }),
    }
  );
  return handleResponse<HistoricalDiffResult>(resp);
}

export async function fetchHistoricalTimeline(
  analysisId: string,
  limit: number = 30,
  commits?: string[]
): Promise<TimelineResult> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/history/timeline`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ limit, commits }),
    }
  );
  return handleResponse<TimelineResult>(resp);
}

export async function fetchHistoricalEvidenceBlob(
  analysisId: string,
  evidenceId: string,
  commitSha: string,
  filePath: string,
  lineStart: number = 1,
  lineEnd: number = 50
): Promise<HistoricalEvidenceBlobResponse> {
  const params = new URLSearchParams({
    commit_sha: commitSha,
    file_path: filePath,
    line_start: String(lineStart),
    line_end: String(lineEnd),
  });
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/history/evidence/${encodeURIComponent(evidenceId)}?${params.toString()}`
  );
  return handleResponse<HistoricalEvidenceBlobResponse>(resp);
}

export async function fetchRefactoringRecommendations(
  analysisId: string,
  category?: string,
  minSeverity?: string
): Promise<RefactoringAdvisorReport> {
  const params = new URLSearchParams();
  if (category) params.set('category', category);
  if (minSeverity) params.set('min_severity', minSeverity);
  const q = params.toString() ? `?${params.toString()}` : '';
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/advisor${q}`
  );
  return handleResponse<RefactoringAdvisorReport>(resp);
}

// ---------------------------------------------------------------------------
// RepoDNA v0.8.0 — Performance Engine & Persistent Cache API
// ---------------------------------------------------------------------------

export async function fetchCacheStats(): Promise<CacheStatsReport> {
  const resp = await fetch(`${API_BASE}/cache/stats`);
  return handleResponse<CacheStatsReport>(resp);
}

export async function clearPerformanceCache(
  repoIdentity?: string
): Promise<{ cleared: boolean; scope: string; deleted_entries: number }> {
  const resp = await fetch(`${API_BASE}/cache/clear`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(repoIdentity ? { repo_identity: repoIdentity } : {}),
  });
  return handleResponse<{ cleared: boolean; scope: string; deleted_entries: number }>(resp);
}

export async function fetchAnalysisPerformance(
  analysisId: string
): Promise<{
  analysis_id: string;
  duration_ms: number;
  performance: PerformanceMetrics;
  cache_stats: CacheStatsReport;
}> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/performance`);
  return handleResponse(resp);
}

// ---------------------------------------------------------------------------
// RepoDNA v0.9.0 — Live Architecture Engine REST & SSE API
// ---------------------------------------------------------------------------

export async function createLiveSession(
  request: LiveSessionCreateRequest
): Promise<LiveSessionInfo> {
  const resp = await fetch(`${API_BASE}/live/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  return handleResponse<LiveSessionInfo>(resp);
}

export async function listLiveSessions(): Promise<LiveSessionInfo[]> {
  const resp = await fetch(`${API_BASE}/live/sessions`);
  return handleResponse<LiveSessionInfo[]>(resp);
}

export async function fetchLiveSession(sessionId: string): Promise<LiveSessionInfo> {
  const resp = await fetch(`${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}`);
  return handleResponse<LiveSessionInfo>(resp);
}

export async function fetchLiveSessionSnapshot(sessionId: string): Promise<LiveSnapshotResponse> {
  const resp = await fetch(`${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/snapshot`);
  return handleResponse<LiveSnapshotResponse>(resp);
}

export async function pauseLiveSession(sessionId: string): Promise<LiveSessionInfo> {
  const resp = await fetch(`${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/pause`, {
    method: 'POST',
  });
  return handleResponse<LiveSessionInfo>(resp);
}

export async function resumeLiveSession(sessionId: string): Promise<LiveSessionInfo> {
  const resp = await fetch(`${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/resume`, {
    method: 'POST',
  });
  return handleResponse<LiveSessionInfo>(resp);
}

export async function reconcileLiveSession(sessionId: string): Promise<LiveSessionInfo> {
  const resp = await fetch(`${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/reconcile`, {
    method: 'POST',
  });
  return handleResponse<LiveSessionInfo>(resp);
}

export async function stopLiveSession(sessionId: string): Promise<LiveSessionInfo> {
  const resp = await fetch(`${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
  });
  return handleResponse<LiveSessionInfo>(resp);
}

export async function fetchLiveHistory(
  sessionId: string,
  limit: number = 50
): Promise<LiveTimelineResponse> {
  const resp = await fetch(
    `${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/history?limit=${limit}`
  );
  return handleResponse<LiveTimelineResponse>(resp);
}

export async function clearLiveHistory(
  sessionId: string
): Promise<{ cleared: boolean; session_id: string; deleted_entries: number }> {
  const resp = await fetch(`${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/history`, {
    method: 'DELETE',
  });
  return handleResponse<{ cleared: boolean; session_id: string; deleted_entries: number }>(resp);
}

export async function fetchLiveAlerts(
  sessionId: string,
  status?: string
): Promise<LiveAlertsResponse> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : '';
  const resp = await fetch(`${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/alerts${qs}`);
  return handleResponse<LiveAlertsResponse>(resp);
}

export async function acknowledgeLiveAlert(
  sessionId: string,
  alertId: string
): Promise<LiveAlert> {
  const resp = await fetch(
    `${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/alerts/${encodeURIComponent(alertId)}/acknowledge`,
    { method: 'POST' }
  );
  return handleResponse<LiveAlert>(resp);
}

export function getLiveEventsUrl(sessionId: string, lastEventId?: string | null): string {
  const qs = lastEventId ? `?last_event_id=${encodeURIComponent(lastEventId)}` : '';
  return `${API_BASE}/live/sessions/${encodeURIComponent(sessionId)}/events${qs}`;
}

// --- Deep Code Intelligence Quality API (v0.10.0) ---

export async function fetchQualityOverview(
  analysisId: string,
  useCache: boolean = true
): Promise<QualityOverviewResponse> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/quality?use_cache=${useCache ? 'true' : 'false'}`
  );
  return handleResponse<QualityOverviewResponse>(resp);
}

export function getQualitySarifUrl(analysisId: string): string {
  return `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/quality?format=sarif`;
}

export async function fetchQualityFindings(
  analysisId: string,
  params: {
    q?: string;
    category?: string;
    severity?: string;
    confidence?: string;
    language?: string;
    file_path?: string;
    rule_id?: string;
    status?: string;
    offset?: number;
    limit?: number;
  } = {}
): Promise<PaginatedResponse<QualityFinding>> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== '') qs.set(k, String(v));
  });
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/findings?${qs.toString()}`);
  return handleResponse<PaginatedResponse<QualityFinding>>(resp);
}

export async function fetchQualityComplexity(
  analysisId: string,
  params: {
    q?: string;
    language?: string;
    file_path?: string;
    sort_by?: 'cyclomatic' | 'nesting' | 'length' | 'parameters';
    offset?: number;
    limit?: number;
  } = {}
): Promise<PaginatedResponse<SymbolComplexityMetric>> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== '') qs.set(k, String(v));
  });
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/complexity?${qs.toString()}`);
  return handleResponse<PaginatedResponse<SymbolComplexityMetric>>(resp);
}

export async function fetchQualityDuplicates(
  analysisId: string,
  params: { language?: string; clone_type?: string; offset?: number; limit?: number } = {}
): Promise<PaginatedResponse<CloneGroup>> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== '') qs.set(k, String(v));
  });
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/duplicates?${qs.toString()}`);
  return handleResponse<PaginatedResponse<CloneGroup>>(resp);
}

export async function fetchQualityUnused(
  analysisId: string,
  params: { language?: string; confidence?: string; offset?: number; limit?: number } = {}
): Promise<PaginatedResponse<UnusedCodeCandidate>> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== '') qs.set(k, String(v));
  });
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/unused-code?${qs.toString()}`);
  return handleResponse<PaginatedResponse<UnusedCodeCandidate>>(resp);
}

export async function fetchQualityTestMap(
  analysisId: string,
  params: { relationship?: string; language?: string; offset?: number; limit?: number } = {}
): Promise<PaginatedResponse<TestMappingEntry>> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== '') qs.set(k, String(v));
  });
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/test-map?${qs.toString()}`);
  return handleResponse<PaginatedResponse<TestMappingEntry>>(resp);
}

import type {
  AgentTelemetrySummary,
  ContextExpansionResponse,
  ContextPack,
  EvidenceVerificationResult,
  ImpactPlan,
  PatchInspectionReport,
  RepositoryMap,
  VerificationResult,
} from '../types/agent';

export async function fetchQualitySymbolImpact(
  analysisId: string,
  baseAnalysisId?: string
): Promise<SymbolImpactReport> {
  const qs = baseAnalysisId ? `?base_analysis_id=${encodeURIComponent(baseAnalysisId)}` : '';
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/symbol-impact${qs}`);
  return handleResponse<SymbolImpactReport>(resp);
}

// --- AI Agent Intelligence API (v0.11.0) ---

export async function fetchAgentTaskContext(
  analysisId: string,
  body: {
    task: string;
    token_budget?: number;
    target_model?: string;
    tokenizer?: string;
    profile?: string;
    offset?: number;
  }
): Promise<ContextPack> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/agent/context`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse<ContextPack>(resp);
}

export async function fetchAgentRepoMap(
  analysisId: string,
  body: {
    mode?: string;
    task?: string;
    focus_symbol?: string;
    token_budget?: number;
    max_modules?: number;
  }
): Promise<RepositoryMap> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/agent/map`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse<RepositoryMap>(resp);
}

export async function fetchAgentExpand(
  analysisId: string,
  body: {
    target_type: string;
    target_id: string;
    snapshot_id?: string;
    cursor?: string;
    token_budget?: number;
    max_lines?: number;
  }
): Promise<ContextExpansionResponse> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/agent/expand`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse<ContextExpansionResponse>(resp);
}

export async function fetchAgentPreflight(
  analysisId: string,
  body: {
    intended_files: string[];
    intended_symbols?: string[];
    operation_type?: string;
    proposed_dependency_edges?: Array<[string, string]>;
  }
): Promise<ImpactPlan> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/agent/preflight`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse<ImpactPlan>(resp);
}

export async function fetchAgentInspectPatch(
  analysisId: string,
  patchText: string
): Promise<PatchInspectionReport> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/agent/inspect-patch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ patch_text: patchText }),
  });
  return handleResponse<PatchInspectionReport>(resp);
}

export async function fetchAgentPostflight(
  analysisId: string,
  body: {
    base_analysis_id?: string;
    intended_files?: string[];
    stale_evidence_ids?: string[];
  }
): Promise<VerificationResult> {
  const resp = await fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/agent/postflight`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse<VerificationResult>(resp);
}

export async function fetchAgentVerifyEvidence(
  analysisId: string,
  evidenceId: string
): Promise<EvidenceVerificationResult> {
  const resp = await fetch(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/agent/evidence/${encodeURIComponent(evidenceId)}`
  );
  return handleResponse<EvidenceVerificationResult>(resp);
}

export async function fetchAgentDiagnostics(): Promise<AgentTelemetrySummary> {
  const resp = await fetch(`${API_BASE}/agent/diagnostics`);
  return handleResponse<AgentTelemetrySummary>(resp);
}

// --- Multi-Repository Workspace Intelligence API (v0.13.0) ---

import type {
  WorkspaceAnalysisResult,
  WorkspaceContextPack,
  WorkspaceFreshnessResponse,
  WorkspaceImpactReport,
} from '../types/workspace';

export async function analyzeWorkspace(body: {
  manifest_path: string;
  use_incremental_cache?: boolean;
}): Promise<WorkspaceAnalysisResult> {
  const resp = await fetch(`${API_BASE}/workspaces/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse<WorkspaceAnalysisResult>(resp);
}

export async function fetchWorkspaceImpact(body: {
  manifest_path: string;
  changed_alias: string;
  changed_targets?: string[];
}): Promise<WorkspaceImpactReport> {
  const resp = await fetch(`${API_BASE}/workspaces/impact`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse<WorkspaceImpactReport>(resp);
}

export async function fetchWorkspaceContext(body: {
  manifest_path: string;
  task: string;
  token_budget?: number;
}): Promise<WorkspaceContextPack> {
  const resp = await fetch(`${API_BASE}/workspaces/context`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse<WorkspaceContextPack>(resp);
}

export async function fetchWorkspaceFreshness(
  workspaceId: string
): Promise<WorkspaceFreshnessResponse> {
  const resp = await fetch(
    `${API_BASE}/workspaces/${encodeURIComponent(workspaceId)}/freshness`
  );
  return handleResponse<WorkspaceFreshnessResponse>(resp);
}


