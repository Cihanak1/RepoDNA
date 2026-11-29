import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  CheckCircle2,
  ClipboardCopy,
  Download,
  FileCode2,
  FileDiff,
  GitCompare,
  Layers,
  Map as MapIcon,
  Search,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import {
  fetchAgentDiagnostics,
  fetchAgentExpand,
  fetchAgentInspectPatch,
  fetchAgentPostflight,
  fetchAgentPreflight,
  fetchAgentRepoMap,
  fetchAgentTaskContext,
  fetchAgentVerifyEvidence,
} from '../api/client';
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
import type { WorkstationMode } from '../utils/preferences';

type AgentSection =
  | 'context'
  | 'map'
  | 'evidence'
  | 'preflight'
  | 'patch'
  | 'postflight'
  | 'diagnostics';

interface AgentIntelligenceWorkstationViewProps {
  analysisId: string;
  repoName: string;
  workstationMode?: WorkstationMode;
  onInspectModuleInStudio?: (fileId: string) => void;
}

const BUDGET_PRESETS = [256, 512, 1024, 2048, 4096, 8192, 16384];

export const AgentIntelligenceWorkstationView: React.FC<AgentIntelligenceWorkstationViewProps> = ({
  analysisId,
  repoName,
  workstationMode = 'simple',
  onInspectModuleInStudio,
}) => {
  const { t } = useTranslation();
  const [section, setSection] = useState<AgentSection>('context');
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Task Context state
  const [taskInput, setTaskInput] = useState('');
  const [tokenBudget, setTokenBudget] = useState<number>(1024);
  const [targetModel, setTargetModel] = useState('generic');
  const [contextPack, setContextPack] = useState<ContextPack | null>(null);
  const [copiedNotice, setCopiedNotice] = useState(false);
  const [expansionResp, setExpansionResp] = useState<ContextExpansionResponse | null>(null);

  // Repo Map state
  const [mapMode, setMapMode] = useState('overview');
  const [mapTask, setMapTask] = useState('');
  const [repoMap, setRepoMap] = useState<RepositoryMap | null>(null);

  // Evidence state
  const [evidenceIdInput, setEvidenceIdInput] = useState('');
  const [evidenceResult, setEvidenceResult] = useState<EvidenceVerificationResult | null>(null);

  // Preflight state
  const [preflightFiles, setPreflightFiles] = useState('');
  const [preflightEdges, setPreflightEdges] = useState('');
  const [impactPlan, setImpactPlan] = useState<ImpactPlan | null>(null);

  // Patch state
  const [patchText, setPatchText] = useState('');
  const [patchReport, setPatchReport] = useState<PatchInspectionReport | null>(null);

  // Postflight state
  const [postflightFiles, setPostflightFiles] = useState('');
  const [postflightResult, setPostflightResult] = useState<VerificationResult | null>(null);

  // Diagnostics state
  const [diagnostics, setDiagnostics] = useState<AgentTelemetrySummary | null>(null);

  const runAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      await fn();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleCompileContext = () => {
    if (!taskInput.trim()) return;
    void runAction(async () => {
      const pack = await fetchAgentTaskContext(analysisId, {
        task: taskInput.trim(),
        token_budget: tokenBudget,
        target_model: targetModel,
      });
      setContextPack(pack);
      setExpansionResp(null);
    });
  };

  const handleExpandTarget = (targetType: string, targetId: string) => {
    void runAction(async () => {
      const res = await fetchAgentExpand(analysisId, {
        target_type: targetType,
        target_id: targetId,
        snapshot_id: contextPack?.freshness.snapshot_id,
        token_budget: 1024,
      });
      setExpansionResp(res);
    });
  };

  const handleCopyMarkdown = () => {
    if (!contextPack) return;
    if (navigator.clipboard) {
      void navigator.clipboard.writeText(contextPack.rendered_markdown);
    }
    setCopiedNotice(true);
    setTimeout(() => setCopiedNotice(false), 1800);
  };

  const handleExportJson = () => {
    if (!contextPack) return;
    const blob = new Blob([JSON.stringify(contextPack, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `repodna-agent-context-${contextPack.task.task_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleCompileMap = () => {
    void runAction(async () => {
      const m = await fetchAgentRepoMap(analysisId, {
        mode: mapMode,
        task: mapTask.trim() || undefined,
        token_budget: tokenBudget,
      });
      setRepoMap(m);
    });
  };

  const handleVerifyEvidence = (overrideId?: string) => {
    const idToCheck = (overrideId ?? evidenceIdInput).trim();
    if (!idToCheck) return;
    setEvidenceIdInput(idToCheck);
    void runAction(async () => {
      const res = await fetchAgentVerifyEvidence(analysisId, idToCheck);
      setEvidenceResult(res);
    });
  };

  const handleRunPreflight = () => {
    const files = preflightFiles
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const edges = preflightEdges
      .split(',')
      .map((s) => s.trim())
      .filter((s) => s.includes('->'))
      .map((s) => {
        const [a, b] = s.split('->', 2);
        return [a.trim(), b.trim()] as [string, string];
      });
    void runAction(async () => {
      const plan = await fetchAgentPreflight(analysisId, {
        intended_files: files,
        proposed_dependency_edges: edges,
      });
      setImpactPlan(plan);
    });
  };

  const handleInspectPatch = () => {
    if (!patchText.trim()) return;
    void runAction(async () => {
      const rep = await fetchAgentInspectPatch(analysisId, patchText);
      setPatchReport(rep);
    });
  };

  const handleRunPostflight = () => {
    const files = postflightFiles
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    void runAction(async () => {
      const res = await fetchAgentPostflight(analysisId, {
        intended_files: files,
      });
      setPostflightResult(res);
    });
  };

  const handleLoadDiagnostics = () => {
    void runAction(async () => {
      const diag = await fetchAgentDiagnostics();
      setDiagnostics(diag);
    });
  };

  const navItems: Array<{ id: AgentSection; label: string; icon: React.ReactNode }> = [
    { id: 'context', label: t('agent.sections.context', 'Task Context'), icon: <Search className="w-3.5 h-3.5" aria-hidden="true" /> },
    { id: 'map', label: t('agent.sections.map', 'Repository Map'), icon: <MapIcon className="w-3.5 h-3.5" aria-hidden="true" /> },
    { id: 'evidence', label: t('agent.sections.evidence', 'Evidence Inspector'), icon: <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" /> },
    { id: 'preflight', label: t('agent.sections.preflight', 'Change Preflight'), icon: <Layers className="w-3.5 h-3.5" aria-hidden="true" /> },
    { id: 'patch', label: t('agent.sections.patch', 'Patch Inspection'), icon: <FileDiff className="w-3.5 h-3.5" aria-hidden="true" /> },
    { id: 'postflight', label: t('agent.sections.postflight', 'Postflight Verification'), icon: <GitCompare className="w-3.5 h-3.5" aria-hidden="true" /> },
    { id: 'diagnostics', label: t('agent.sections.diagnostics', 'Context Diagnostics'), icon: <Activity className="w-3.5 h-3.5" aria-hidden="true" /> },
  ];

  const fileBlocks = contextPack?.blocks.filter((b) => b.block_type === 'file') ?? [];

  return (
    <div
      data-testid="agent-workstation-view"
      className="flex-1 flex flex-col overflow-hidden bg-surface text-ink"
    >
      {/* Header & Section Tabs */}
      <div className="px-4 py-3 border-b border-line bg-panel flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-ink flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-accent" aria-hidden="true" />
            {t('agent.title', 'AI Agent Intelligence Workstation')} — <span className="font-mono text-accent">{repoName}</span>
          </h2>
          <p className="text-xs text-muted mt-0.5">
            {t(
              'agent.subtitle',
              'Deterministic, local-first, read-only context compilation, evidence verification, and preflight/postflight architecture checks.'
            )}
          </p>
        </div>

        <nav aria-label={t('agent.navLabel', 'Agent Intelligence Sections')} className="flex flex-wrap items-center gap-1">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              data-testid={`agent-section-${item.id}`}
              aria-pressed={section === item.id}
              onClick={() => {
                setSection(item.id);
                if (item.id === 'diagnostics') {
                  handleLoadDiagnostics();
                }
              }}
              className={`px-2.5 py-1.5 rounded-md text-xs font-medium flex items-center gap-1.5 cursor-pointer border ${
                section === item.id
                  ? 'bg-accent/15 text-accent border-accent/40'
                  : 'bg-surface text-muted hover:text-ink border-line'
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="mx-4 mt-3 px-3 py-2 rounded-md border border-danger/40 bg-danger/10 text-xs text-danger flex items-center gap-2"
        >
          <ShieldAlert className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {/* 1. TASK CONTEXT */}
        {section === 'context' && (
          <div className="space-y-4">
            <div className="p-4 rounded-lg border border-line bg-panel space-y-3">
              <div className="flex flex-wrap items-end gap-3">
                <div className="flex-1 min-w-[240px]">
                  <label htmlFor="agent-task-input" className="block text-xs font-medium text-ink mb-1">
                    {t('agent.taskPromptLabel', 'Engineering Task Description (EN / TR)')}
                  </label>
                  <input
                    id="agent-task-input"
                    data-testid="agent-task-input"
                    type="text"
                    value={taskInput}
                    onChange={(e) => setTaskInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') handleCompileContext();
                    }}
                    placeholder={t('agent.taskPlaceholder', 'e.g. Investigate cache eviction or find authentication handler...')}
                    className="w-full px-3 py-2 rounded-md border border-line bg-surface text-xs text-ink placeholder:text-muted"
                  />
                </div>

                <div>
                  <label htmlFor="agent-budget-select" className="block text-xs font-medium text-ink mb-1">
                    {t('agent.tokenBudgetLabel', 'Token Budget')}
                  </label>
                  <select
                    id="agent-budget-select"
                    data-testid="agent-budget-select"
                    value={tokenBudget}
                    onChange={(e) => setTokenBudget(Number(e.target.value))}
                    className="px-2.5 py-2 rounded-md border border-line bg-surface text-xs font-mono text-ink"
                  >
                    {BUDGET_PRESETS.map((b) => (
                      <option key={b} value={b}>
                        {b.toLocaleString()} tokens
                      </option>
                    ))}
                  </select>
                </div>

                {workstationMode === 'advanced' && (
                  <div>
                    <label htmlFor="agent-model-input" className="block text-xs font-medium text-ink mb-1">
                      {t('agent.targetModelLabel', 'Target Model')}
                    </label>
                    <input
                      id="agent-model-input"
                      type="text"
                      value={targetModel}
                      onChange={(e) => setTargetModel(e.target.value)}
                      className="w-32 px-2.5 py-2 rounded-md border border-line bg-surface text-xs font-mono text-ink"
                    />
                  </div>
                )}

                <button
                  type="button"
                  data-testid="agent-compile-context-btn"
                  disabled={busy || !taskInput.trim()}
                  onClick={handleCompileContext}
                  className="px-4 py-2 rounded-md bg-accent-solid text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  {busy ? t('common.loading', 'Compiling...') : t('agent.compileContext', 'Compile Context Pack')}
                </button>
              </div>
            </div>

            {!contextPack ? (
              <div className="p-6 rounded-lg border border-dashed border-line bg-panel/50 text-center text-xs text-muted">
                {t('agent.emptyContext', 'Enter a task description and token budget to compile an evidence-grounded context pack.')}
              </div>
            ) : (
              <div className="space-y-4">
                {/* Summary & Budget Bar */}
                <div className="p-4 rounded-lg border border-line bg-panel flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span
                      data-testid="agent-intent-badge"
                      className="px-2 py-0.5 rounded bg-accent/15 text-accent font-mono font-semibold"
                    >
                      {contextPack.task.intent} ({Math.round(contextPack.task.intent_confidence * 100)}%)
                    </span>
                    <span
                      data-testid="agent-tokenizer-badge"
                      className="px-2 py-0.5 rounded bg-raised border border-line font-mono text-ink"
                    >
                      {contextPack.budget.counted_tokens} / {contextPack.budget.requested_budget} tokens (
                      {contextPack.budget.exact_or_estimated.toUpperCase()} · {contextPack.budget.tokenizer_name})
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded font-mono ${
                        contextPack.budget.budget_compliant
                          ? 'bg-emerald-500/15 text-emerald-400'
                          : 'bg-amber-500/15 text-amber-400'
                      }`}
                    >
                      {contextPack.budget.budget_compliant ? 'BUDGET COMPLIANT' : 'EXCEEDS MIN ENVELOPE'}
                    </span>
                    <span className="text-muted font-mono">
                      snapshot: {contextPack.freshness.snapshot_id}
                    </span>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      data-testid="agent-copy-context-btn"
                      onClick={handleCopyMarkdown}
                      className="px-2.5 py-1.5 rounded-md border border-line bg-surface hover:bg-raised text-xs flex items-center gap-1.5 cursor-pointer"
                    >
                      <ClipboardCopy className="w-3.5 h-3.5" aria-hidden="true" />
                      {copiedNotice ? t('common.copied', 'Copied') : t('agent.copyContext', 'Copy Markdown')}
                    </button>
                    <button
                      type="button"
                      data-testid="agent-export-context-btn"
                      onClick={handleExportJson}
                      className="px-2.5 py-1.5 rounded-md border border-line bg-surface hover:bg-raised text-xs flex items-center gap-1.5 cursor-pointer"
                    >
                      <Download className="w-3.5 h-3.5" aria-hidden="true" />
                      {t('agent.exportJson', 'Export JSON')}
                    </button>
                  </div>
                </div>

                {/* Ranked Files & Symbols */}
                <div className="p-4 rounded-lg border border-line bg-panel space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
                    {t('agent.rankedCandidates', 'Ranked Files & Symbols')} ({fileBlocks.length})
                  </h3>
                  {fileBlocks.length === 0 ? (
                    <p className="text-xs text-muted">
                      {t('agent.noCandidates', 'No grounded files matched this task (honest abstention).')}
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {fileBlocks.map((blk) => {
                        const fid = String(blk.payload.file_id ?? blk.scope);
                        const syms = Array.isArray(blk.payload.symbols) ? (blk.payload.symbols as string[]) : [];
                        const why = String(blk.payload.why ?? '');
                        return (
                          <li
                            key={blk.block_id}
                            className="p-3 rounded-md border border-line bg-surface flex flex-wrap items-start justify-between gap-2"
                          >
                            <div className="min-w-0 flex-1">
                              <div className="flex items-center gap-2">
                                <FileCode2 className="w-3.5 h-3.5 text-accent shrink-0" aria-hidden="true" />
                                <span className="font-mono text-xs font-semibold text-ink">{fid}</span>
                                <span className="text-[11px] font-mono text-muted">
                                  score {String(blk.payload.score ?? 0)} · {String(blk.payload.confidence ?? 'medium')}
                                </span>
                              </div>
                              {why && <p className="text-xs text-muted mt-1">{why}</p>}
                              {syms.length > 0 && (
                                <div className="mt-1.5 flex flex-wrap gap-1">
                                  {syms.slice(0, 4).map((s, idx) => (
                                    <span
                                      key={idx}
                                      className="px-1.5 py-0.5 rounded bg-raised border border-line font-mono text-[11px] text-ink"
                                    >
                                      {s}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <button
                                type="button"
                                data-testid={`agent-expand-file-${fid}`}
                                onClick={() => handleExpandTarget('file', fid)}
                                className="px-2 py-1 rounded border border-line bg-panel hover:bg-raised text-[11px] cursor-pointer"
                              >
                                {t('agent.expand', 'Expand')}
                              </button>
                              {onInspectModuleInStudio && (
                                <button
                                  type="button"
                                  onClick={() => onInspectModuleInStudio(fid)}
                                  className="px-2 py-1 rounded border border-line bg-panel hover:bg-raised text-[11px] cursor-pointer"
                                >
                                  {t('agent.openInStudio', 'Studio')}
                                </button>
                              )}
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>

                {/* Evidence Citations */}
                {contextPack.evidence.length > 0 && (
                  <div className="p-4 rounded-lg border border-line bg-panel space-y-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
                      {t('agent.evidenceCitations', 'Verified Evidence Citations')} ({contextPack.evidence.length})
                    </h3>
                    <div className="space-y-1.5">
                      {contextPack.evidence.map((ev) => (
                        <div
                          key={ev.evidence_id}
                          className="p-2.5 rounded border border-line bg-surface flex flex-wrap items-center justify-between gap-2 text-xs"
                        >
                          <div className="font-mono">
                            <span className="text-accent">{ev.evidence_id}</span> · {ev.file_path}:{ev.line_start}-{ev.line_end}{' '}
                            <span className="text-muted">[{ev.status}]</span>
                          </div>
                          <button
                            type="button"
                            onClick={() => {
                              setSection('evidence');
                              handleVerifyEvidence(ev.evidence_id);
                            }}
                            className="px-2 py-1 rounded border border-line bg-panel hover:bg-raised text-[11px] cursor-pointer"
                          >
                            {t('agent.verifyEvidenceBtn', 'Verify')}
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Expansion output */}
                {expansionResp && (
                  <div
                    data-testid="agent-expansion-result"
                    className="p-4 rounded-lg border border-accent/40 bg-panel space-y-2"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-accent">
                        {t('agent.expandedTarget', 'Expanded Target')}: {expansionResp.target_type} · {expansionResp.target_id}
                      </span>
                      <span className="font-mono text-muted">status: {expansionResp.status}</span>
                    </div>
                    <pre className="p-3 rounded bg-surface border border-line text-[11px] font-mono overflow-x-auto max-h-64">
                      {JSON.stringify(expansionResp.blocks, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* 2. REPOSITORY MAP */}
        {section === 'map' && (
          <div className="space-y-4">
            <div className="p-4 rounded-lg border border-line bg-panel flex flex-wrap items-end gap-3">
              <div>
                <label htmlFor="agent-map-mode" className="block text-xs font-medium mb-1">
                  {t('agent.mapMode', 'Map Mode')}
                </label>
                <select
                  id="agent-map-mode"
                  data-testid="agent-map-mode"
                  value={mapMode}
                  onChange={(e) => setMapMode(e.target.value)}
                  className="px-2.5 py-2 rounded-md border border-line bg-surface text-xs font-mono text-ink"
                >
                  <option value="overview">overview</option>
                  <option value="task-focused">task-focused</option>
                  <option value="symbol-focused">symbol-focused</option>
                  <option value="architecture-focused">architecture-focused</option>
                  <option value="test-focused">test-focused</option>
                  <option value="change-focused">change-focused</option>
                </select>
              </div>
              <div className="flex-1 min-w-[200px]">
                <label htmlFor="agent-map-task" className="block text-xs font-medium mb-1">
                  {t('agent.optionalTask', 'Optional Task Focus')}
                </label>
                <input
                  id="agent-map-task"
                  type="text"
                  value={mapTask}
                  onChange={(e) => setMapTask(e.target.value)}
                  placeholder="Optional task focus..."
                  className="w-full px-3 py-2 rounded-md border border-line bg-surface text-xs text-ink"
                />
              </div>
              <button
                type="button"
                data-testid="agent-compile-map-btn"
                disabled={busy}
                onClick={handleCompileMap}
                className="px-4 py-2 rounded-md bg-accent-solid text-white text-xs font-semibold cursor-pointer"
              >
                {t('agent.compileMap', 'Compile Repository Map')}
              </button>
            </div>

            {repoMap && (
              <div className="p-4 rounded-lg border border-line bg-panel space-y-3">
                <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
                  <span className="px-2 py-0.5 rounded bg-accent/15 text-accent">{repoMap.mode}</span>
                  <span>
                    {repoMap.modules.length} modules · {repoMap.budget.counted_tokens}/{repoMap.budget.requested_budget} tokens (
                    {repoMap.budget.exact_or_estimated})
                  </span>
                </div>
                <div className="space-y-2">
                  {repoMap.modules.map((m) => (
                    <div key={m.file_id} className="p-3 rounded border border-line bg-surface text-xs">
                      <div className="font-mono font-semibold text-ink">
                        {m.file_id} <span className="text-muted">({m.language}, {m.lines_code} LOC, Fan-In: {m.fan_in})</span>
                      </div>
                      {m.exported_symbols.length > 0 && (
                        <ul className="mt-1.5 space-y-0.5 font-mono text-[11px] text-muted">
                          {m.exported_symbols.slice(0, 6).map((s) => (
                            <li key={s.symbol_id}>
                              L{s.line_start}: {s.signature}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* 3. EVIDENCE INSPECTOR */}
        {section === 'evidence' && (
          <div className="space-y-4">
            <div className="p-4 rounded-lg border border-line bg-panel flex flex-wrap items-end gap-3">
              <div className="flex-1 min-w-[240px]">
                <label htmlFor="agent-evidence-id" className="block text-xs font-medium mb-1">
                  {t('agent.evidenceIdLabel', 'Evidence ID')}
                </label>
                <input
                  id="agent-evidence-id"
                  data-testid="agent-evidence-id-input"
                  type="text"
                  value={evidenceIdInput}
                  onChange={(e) => setEvidenceIdInput(e.target.value)}
                  placeholder="ev_..."
                  className="w-full px-3 py-2 rounded-md border border-line bg-surface text-xs font-mono text-ink"
                />
              </div>
              <button
                type="button"
                data-testid="agent-verify-evidence-btn"
                disabled={busy || !evidenceIdInput.trim()}
                onClick={() => handleVerifyEvidence()}
                className="px-4 py-2 rounded-md bg-accent-solid text-white text-xs font-semibold cursor-pointer"
              >
                {t('agent.verifyEvidenceBtn', 'Verify Evidence')}
              </button>
            </div>

            {evidenceResult && (
              <div data-testid="agent-evidence-result" className="p-4 rounded-lg border border-line bg-panel space-y-2 text-xs">
                <div className="flex items-center gap-2 font-mono">
                  <span
                    className={`px-2 py-0.5 rounded font-semibold ${
                      evidenceResult.status === 'VERIFIED'
                        ? 'bg-emerald-500/15 text-emerald-400'
                        : 'bg-amber-500/15 text-amber-400'
                    }`}
                  >
                    {evidenceResult.status}
                  </span>
                  <span>{evidenceResult.evidence_id}</span>
                </div>
                <p className="text-muted">{evidenceResult.details}</p>
                <p className="text-[11px] text-muted italic">{evidenceResult.semantic_disclaimer}</p>
                {evidenceResult.evidence?.snippet && (
                  <pre className="p-3 rounded bg-surface border border-line font-mono text-[11px] overflow-x-auto">
                    {evidenceResult.evidence.snippet}
                  </pre>
                )}
              </div>
            )}
          </div>
        )}

        {/* 4. CHANGE PREFLIGHT */}
        {section === 'preflight' && (
          <div className="space-y-4">
            <div className="p-4 rounded-lg border border-line bg-panel space-y-3">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="agent-preflight-files" className="block text-xs font-medium mb-1">
                    {t('agent.intendedFiles', 'Intended Files (comma-separated)')}
                  </label>
                  <input
                    id="agent-preflight-files"
                    data-testid="agent-preflight-files-input"
                    type="text"
                    value={preflightFiles}
                    onChange={(e) => setPreflightFiles(e.target.value)}
                    placeholder="src/auth.py, src/session.py"
                    className="w-full px-3 py-2 rounded-md border border-line bg-surface text-xs font-mono text-ink"
                  />
                </div>
                <div>
                  <label htmlFor="agent-preflight-edges" className="block text-xs font-medium mb-1">
                    {t('agent.proposedEdges', 'Proposed Dependency Edges (optional, a->b)')}
                  </label>
                  <input
                    id="agent-preflight-edges"
                    type="text"
                    value={preflightEdges}
                    onChange={(e) => setPreflightEdges(e.target.value)}
                    placeholder="a.py->b.py"
                    className="w-full px-3 py-2 rounded-md border border-line bg-surface text-xs font-mono text-ink"
                  />
                </div>
              </div>
              <button
                type="button"
                data-testid="agent-run-preflight-btn"
                disabled={busy}
                onClick={handleRunPreflight}
                className="px-4 py-2 rounded-md bg-accent-solid text-white text-xs font-semibold cursor-pointer"
              >
                {t('agent.runPreflight', 'Run Read-Only Preflight')}
              </button>
            </div>

            {impactPlan && (
              <div data-testid="agent-preflight-result" className="p-4 rounded-lg border border-line bg-panel space-y-3 text-xs">
                <div className="flex flex-wrap gap-3 font-mono">
                  <span>Direct dependents: {impactPlan.directly_affected_modules.length}</span>
                  <span>Transitive: {impactPlan.transitively_affected_modules.length}</span>
                  <span>Verified symbols: {impactPlan.verified_impacted_symbols.length}</span>
                  <span>Candidate symbols: {impactPlan.candidate_impacted_symbols.length}</span>
                </div>
                {impactPlan.hypothetical_risks.length > 0 && (
                  <div className="space-y-1.5">
                    <h4 className="font-semibold text-amber-400">
                      {t('agent.hypotheticalRisks', 'Hypothetical Risks (Pre-Edit Estimate)')}
                    </h4>
                    {impactPlan.hypothetical_risks.map((r) => (
                      <div key={r.risk_id} className="p-2 rounded border border-amber-500/30 bg-amber-500/10">
                        <span className="font-mono font-semibold mr-2">[HYPOTHETICAL · {r.severity.toUpperCase()}]</span>
                        {r.description}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* 5. PATCH INSPECTION */}
        {section === 'patch' && (
          <div className="space-y-4">
            <div className="p-4 rounded-lg border border-line bg-panel space-y-3">
              <label htmlFor="agent-patch-textarea" className="block text-xs font-medium">
                {t('agent.patchLabel', 'Unified Diff (Strictly Read-Only — Never Applied to Disk)')}
              </label>
              <textarea
                id="agent-patch-textarea"
                data-testid="agent-patch-textarea"
                rows={6}
                value={patchText}
                onChange={(e) => setPatchText(e.target.value)}
                placeholder="--- a/file.py&#10;+++ b/file.py&#10;@@ -1,1 +1,2 @@"
                className="w-full px-3 py-2 rounded-md border border-line bg-surface text-xs font-mono text-ink"
              />
              <button
                type="button"
                data-testid="agent-inspect-patch-btn"
                disabled={busy || !patchText.trim()}
                onClick={handleInspectPatch}
                className="px-4 py-2 rounded-md bg-accent-solid text-white text-xs font-semibold cursor-pointer"
              >
                {t('agent.inspectPatch', 'Inspect Unified Diff')}
              </button>
            </div>

            {patchReport && (
              <div data-testid="agent-patch-result" className="p-4 rounded-lg border border-line bg-panel space-y-2 text-xs">
                <div className="font-mono flex flex-wrap gap-3">
                  <span className="text-emerald-400">READ-ONLY</span>
                  <span>Files: {patchReport.total_files}</span>
                  <span>+{patchReport.total_added_lines} / -{patchReport.total_deleted_lines}</span>
                  <span>Hypothetical Snapshot: {patchReport.hypothetical_snapshot_id}</span>
                </div>
                {patchReport.rejected_paths.length > 0 && (
                  <p className="text-danger">Rejected unsafe paths: {patchReport.rejected_paths.join(', ')}</p>
                )}
              </div>
            )}
          </div>
        )}

        {/* 6. POSTFLIGHT VERIFICATION */}
        {section === 'postflight' && (
          <div className="space-y-4">
            <div className="p-4 rounded-lg border border-line bg-panel flex flex-wrap items-end gap-3">
              <div className="flex-1 min-w-[240px]">
                <label htmlFor="agent-postflight-files" className="block text-xs font-medium mb-1">
                  {t('agent.intendedFiles', 'Intended Files (optional, comma-separated)')}
                </label>
                <input
                  id="agent-postflight-files"
                  type="text"
                  value={postflightFiles}
                  onChange={(e) => setPostflightFiles(e.target.value)}
                  className="w-full px-3 py-2 rounded-md border border-line bg-surface text-xs font-mono text-ink"
                />
              </div>
              <button
                type="button"
                data-testid="agent-run-postflight-btn"
                disabled={busy}
                onClick={handleRunPostflight}
                className="px-4 py-2 rounded-md bg-accent-solid text-white text-xs font-semibold cursor-pointer"
              >
                {t('agent.runPostflight', 'Run Static Postflight Verification')}
              </button>
            </div>

            {postflightResult && (
              <div data-testid="agent-postflight-result" className="p-4 rounded-lg border border-line bg-panel space-y-2 text-xs">
                <div className="flex items-center gap-2 font-mono">
                  <CheckCircle2 className="w-4 h-4 text-accent" aria-hidden="true" />
                  <span className="font-semibold">Verdict: {postflightResult.verdict}</span>
                  <span className="text-muted">after: {postflightResult.after_snapshot_id}</span>
                </div>
                <p className="text-[11px] text-muted italic">{postflightResult.verdict_scope_disclaimer}</p>
                <div className="font-mono text-muted">
                  Changed files: {postflightResult.actual_changed_files.length} · New cycles: {postflightResult.new_cycles.length} · Quality regressions: {postflightResult.quality_regressions.length}
                </div>
              </div>
            )}
          </div>
        )}

        {/* 7. CONTEXT DIAGNOSTICS */}
        {section === 'diagnostics' && (
          <div className="space-y-4">
            <div className="p-4 rounded-lg border border-line bg-panel space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold">{t('agent.diagnosticsTitle', 'Local-First Context Diagnostics')}</h3>
                <button
                  type="button"
                  onClick={handleLoadDiagnostics}
                  className="px-2.5 py-1 rounded border border-line bg-surface hover:bg-raised cursor-pointer"
                >
                  {t('common.refresh', 'Refresh')}
                </button>
              </div>
              {diagnostics && (
                <div data-testid="agent-diagnostics-panel" className="space-y-2 font-mono">
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                    <div className="p-2.5 rounded bg-surface border border-line">
                      <div className="text-muted text-[11px]">Invocations</div>
                      <div className="text-sm font-semibold">{diagnostics.total_invocations}</div>
                    </div>
                    <div className="p-2.5 rounded bg-surface border border-line">
                      <div className="text-muted text-[11px]">Avg / P95 Latency</div>
                      <div className="text-sm font-semibold">
                        {diagnostics.avg_latency_ms}ms / {diagnostics.p95_latency_ms}ms
                      </div>
                    </div>
                    <div className="p-2.5 rounded bg-surface border border-line">
                      <div className="text-muted text-[11px]">Payload Tokens</div>
                      <div className="text-sm font-semibold">{diagnostics.total_counted_payload_tokens.toLocaleString()}</div>
                    </div>
                    <div className="p-2.5 rounded bg-surface border border-line">
                      <div className="text-muted text-[11px]">External Analytics</div>
                      <div className="text-sm font-semibold text-emerald-400">DISABLED</div>
                    </div>
                  </div>
                  <p className="text-[11px] font-sans text-muted">{diagnostics.privacy_notice}</p>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
