import React, { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  FileCode2,
  GitBranch,
  Layers,
  Network,
  RefreshCw,
  Shield,
  Sparkles,
} from 'lucide-react';
import {
  analyzeWorkspace,
  fetchWorkspaceContext,
  fetchWorkspaceFreshness,
  fetchWorkspaceImpact,
} from '../api/client';
import type {
  WorkspaceAnalysisResult,
  WorkspaceContextPack,
  WorkspaceFreshnessResponse,
  WorkspaceImpactReport,
} from '../types/workspace';

type SubTab =
  | 'repositories'
  | 'topology'
  | 'contracts'
  | 'impact'
  | 'policies'
  | 'freshness'
  | 'context';

interface WorkspaceIntelligenceViewProps {
  initialManifestPath?: string;
}

export const WorkspaceIntelligenceView: React.FC<WorkspaceIntelligenceViewProps> = ({
  initialManifestPath = 'repodna-workspace.yml',
}) => {
  const { i18n } = useTranslation();
  const isTr = Boolean(i18n.language && i18n.language.toLowerCase().startsWith('tr'));

  const [manifestPath, setManifestPath] = useState(initialManifestPath);
  const [useIncremental, setUseIncremental] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<WorkspaceAnalysisResult | null>(null);
  const [subTab, setSubTab] = useState<SubTab>('repositories');

  // Topology filters
  const [verifiedOnly, setVerifiedOnly] = useState(false);
  const [edgeQuery, setEdgeQuery] = useState('');

  // Impact controls
  const [changedAlias, setChangedAlias] = useState('');
  const [impactReport, setImpactReport] = useState<WorkspaceImpactReport | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);

  // Freshness
  const [freshness, setFreshness] = useState<WorkspaceFreshnessResponse | null>(null);

  // Agent context
  const [contextTask, setContextTask] = useState('');
  const [tokenBudget, setTokenBudget] = useState(2048);
  const [contextPack, setContextPack] = useState<WorkspaceContextPack | null>(null);
  const [contextLoading, setContextLoading] = useState(false);

  const handleAnalyze = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!manifestPath.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const data = await analyzeWorkspace({
        manifest_path: manifestPath.trim(),
        use_incremental_cache: useIncremental,
      });
      setResult(data);
      setFreshness({
        workspace_id: data.workspace_id,
        workspace_snapshot_id: data.snapshot.workspace_snapshot_id,
        consistency_status: data.snapshot.consistency_status,
      });
      if (!changedAlias && data.snapshot.repositories.length > 0) {
        setChangedAlias(data.snapshot.repositories[0].alias);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleComputeImpact = async () => {
    if (!result || !changedAlias) return;
    setImpactLoading(true);
    setError(null);
    try {
      const rep = await fetchWorkspaceImpact({
        manifest_path: manifestPath.trim(),
        changed_alias: changedAlias,
      });
      setImpactReport(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setImpactLoading(false);
    }
  };

  const handleRefreshFreshness = async () => {
    if (!result) return;
    try {
      const f = await fetchWorkspaceFreshness(result.workspace_id);
      setFreshness(f);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCompileContext = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!result || !contextTask.trim()) return;
    setContextLoading(true);
    setError(null);
    try {
      const pack = await fetchWorkspaceContext({
        manifest_path: manifestPath.trim(),
        task: contextTask.trim(),
        token_budget: tokenBudget,
      });
      setContextPack(pack);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setContextLoading(false);
    }
  };

  const filteredEdges = useMemo(() => {
    if (!result) return [];
    return result.topology.edges.filter((edge) => {
      if (verifiedOnly && edge.resolution_status !== 'VERIFIED') return false;
      if (edgeQuery.trim()) {
        const q = edgeQuery.toLowerCase();
        return (
          edge.source_alias.toLowerCase().includes(q) ||
          edge.target_alias.toLowerCase().includes(q) ||
          edge.kind.toLowerCase().includes(q) ||
          edge.note.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [result, verifiedOnly, edgeQuery]);

  const subTabs: Array<{ id: SubTab; label: string; icon: React.ReactNode }> = [
    {
      id: 'repositories',
      label: isTr ? 'Depolar' : 'Repositories',
      icon: <Boxes className="w-3.5 h-3.5" aria-hidden="true" />,
    },
    {
      id: 'topology',
      label: isTr ? 'Sistem Topolojisi' : 'System Topology',
      icon: <Network className="w-3.5 h-3.5" aria-hidden="true" />,
    },
    {
      id: 'contracts',
      label: isTr ? 'API Sözleşmeleri' : 'API Contracts',
      icon: <FileCode2 className="w-3.5 h-3.5" aria-hidden="true" />,
    },
    {
      id: 'impact',
      label: isTr ? 'Değişiklik Etkisi' : 'Change Impact',
      icon: <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />,
    },
    {
      id: 'policies',
      label: isTr ? 'Çalışma Alanı Politikaları' : 'Workspace Policies',
      icon: <Shield className="w-3.5 h-3.5" aria-hidden="true" />,
    },
    {
      id: 'freshness',
      label: isTr ? 'Anlık Görüntü & Tazelik' : 'Snapshot & Freshness',
      icon: <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />,
    },
    {
      id: 'context',
      label: isTr ? 'Ajan Bağlamı' : 'Agent Context',
      icon: <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />,
    },
  ];

  return (
    <section
      data-testid="workspace-intelligence-view"
      aria-label={isTr ? 'Çoklu Depo Çalışma Alanı Zekası' : 'Workspace Intelligence'}
      className="flex flex-col h-full w-full overflow-hidden bg-surface text-ink"
    >
      {/* Top Manifest Bar */}
      <div className="border-b border-line bg-panel px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Layers className="w-4 h-4 text-accent-ink" aria-hidden="true" />
          <h2 className="text-sm font-semibold">
            {isTr ? 'Çoklu Depo Çalışma Alanı (Workspace Intelligence)' : 'Workspace Intelligence'}
          </h2>
          <span className="text-[11px] px-2 py-0.5 rounded border border-line text-muted">
            {isTr ? 'Salt-Okunur · Sıfır Yürütme' : 'Read-Only · Zero-Execution'}
          </span>
        </div>

        <form onSubmit={handleAnalyze} className="flex flex-wrap items-center gap-2 flex-1 max-w-2xl justify-end">
          <label htmlFor="ws-manifest-input" className="sr-only">
            {isTr ? 'Workspace manifest yolu' : 'Workspace manifest path'}
          </label>
          <input
            id="ws-manifest-input"
            data-testid="ws-manifest-input"
            type="text"
            value={manifestPath}
            onChange={(e) => setManifestPath(e.target.value)}
            placeholder="repodna-workspace.yml"
            className="flex-1 min-w-[220px] px-2.5 py-1.5 text-xs rounded border border-line bg-surface text-ink"
          />
          <label className="flex items-center gap-1.5 text-xs text-muted cursor-pointer">
            <input
              type="checkbox"
              checked={useIncremental}
              onChange={(e) => setUseIncremental(e.target.checked)}
            />
            <span>{isTr ? 'Artımlı Önbellek' : 'Incremental Cache'}</span>
          </label>
          <button
            type="submit"
            data-testid="ws-analyze-btn"
            disabled={loading}
            className="px-3 py-1.5 text-xs font-medium rounded bg-accent-solid text-white cursor-pointer disabled:opacity-50"
          >
            {loading
              ? isTr
                ? 'Analiz Ediliyor...'
                : 'Analyzing...'
              : isTr
              ? 'Çalışma Alanını Analiz Et'
              : 'Analyze Workspace'}
          </button>
        </form>
      </div>

      {error && (
        <div
          role="alert"
          data-testid="ws-error-banner"
          className="mx-4 mt-3 px-3 py-2 text-xs rounded border border-rose-500/40 bg-rose-500/10 text-rose-200 flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      {!result ? (
        <div className="flex-1 flex items-center justify-center p-8 text-center">
          <div className="max-w-md space-y-2">
            <Layers className="w-8 h-8 mx-auto text-muted" aria-hidden="true" />
            <h3 className="text-sm font-semibold">
              {isTr
                ? 'Bir repodna-workspace.yml manifesti yükleyin'
                : 'Load an explicit repodna-workspace.yml manifest'}
            </h3>
            <p className="text-xs text-muted">
              {isTr
                ? 'RepoDNA yalnızca açıkça yetkilendirilmiş yerel depoları analiz eder; kaynak kodu çalıştırmaz ve çalışma zamanı ağına bağlanmaz.'
                : 'RepoDNA analyzes only explicitly authorized local repositories without executing target code or probing live runtime networks.'}
            </p>
          </div>
        </div>
      ) : (
        <div className="flex-1 flex flex-col overflow-hidden">
          {/* Summary Strip */}
          <div className="px-4 py-2 border-b border-line bg-panel/60 flex flex-wrap items-center gap-4 text-xs">
            <span>
              <strong>{result.workspace_name}</strong> ({result.workspace_id})
            </span>
            <span>
              {isTr ? 'Depolar:' : 'Repositories:'}{' '}
              <strong>
                {result.snapshot.available_count}/{result.snapshot.repositories.length}
              </strong>
            </span>
            <span>
              {isTr ? 'Bağlantılar:' : 'Edges:'} <strong>{result.topology.edges.length}</strong>
            </span>
            <span>
              {isTr ? 'Servisler:' : 'Services:'} <strong>{result.services.length}</strong>
            </span>
            <span>
              {isTr ? 'Sözleşmeler:' : 'Contracts:'} <strong>{result.contracts.length}</strong>
            </span>
            <span>
              {isTr ? 'Politika:' : 'Policy:'}{' '}
              <strong data-testid="ws-policy-verdict">{result.policy_report.verdict}</strong>
            </span>
            <span>
              {isTr ? 'Tazelik:' : 'Freshness:'}{' '}
              <strong data-testid="ws-consistency-status">
                {freshness?.consistency_status ?? result.snapshot.consistency_status}
              </strong>
            </span>
            <span className="text-muted">
              {isTr
                ? `Yeniden kullanılan: ${result.reused_repositories}, Yeniden hesaplanan: ${result.recomputed_repositories}`
                : `Reused: ${result.reused_repositories}, Recomputed: ${result.recomputed_repositories}`}
            </span>
          </div>

          {/* Sub-navigation */}
          <div
            role="tablist"
            aria-label={isTr ? 'Çalışma alanı görünümleri' : 'Workspace sections'}
            className="px-4 pt-2 border-b border-line flex flex-wrap gap-1"
          >
            {subTabs.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                data-testid={`ws-subtab-${t.id}`}
                aria-selected={subTab === t.id}
                onClick={() => setSubTab(t.id)}
                className={`px-3 py-1.5 text-xs font-medium rounded-t flex items-center gap-1.5 cursor-pointer border-b-2 transition ${
                  subTab === t.id
                    ? 'border-accent-solid text-ink bg-panel'
                    : 'border-transparent text-muted hover:text-ink'
                }`}
              >
                {t.icon}
                <span>{t.label}</span>
              </button>
            ))}
          </div>

          {/* Content Area */}
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {subTab === 'repositories' && (
              <div className="space-y-3" data-testid="ws-panel-repositories">
                {result.snapshot.missing_or_failed_count > 0 && (
                  <div className="p-2.5 rounded border border-amber-500/40 bg-amber-500/10 text-xs flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
                    <span>
                      {isTr
                        ? `${result.snapshot.missing_or_failed_count} depo eksik veya erişilemez. Çalışma alanı eksiksiz (clean) olarak kabul edilemez.`
                        : `${result.snapshot.missing_or_failed_count} repository is missing or inaccessible. Workspace completeness is partial/incomplete.`}
                    </span>
                  </div>
                )}
                <div className="overflow-x-auto border border-line rounded">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-panel border-b border-line text-muted">
                      <tr>
                        <th className="p-2">{isTr ? 'Takma Ad' : 'Alias'}</th>
                        <th className="p-2">{isTr ? 'Durum' : 'Status'}</th>
                        <th className="p-2">{isTr ? 'Diller' : 'Languages'}</th>
                        <th className="p-2">{isTr ? 'Dosya' : 'Files'}</th>
                        <th className="p-2">{isTr ? 'Sağlık' : 'Health'}</th>
                        <th className="p-2">{isTr ? 'Önbellek' : 'Cache'}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {result.snapshot.repositories.map((repo) => (
                        <tr key={repo.repository_id}>
                          <td className="p-2 font-mono font-medium">{repo.alias}</td>
                          <td className="p-2">{repo.status}</td>
                          <td className="p-2">{repo.languages.join(', ') || '—'}</td>
                          <td className="p-2">{repo.total_files}</td>
                          <td className="p-2">
                            {repo.health_score !== null ? `${repo.health_score.toFixed(1)} (${repo.health_grade})` : '—'}
                          </td>
                          <td className="p-2">
                            {repo.reused_from_cache ? (isTr ? 'Yeniden Kullanıldı' : 'Reused') : (isTr ? 'Hesaplandı' : 'Computed')}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {subTab === 'topology' && (
              <div className="space-y-3" data-testid="ws-panel-topology">
                <div className="flex flex-wrap items-center gap-3">
                  <input
                    type="text"
                    data-testid="ws-edge-search"
                    value={edgeQuery}
                    onChange={(e) => setEdgeQuery(e.target.value)}
                    placeholder={isTr ? 'Bağlantı ara...' : 'Filter edges...'}
                    className="px-2.5 py-1 text-xs rounded border border-line bg-surface"
                  />
                  <label className="flex items-center gap-1.5 text-xs cursor-pointer">
                    <input
                      type="checkbox"
                      data-testid="ws-verified-only-toggle"
                      checked={verifiedOnly}
                      onChange={(e) => setVerifiedOnly(e.target.checked)}
                    />
                    <span>{isTr ? 'Yalnızca Doğrulanmış (VERIFIED)' : 'Verified Only'}</span>
                  </label>
                  <span className="text-xs text-muted">
                    {isTr
                      ? `Doğrulanmış Döngüler: ${result.topology.verified_cycles.length} | Aday Döngüler: ${result.topology.candidate_cycles.length}`
                      : `Verified Cycles: ${result.topology.verified_cycles.length} | Candidate Cycles: ${result.topology.candidate_cycles.length}`}
                  </span>
                </div>
                <p className="text-[11px] text-muted">{result.topology.coverage_note}</p>
                <div className="space-y-2">
                  {filteredEdges.length === 0 ? (
                    <p className="text-xs text-muted">
                      {isTr ? 'Filtreyle eşleşen çapraz depo bağlantısı yok.' : 'No cross-repository edges match the current filter.'}
                    </p>
                  ) : (
                    filteredEdges.map((edge) => (
                      <div
                        key={edge.edge_id}
                        data-testid="ws-edge-row"
                        className="p-2.5 rounded border border-line bg-panel text-xs space-y-1"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-semibold">
                            {edge.source_alias} → {edge.target_alias}
                          </span>
                          <div className="flex items-center gap-2">
                            <span className="px-1.5 py-0.5 rounded border border-line text-[11px]">{edge.kind}</span>
                            <span className="px-1.5 py-0.5 rounded border border-line text-[11px] font-medium">
                              {edge.resolution_status} ({Math.round(edge.confidence * 100)}%)
                            </span>
                          </div>
                        </div>
                        <div className="text-muted">{edge.note}</div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}

            {subTab === 'contracts' && (
              <div className="space-y-3" data-testid="ws-panel-contracts">
                {result.contracts.length === 0 ? (
                  <p className="text-xs text-muted">
                    {isTr ? 'Çalışma alanında statik API sözleşmesi bulunamadı.' : 'No static API contracts discovered in this workspace.'}
                  </p>
                ) : (
                  result.contracts.map((c) => (
                    <div key={c.contract_id} className="p-3 rounded border border-line bg-panel text-xs space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold">
                          {c.title} ({c.version}) — <code className="font-mono">{c.repository_alias}</code>
                        </span>
                        <span className="text-muted">
                          {c.format} · {c.support_status} · {c.operations.length}{' '}
                          {isTr ? 'işlem' : 'operations'}
                        </span>
                      </div>
                      <div className="text-muted font-mono text-[11px]">{c.file_path}</div>
                      {c.operations.length > 0 && (
                        <ul className="space-y-1 pl-3 list-disc">
                          {c.operations.slice(0, 15).map((op, i) => (
                            <li key={`${op.method}-${op.path}-${i}`} className="font-mono text-[11px]">
                              {op.method} {op.path}
                              {op.request_required_props.length > 0
                                ? ` [req: ${op.request_required_props.join(', ')}]`
                                : ''}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))
                )}
              </div>
            )}

            {subTab === 'impact' && (
              <div className="space-y-3" data-testid="ws-panel-impact">
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label={isTr ? 'Değişen depo' : 'Changed repository'}
                    data-testid="ws-impact-alias-select"
                    value={changedAlias}
                    onChange={(e) => setChangedAlias(e.target.value)}
                    className="px-2.5 py-1.5 text-xs rounded border border-line bg-surface"
                  >
                    {result.snapshot.repositories.map((r) => (
                      <option key={r.repository_id} value={r.alias}>
                        {r.alias}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    data-testid="ws-compute-impact-btn"
                    onClick={handleComputeImpact}
                    disabled={impactLoading || !changedAlias}
                    className="px-3 py-1.5 text-xs font-medium rounded bg-accent-solid text-white cursor-pointer disabled:opacity-50"
                  >
                    {impactLoading
                      ? isTr
                        ? 'Hesaplanıyor...'
                        : 'Computing...'
                      : isTr
                      ? 'Çapraz Etkiyi Hesapla'
                      : 'Compute Cross-Repo Impact'}
                  </button>
                </div>

                {impactReport && (
                  <div className="space-y-2 text-xs" data-testid="ws-impact-results">
                    <div>
                      <strong>{isTr ? 'Doğrudan Etkilenen Depolar:' : 'Direct Impacts:'}</strong>{' '}
                      {impactReport.direct_impacts.length} |{' '}
                      <strong>{isTr ? 'Dolaylı Etkilenenler:' : 'Transitive Impacts:'}</strong>{' '}
                      {impactReport.transitive_impacts.length}
                    </div>
                    {[...impactReport.direct_impacts, ...impactReport.transitive_impacts].map((item) => (
                      <div key={item.repository_id} className="p-2.5 rounded border border-line bg-panel">
                        <span className="font-mono font-semibold">{item.repository_alias}</span> —{' '}
                        <span>{item.impact_level}</span> (hop {item.hop_distance})
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {subTab === 'policies' && (
              <div className="space-y-2 text-xs" data-testid="ws-panel-policies">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-accent-ink" aria-hidden="true" />
                  <span>
                    {isTr ? 'Genel Politika Kararı:' : 'Overall Policy Verdict:'}{' '}
                    <strong>{result.policy_report.verdict}</strong> ({result.policy_report.evaluated_rules}{' '}
                    {isTr ? 'kural değerlendirildi' : 'rules evaluated'})
                  </span>
                </div>
                {result.policy_report.findings.map((f, idx) => (
                  <div key={`${f.rule_id}-${idx}`} className="p-2.5 rounded border border-line bg-panel">
                    <div className="font-semibold">
                      [{f.verdict}] {f.rule_id} ({f.severity})
                    </div>
                    <div className="text-muted">{f.message}</div>
                  </div>
                ))}
              </div>
            )}

            {subTab === 'freshness' && (
              <div className="space-y-3 text-xs" data-testid="ws-panel-freshness">
                <div className="flex items-center gap-3">
                  <span>
                    {isTr ? 'Anlık Görüntü Vektörü:' : 'Snapshot Vector ID:'}{' '}
                    <code className="font-mono">{result.snapshot.workspace_snapshot_id}</code>
                  </span>
                  <button
                    type="button"
                    data-testid="ws-refresh-freshness-btn"
                    onClick={handleRefreshFreshness}
                    className="px-2.5 py-1 rounded border border-line hover:bg-panel cursor-pointer"
                  >
                    {isTr ? 'Tazeliği Yeniden Doğrula' : 'Re-verify Freshness'}
                  </button>
                </div>
                <p className="text-muted">{result.snapshot.consistency_note}</p>
              </div>
            )}

            {subTab === 'context' && (
              <div className="space-y-3 text-xs" data-testid="ws-panel-context">
                <form onSubmit={handleCompileContext} className="flex flex-wrap items-center gap-2">
                  <input
                    type="text"
                    data-testid="ws-context-task-input"
                    value={contextTask}
                    onChange={(e) => setContextTask(e.target.value)}
                    placeholder={
                      isTr
                        ? 'Örn: Auth endpoint değişikliğinin frontend etkisini incele'
                        : 'e.g., Inspect auth endpoint impact across backend and frontend'
                    }
                    className="flex-1 min-w-[240px] px-2.5 py-1.5 rounded border border-line bg-surface"
                  />
                  <input
                    type="number"
                    min={256}
                    max={32768}
                    value={tokenBudget}
                    onChange={(e) => setTokenBudget(Number(e.target.value) || 2048)}
                    className="w-24 px-2 py-1.5 rounded border border-line bg-surface"
                  />
                  <button
                    type="submit"
                    data-testid="ws-compile-context-btn"
                    disabled={contextLoading || !contextTask.trim()}
                    className="px-3 py-1.5 font-medium rounded bg-accent-solid text-white cursor-pointer disabled:opacity-50"
                  >
                    {contextLoading
                      ? isTr
                        ? 'Derleniyor...'
                        : 'Compiling...'
                      : isTr
                      ? 'Bağlam Paketi Oluştur'
                      : 'Compile Context Pack'}
                  </button>
                </form>

                {contextPack && (
                  <div className="space-y-2" data-testid="ws-context-results">
                    <div className="text-muted">
                      {isTr ? 'Kullanılan Tahmini Token:' : 'Estimated Tokens Used:'}{' '}
                      <strong>
                        {contextPack.used_tokens} / {contextPack.token_budget}
                      </strong>{' '}
                      ({contextPack.tokenizer_mode}) · {contextPack.blocks.length}{' '}
                      {isTr ? 'blok' : 'blocks'}
                    </div>
                    {contextPack.blocks.map((b) => (
                      <div key={b.block_id} className="p-2.5 rounded border border-line bg-panel space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="font-semibold">
                            [{b.repository_alias}] {b.title}
                          </span>
                          <span className="text-muted">~{b.estimated_tokens} tok</span>
                        </div>
                        <pre className="text-[11px] whitespace-pre-wrap font-mono text-muted">{b.content}</pre>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
};
