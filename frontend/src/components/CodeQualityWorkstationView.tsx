import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  Copy,
  Download,
  ExternalLink,
  FileCode2,
  FlaskConical,
  Gauge,
  GitCompare,
  Ghost,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import {
  fetchQualityComplexity,
  fetchQualityDuplicates,
  fetchQualityFindings,
  fetchQualityOverview,
  fetchQualitySymbolImpact,
  fetchQualityTestMap,
  fetchQualityUnused,
  getQualitySarifUrl,
} from '../api/client';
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
import type { WorkstationMode } from '../utils/preferences';

type QualitySubTab =
  | 'overview'
  | 'findings'
  | 'complexity'
  | 'duplicates'
  | 'unused'
  | 'tests'
  | 'impact';

interface CodeQualityWorkstationViewProps {
  analysisId: string | null;
  baseAnalysisId?: string | null;
  workstationMode: WorkstationMode;
  qualityFreshness?: string | null;
  onInspectFileInGraph: (filePath: string) => void;
}

export const CodeQualityWorkstationView: React.FC<CodeQualityWorkstationViewProps> = ({
  analysisId,
  baseAnalysisId = null,
  workstationMode,
  qualityFreshness = null,
  onInspectFileInGraph,
}) => {
  const { t } = useTranslation();
  const [subTab, setSubTab] = useState<QualitySubTab>('overview');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [overview, setOverview] = useState<QualityOverviewResponse | null>(null);
  const [findingsPage, setFindingsPage] = useState<PaginatedResponse<QualityFinding> | null>(null);
  const [complexityPage, setComplexityPage] = useState<PaginatedResponse<SymbolComplexityMetric> | null>(null);
  const [duplicatesPage, setDuplicatesPage] = useState<PaginatedResponse<CloneGroup> | null>(null);
  const [unusedPage, setUnusedPage] = useState<PaginatedResponse<UnusedCodeCandidate> | null>(null);
  const [testMapPage, setTestMapPage] = useState<PaginatedResponse<TestMappingEntry> | null>(null);
  const [impactReport, setImpactReport] = useState<SymbolImpactReport | null>(null);

  // Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [severityFilter, setSeverityFilter] = useState('');
  const [languageFilter, setLanguageFilter] = useState('');
  const [complexitySort, setComplexitySort] = useState<'cyclomatic' | 'nesting' | 'length' | 'parameters'>('cyclomatic');
  const [expandedSymbolId, setExpandedSymbolId] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    if (!analysisId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchQualityOverview(analysisId, refreshTick === 0)
      .then((data) => {
        if (!cancelled) setOverview(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load quality overview.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [analysisId, refreshTick]);

  useEffect(() => {
    if (!analysisId) return;
    let cancelled = false;
    if (subTab === 'findings') {
      fetchQualityFindings(analysisId, {
        q: searchQuery || undefined,
        category: categoryFilter || undefined,
        severity: severityFilter || undefined,
        language: languageFilter || undefined,
        limit: 50,
      })
        .then((d) => { if (!cancelled) setFindingsPage(d); })
        .catch(() => {});
    } else if (subTab === 'complexity') {
      fetchQualityComplexity(analysisId, {
        q: searchQuery || undefined,
        language: languageFilter || undefined,
        sort_by: complexitySort,
        limit: 50,
      })
        .then((d) => { if (!cancelled) setComplexityPage(d); })
        .catch(() => {});
    } else if (subTab === 'duplicates') {
      fetchQualityDuplicates(analysisId, { language: languageFilter || undefined, limit: 50 })
        .then((d) => { if (!cancelled) setDuplicatesPage(d); })
        .catch(() => {});
    } else if (subTab === 'unused') {
      fetchQualityUnused(analysisId, { language: languageFilter || undefined, limit: 50 })
        .then((d) => { if (!cancelled) setUnusedPage(d); })
        .catch(() => {});
    } else if (subTab === 'tests') {
      fetchQualityTestMap(analysisId, { language: languageFilter || undefined, limit: 50 })
        .then((d) => { if (!cancelled) setTestMapPage(d); })
        .catch(() => {});
    } else if (subTab === 'impact') {
      fetchQualitySymbolImpact(analysisId, baseAnalysisId || undefined)
        .then((d) => { if (!cancelled) setImpactReport(d); })
        .catch(() => {});
    }
    return () => {
      cancelled = true;
    };
  }, [analysisId, baseAnalysisId, subTab, searchQuery, categoryFilter, severityFilter, languageFilter, complexitySort, refreshTick]);

  if (!analysisId) {
    return (
      <section className="p-6 max-w-4xl mx-auto" data-testid="quality-empty-state">
        <div className="border border-line rounded-lg bg-panel p-6">
          <h2 className="text-base font-semibold text-ink m-0 mb-2">{t('quality.title')}</h2>
          <p className="text-xs text-muted m-0">{t('quality.noAnalysis')}</p>
        </div>
      </section>
    );
  }

  return (
    <section
      className="flex-1 overflow-auto p-4 md:p-5 bg-canvas text-ink"
      data-testid="quality-workstation-view"
      aria-label={t('quality.title')}
    >
      <div className="max-w-7xl mx-auto flex flex-col gap-4">
        {/* Header Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-base font-bold m-0 text-ink flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-accent" aria-hidden="true" />
                {t('quality.title')}
              </h2>
              {overview && (
                <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-panel border border-line text-muted">
                  {overview.ruleset_fingerprint}
                </span>
              )}
              {qualityFreshness && (
                <span
                  data-testid="quality-freshness-badge"
                  className={`text-[11px] font-mono px-2 py-0.5 rounded border ${
                    qualityFreshness === 'VERIFIED_CURRENT'
                      ? 'bg-success/15 text-success border-success/40'
                      : 'bg-warning/15 text-warning border-warning/40'
                  }`}
                >
                  {qualityFreshness}
                </span>
              )}
            </div>
            <p className="text-xs text-muted m-0 mt-1">{t('quality.subtitle')}</p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              data-testid="quality-refresh-btn"
              onClick={() => setRefreshTick((v) => v + 1)}
              className="px-2.5 py-1 rounded-md bg-panel hover:bg-raised border border-line text-xs font-medium text-ink flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              {t('quality.refresh')}
            </button>
            <a
              href={getQualitySarifUrl(analysisId)}
              download={`repodna-quality-${overview?.repo_name ?? 'report'}.sarif.json`}
              data-testid="quality-sarif-export-link"
              className="px-2.5 py-1 rounded-md bg-panel hover:bg-raised border border-line text-xs font-medium text-ink flex items-center gap-1.5 no-underline"
            >
              <Download className="w-3.5 h-3.5 text-accent" aria-hidden="true" />
              SARIF 2.1.0
            </a>
          </div>
        </div>

        {/* Sub-navigation */}
        <div role="tablist" aria-label={t('quality.sections')} className="flex flex-wrap gap-1.5 bg-panel p-1 rounded-lg border border-line">
          {(
            [
              ['overview', t('quality.tabs.overview'), ShieldCheck],
              ['findings', t('quality.tabs.findings'), AlertTriangle],
              ['complexity', t('quality.tabs.complexity'), Gauge],
              ['duplicates', t('quality.tabs.duplicates'), Copy],
              ['unused', t('quality.tabs.unused'), Ghost],
              ['tests', t('quality.tabs.tests'), FlaskConical],
              ['impact', t('quality.tabs.impact'), GitCompare],
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={subTab === id}
              data-testid={`quality-subtab-${id}`}
              onClick={() => setSubTab(id)}
              className={`px-2.5 py-1 rounded-md text-xs font-medium flex items-center gap-1.5 cursor-pointer ${
                subTab === id ? 'bg-accent-solid text-white' : 'text-muted hover:text-ink'
              }`}
            >
              <Icon className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{label}</span>
            </button>
          ))}
        </div>

        {error && (
          <div role="alert" className="p-3 rounded-lg border border-danger/40 bg-danger/10 text-danger text-xs">
            {error}
          </div>
        )}
        {loading && !overview && (
          <div role="status" className="p-4 text-xs text-muted">
            {t('common.loading')}
          </div>
        )}

        {/* OVERVIEW */}
        {subTab === 'overview' && overview && (
          <div className="flex flex-col gap-4" data-testid="quality-overview-panel">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <div className="border border-line rounded-lg bg-panel p-3">
                <div className="text-[11px] text-muted">{t('quality.metrics.activeFindings')}</div>
                <div className="text-lg font-bold font-mono text-ink mt-1">{overview.active_findings}</div>
                <div className="text-[11px] text-muted mt-0.5">
                  C:{overview.severity_distribution.critical} · W:{overview.severity_distribution.warning} · I:{overview.severity_distribution.info}
                </div>
              </div>
              <div className="border border-line rounded-lg bg-panel p-3">
                <div className="text-[11px] text-muted">{t('quality.metrics.cloneGroups')}</div>
                <div className="text-lg font-bold font-mono text-ink mt-1">{overview.duplicates_summary.total_clone_groups}</div>
                <div className="text-[11px] text-muted mt-0.5">
                  {overview.duplicates_summary.incomplete_coverage ? t('quality.incompleteCoverage') : 'Type-1 / Type-2'}
                </div>
              </div>
              <div className="border border-line rounded-lg bg-panel p-3">
                <div className="text-[11px] text-muted">{t('quality.metrics.unusedCandidates')}</div>
                <div className="text-lg font-bold font-mono text-ink mt-1">{overview.unused_candidates_count}</div>
                <div className="text-[11px] text-muted mt-0.5">{t('quality.conservativeHint')}</div>
              </div>
              <div className="border border-line rounded-lg bg-panel p-3">
                <div className="text-[11px] text-muted">{t('quality.metrics.debtIndex')}</div>
                <div className="text-lg font-bold font-mono text-ink mt-1">{overview.technical_debt.total_debt_index}</div>
                <div className="text-[11px] text-muted mt-0.5">
                  {t('quality.coverageLabel')}: {overview.technical_debt.coverage_pct}%
                </div>
              </div>
            </div>

            {overview.syntax_error_files_count > 0 && (
              <div className="p-3 rounded-lg border border-warning/40 bg-warning/10 text-xs text-warning">
                {t('quality.syntaxErrorsBanner', { count: overview.syntax_error_files_count })}
              </div>
            )}

            {/* Hotspots */}
            <div className="border border-line rounded-lg bg-panel p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-muted m-0 mb-3">
                {t('quality.topHotspots')}
              </h3>
              {overview.complexity_hotspots.length === 0 ? (
                <p className="text-xs text-muted m-0">{t('quality.noComplexityData')}</p>
              ) : (
                <div className="flex flex-col gap-2">
                  {overview.complexity_hotspots.slice(0, 5).map((m) => (
                    <div key={m.symbol_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2 last:border-0 last:pb-0 text-xs">
                      <div className="min-w-0">
                        <span className="font-mono font-semibold text-ink">{m.qualified_name || m.symbol_name}</span>
                        <span className="text-muted ml-2 font-mono">{m.file_path}:{m.line_start}</span>
                      </div>
                      <div className="flex items-center gap-2 font-mono">
                        <span>CC: {m.cyclomatic_complexity ?? t('quality.unknown')}</span>
                        <span>Nest: {m.max_nesting_depth ?? t('quality.unknown')}</span>
                        <button
                          type="button"
                          onClick={() => onInspectFileInGraph(m.file_path)}
                          className="text-accent hover:underline cursor-pointer flex items-center gap-1"
                        >
                          <ExternalLink className="w-3 h-3" aria-hidden="true" />
                          {t('quality.inspectGraph')}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Limitations & Advanced Diagnostics */}
            <div className="border border-line rounded-lg bg-panel p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-muted m-0 mb-2">
                {t('quality.limitationsTitle')}
              </h3>
              <ul className="m-0 pl-4 text-xs text-muted space-y-1">
                {overview.limitations.map((lim, idx) => (
                  <li key={idx}>{lim}</li>
                ))}
              </ul>
              {workstationMode === 'advanced' && (
                <div className="mt-3 pt-3 border-t border-line text-[11px] font-mono text-muted flex flex-wrap gap-3">
                  <span>engine={overview.engine_version}</span>
                  <span>cache_hit={String(overview.cache_hit)}</span>
                  <span>duration={overview.duration_ms}ms</span>
                  <span>supported_files={overview.supported_files_count}</span>
                  <span>unsupported_files={overview.unsupported_files_count}</span>
                </div>
              )}
            </div>
          </div>
        )}

        {/* FINDINGS */}
        {subTab === 'findings' && (
          <div className="flex flex-col gap-3" data-testid="quality-findings-panel">
            <div className="flex flex-wrap gap-2">
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder={t('quality.searchPlaceholder')}
                aria-label={t('quality.searchPlaceholder')}
                className="flex-1 min-w-48 bg-panel border border-line rounded-md px-2.5 py-1 text-xs text-ink"
              />
              <select
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                aria-label={t('quality.filterCategory')}
                className="bg-panel border border-line rounded-md px-2 py-1 text-xs text-ink"
              >
                <option value="">{t('quality.allCategories')}</option>
                <option value="complexity">Complexity</option>
                <option value="duplication">Duplication</option>
                <option value="unused_code">Unused Code</option>
                <option value="coupling">Coupling</option>
                <option value="test_gap">Test Mapping Gap</option>
                <option value="security_signal">Security Signal</option>
              </select>
              <select
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                aria-label={t('quality.filterSeverity')}
                className="bg-panel border border-line rounded-md px-2 py-1 text-xs text-ink"
              >
                <option value="">{t('quality.allSeverities')}</option>
                <option value="critical">Critical</option>
                <option value="warning">Warning</option>
                <option value="info">Info</option>
              </select>
              <input
                type="text"
                value={languageFilter}
                onChange={(e) => setLanguageFilter(e.target.value)}
                placeholder={t('quality.filterLanguage')}
                aria-label={t('quality.filterLanguage')}
                className="w-32 bg-panel border border-line rounded-md px-2 py-1 text-xs text-ink"
              />
            </div>

            <div className="border border-line rounded-lg bg-panel divide-y divide-line">
              {!findingsPage || findingsPage.items.length === 0 ? (
                <div className="p-4 text-xs text-muted">{t('quality.noFindings')}</div>
              ) : (
                findingsPage.items.map((f) => (
                  <div key={f.finding_id} className="p-3 flex flex-col gap-1 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className={`font-mono px-1.5 py-0.5 rounded text-[11px] uppercase ${
                          f.severity === 'critical'
                            ? 'bg-danger/15 text-danger'
                            : f.severity === 'warning'
                            ? 'bg-warning/15 text-warning'
                            : 'bg-accent/15 text-accent'
                        }`}>
                          {f.severity}
                        </span>
                        <span className="font-mono font-semibold text-ink">{f.rule_id}</span>
                        <span className="font-mono text-muted">{f.file_path}:{f.line_start}</span>
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-canvas border border-line text-muted">
                          {f.confidence}
                        </span>
                        {f.status === 'SUPPRESSED' && (
                          <span className="text-[11px] px-1.5 py-0.5 rounded bg-warning/15 text-warning">
                            SUPPRESSED
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => onInspectFileInGraph(f.file_path)}
                        className="text-accent hover:underline cursor-pointer flex items-center gap-1"
                      >
                        <FileCode2 className="w-3.5 h-3.5" aria-hidden="true" />
                        {t('quality.inspectGraph')}
                      </button>
                    </div>
                    <p className="m-0 text-ink">{f.explanation}</p>
                    {f.suggested_action && <p className="m-0 text-muted">{f.suggested_action}</p>}
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {/* COMPLEXITY */}
        {subTab === 'complexity' && (
          <div className="flex flex-col gap-3" data-testid="quality-complexity-panel">
            <div className="flex flex-wrap items-center gap-2">
              <label className="text-xs text-muted" htmlFor="complexity-sort-select">{t('quality.sortBy')}:</label>
              <select
                id="complexity-sort-select"
                value={complexitySort}
                onChange={(e) => setComplexitySort(e.target.value as 'cyclomatic' | 'nesting' | 'length' | 'parameters')}
                className="bg-panel border border-line rounded-md px-2 py-1 text-xs text-ink"
              >
                <option value="cyclomatic">Cyclomatic</option>
                <option value="nesting">Nesting Depth</option>
                <option value="length">Length</option>
                <option value="parameters">Parameters</option>
              </select>
            </div>
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr className="text-left text-[11px] text-muted">
                    <th className="p-2">Symbol</th>
                    <th className="p-2">File</th>
                    <th className="p-2">CC</th>
                    <th className="p-2">Nesting</th>
                    <th className="p-2">Params</th>
                    <th className="p-2">Lines</th>
                  </tr>
                </thead>
                <tbody className="text-xs">
                  {complexityPage?.items.map((m) => (
                    <React.Fragment key={m.symbol_id}>
                      <tr
                        className="border-t border-line hover:bg-raised cursor-pointer"
                        onClick={() => setExpandedSymbolId(expandedSymbolId === m.symbol_id ? null : m.symbol_id)}
                      >
                        <th className="p-2 font-mono font-medium text-ink">{m.qualified_name || m.symbol_name}</th>
                        <td className="p-2 font-mono text-muted">{m.file_path}:{m.line_start}</td>
                        <td className="p-2 font-mono">{m.cyclomatic_complexity ?? t('quality.unknown')}</td>
                        <td className="p-2 font-mono">{m.max_nesting_depth ?? t('quality.unknown')}</td>
                        <td className="p-2 font-mono">{m.parameter_count ?? t('quality.unknown')}</td>
                        <td className="p-2 font-mono">{m.function_length}</td>
                      </tr>
                      {expandedSymbolId === m.symbol_id && (
                        <tr className="bg-canvas">
                          <td colSpan={6} className="p-3 text-xs">
                            <div className="font-semibold mb-1">{t('quality.contributors')} ({m.contributors.length})</div>
                            {m.contributors.length === 0 ? (
                              <span className="text-muted">{t('quality.noBranches')}</span>
                            ) : (
                              <div className="flex flex-wrap gap-1.5 font-mono text-[11px]">
                                {m.contributors.slice(0, 20).map((c, idx) => (
                                  <span key={idx} className="px-1.5 py-0.5 rounded bg-panel border border-line">
                                    L{c.line}: {c.construct_kind} (+{c.cyclomatic_delta}, depth={c.nesting_depth})
                                  </span>
                                ))}
                              </div>
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* DUPLICATES */}
        {subTab === 'duplicates' && (
          <div className="flex flex-col gap-3" data-testid="quality-duplicates-panel">
            {duplicatesPage?.incomplete_coverage && (
              <div className="p-2.5 rounded border border-warning/40 bg-warning/10 text-xs text-warning">
                {t('quality.incompleteCoverage')}: {duplicatesPage.incomplete_reason}
              </div>
            )}
            {!duplicatesPage || duplicatesPage.items.length === 0 ? (
              <div className="p-4 border border-line rounded-lg bg-panel text-xs text-muted">{t('quality.noDuplicates')}</div>
            ) : (
              duplicatesPage.items.map((grp) => (
                <div key={grp.clone_group_id} className="border border-line rounded-lg bg-panel p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold">{grp.clone_group_id}</span>
                      <span className="px-1.5 py-0.5 rounded bg-canvas border border-line font-mono text-[11px]">{grp.clone_type}</span>
                      <span className="text-muted font-mono">{grp.token_count} tokens × {grp.occurrence_count}</span>
                    </div>
                    <span className="text-[11px] font-mono text-muted">{grp.confidence}</span>
                  </div>
                  <p className="m-0 mb-2 text-muted">{grp.explanation}</p>
                  <div className="flex flex-col gap-1 font-mono text-[11px]">
                    {grp.locations.map((loc, idx) => (
                      <div key={idx} className="flex items-center justify-between gap-2">
                        <span>{loc.file_path}:{loc.line_start}-{loc.line_end}</span>
                        <button
                          type="button"
                          onClick={() => onInspectFileInGraph(loc.file_path)}
                          className="text-accent hover:underline cursor-pointer"
                        >
                          {t('quality.inspectGraph')}
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {/* UNUSED CANDIDATES */}
        {subTab === 'unused' && (
          <div className="flex flex-col gap-3" data-testid="quality-unused-panel">
            <div className="p-2.5 rounded border border-line bg-panel text-xs text-muted">
              {unusedPage?.disclosure || t('quality.unusedDisclosure')}
            </div>
            <div className="border border-line rounded-lg bg-panel divide-y divide-line">
              {!unusedPage || unusedPage.items.length === 0 ? (
                <div className="p-4 text-xs text-muted">{t('quality.noUnused')}</div>
              ) : (
                unusedPage.items.map((u) => (
                  <div key={u.candidate_id} className="p-3 text-xs flex flex-col gap-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-ink">{u.qualified_name || u.symbol_name}</span>
                      <span className="font-mono text-muted">{u.file_path}:{u.line_start} · {u.confidence}</span>
                    </div>
                    <p className="m-0 text-ink">{u.explanation}</p>
                    <p className="m-0 text-[11px] text-muted">{u.known_limitations[0]}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {/* TEST RELATIONSHIPS */}
        {subTab === 'tests' && (
          <div className="flex flex-col gap-3" data-testid="quality-tests-panel">
            <div className="p-2.5 rounded border border-line bg-panel text-xs text-muted">
              {testMapPage?.disclosure || t('quality.testMappingDisclosure')}
            </div>
            <div className="border border-line rounded-lg bg-panel divide-y divide-line">
              {!testMapPage || testMapPage.items.length === 0 ? (
                <div className="p-4 text-xs text-muted">{t('quality.noTestMapping')}</div>
              ) : (
                testMapPage.items.map((e) => (
                  <div key={e.production_file} className="p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-mono font-semibold text-ink">{e.production_file}</div>
                      <div className="text-muted text-[11px]">{e.explanation}</div>
                    </div>
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-canvas border border-line">
                      {e.relationship_kind}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {/* SYMBOL IMPACT */}
        {subTab === 'impact' && (
          <div className="flex flex-col gap-3" data-testid="quality-impact-panel">
            {impactReport ? (
              <>
                <div className="p-3 rounded-lg border border-line bg-panel text-xs">
                  <div className="font-semibold text-ink">{impactReport.summary_text}</div>
                </div>
                <div className="border border-line rounded-lg bg-panel divide-y divide-line">
                  {impactReport.items.length === 0 ? (
                    <div className="p-4 text-xs text-muted">{t('quality.noImpactChanges')}</div>
                  ) : (
                    impactReport.items.map((it, idx) => (
                      <div key={idx} className="p-3 text-xs flex flex-col gap-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold">{it.qualified_name || it.symbol_name}</span>
                          <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-canvas border border-line">
                            {it.change_kind}
                          </span>
                        </div>
                        <p className="m-0 text-muted">{it.explanation}</p>
                        {it.is_potential_breaking && (
                          <span className="text-danger text-[11px] font-medium">{it.breaking_reason}</span>
                        )}
                      </div>
                    ))
                  )}
                </div>
              </>
            ) : (
              <div className="p-4 text-xs text-muted">{t('common.loading')}</div>
            )}
          </div>
        )}
      </div>
    </section>
  );
};
