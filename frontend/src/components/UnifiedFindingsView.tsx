import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertOctagon, ArrowUpRight, Search } from 'lucide-react';
import { fetchQualityFindings } from '../api/client';
import type { AnalysisResult } from '../types/repodna';

export interface UnifiedFindingRow {
  id: string;
  source: 'architecture' | 'quality';
  severity: string;
  status: string;
  category: string;
  rule: string;
  title: string;
  file: string | null;
  line: number | null;
}

export interface UnifiedFindingsViewProps {
  result: AnalysisResult;
  onInspectFile: (fileId: string) => void;
}

const PAGE_SIZE = 25;

export const UnifiedFindingsView: React.FC<UnifiedFindingsViewProps> = ({
  result,
  onInspectFile,
}) => {
  const { i18n } = useTranslation();
  const isTr = Boolean(i18n.language && i18n.language.toLowerCase().startsWith('tr'));

  const [qualityRows, setQualityRows] = useState<UnifiedFindingRow[]>([]);
  const [qualityLoading, setQualityLoading] = useState(false);
  const [qualityError, setQualityError] = useState<string | null>(null);

  const [query, setQuery] = useState('');
  const [severityFilter, setSeverityFilter] = useState('all');
  const [sourceFilter, setSourceFilter] = useState<'all' | 'architecture' | 'quality'>('all');
  const [page, setPage] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setQualityLoading(true);
    setQualityError(null);
    fetchQualityFindings(result.analysis_id, { limit: 200 })
      .then((q) => {
        if (cancelled) return;
        const mapped: UnifiedFindingRow[] = (q.items ?? []).map((f) => ({
          id: f.finding_id,
          source: 'quality',
          severity: String(f.severity || 'info').toLowerCase(),
          status: String(f.status || 'active').toUpperCase(),
          category: String(f.category || 'quality'),
          rule: f.rule_id,
          title: f.explanation,
          file: f.file_path ?? null,
          line: f.line_start ?? null,
        }));
        setQualityRows(mapped);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setQualityError(err instanceof Error ? err.message : String(err));
        setQualityRows([]);
      })
      .finally(() => {
        if (!cancelled) setQualityLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [result.analysis_id]);

  const archRows: UnifiedFindingRow[] = useMemo(() => {
    return (result.health_report?.findings ?? []).map((f, idx) => ({
      id: `arch_${idx}_${f.rule_id}`,
      source: 'architecture',
      severity: String(f.severity || 'warning').toLowerCase(),
      status: 'ACTIVE',
      category: 'architecture',
      rule: f.rule_id,
      title: f.title,
      file: f.affected_files?.[0] ?? null,
      line: null,
    }));
  }, [result]);

  const allRows = useMemo(() => [...archRows, ...qualityRows], [archRows, qualityRows]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return allRows.filter((row) => {
      if (sourceFilter !== 'all' && row.source !== sourceFilter) return false;
      if (severityFilter !== 'all' && row.severity !== severityFilter) return false;
      if (q) {
        return (
          row.title.toLowerCase().includes(q) ||
          row.rule.toLowerCase().includes(q) ||
          (row.file ?? '').toLowerCase().includes(q) ||
          row.category.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [allRows, sourceFilter, severityFilter, query]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages - 1);
  const pageItems = filtered.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE);

  return (
    <section
      data-testid="unified-findings-view"
      aria-label={isTr ? 'Birleşik Bulgular İncelemesi' : 'Unified Findings Investigation'}
      className="flex flex-col h-full w-full overflow-hidden bg-surface text-ink"
    >
      <div className="border-b border-line bg-panel px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <AlertOctagon className="w-4 h-4 text-accent" aria-hidden="true" />
          <h2 className="text-sm font-semibold">
            {isTr ? 'Birleşik Bulgular (Mimari + Kod Kalitesi)' : 'Unified Findings (Architecture + Quality)'}
          </h2>
          <span className="text-xs text-muted">
            {filtered.length} / {allRows.length}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2 top-2 text-muted" aria-hidden="true" />
            <input
              type="text"
              data-testid="findings-search-input"
              aria-label={isTr ? 'Bulgu ara' : 'Search findings'}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(0);
              }}
              placeholder={isTr ? 'Kural, dosya veya başlık ara...' : 'Filter by rule, file, or title...'}
              className="pl-7 pr-2.5 py-1 text-xs rounded border border-line bg-surface w-56"
            />
          </div>

          <select
            aria-label={isTr ? 'Kaynak filtresi' : 'Filter by source'}
            data-testid="findings-source-filter"
            value={sourceFilter}
            onChange={(e) => {
              setSourceFilter(e.target.value as 'all' | 'architecture' | 'quality');
              setPage(0);
            }}
            className="px-2 py-1 text-xs rounded border border-line bg-surface"
          >
            <option value="all">{isTr ? 'Tüm Kaynaklar' : 'All Sources'}</option>
            <option value="architecture">{isTr ? 'Mimari' : 'Architecture'}</option>
            <option value="quality">{isTr ? 'Kod Kalitesi' : 'Quality'}</option>
          </select>

          <select
            aria-label={isTr ? 'Önem düzeyi filtresi' : 'Filter by severity'}
            data-testid="findings-severity-filter"
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value);
              setPage(0);
            }}
            className="px-2 py-1 text-xs rounded border border-line bg-surface"
          >
            <option value="all">{isTr ? 'Tüm Önem Düzeyleri' : 'All Severities'}</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="warning">Warning</option>
            <option value="medium">Medium</option>
            <option value="info">Info</option>
          </select>
        </div>
      </div>

      {qualityError && (
        <div role="status" className="mx-4 mt-2 px-3 py-1.5 text-xs rounded border border-line bg-panel text-muted">
          {isTr
            ? `Kod kalitesi bulguları yüklenemedi (${qualityError}); mimari bulguları gösteriliyor.`
            : `Quality findings unavailable (${qualityError}); showing architecture findings.`}
        </div>
      )}

      <div className="flex-1 overflow-auto p-4">
        {qualityLoading && allRows.length === 0 ? (
          <p className="text-xs text-muted">{isTr ? 'Bulgular yükleniyor...' : 'Loading findings...'}</p>
        ) : pageItems.length === 0 ? (
          <p className="text-xs text-muted" data-testid="findings-empty-state">
            {isTr
              ? 'Mevcut filtrelerle eşleşen bulgu yok. Not: Sıfır bulgu, çalışma zamanı doğrulamasının yerini almaz.'
              : 'No findings match the current filters. Note: zero static findings does not replace runtime testing.'}
          </p>
        ) : (
          <div className="border border-line rounded overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-panel border-b border-line text-muted">
                <tr>
                  <th scope="col" className="p-2">{isTr ? 'Önem' : 'Severity'}</th>
                  <th scope="col" className="p-2">{isTr ? 'Durum' : 'Status'}</th>
                  <th scope="col" className="p-2">{isTr ? 'Kaynak / Kural' : 'Source / Rule'}</th>
                  <th scope="col" className="p-2">{isTr ? 'Açıklama' : 'Description'}</th>
                  <th scope="col" className="p-2">{isTr ? 'Konum' : 'Location'}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {pageItems.map((row) => (
                  <tr key={row.id} data-testid="unified-finding-row" className="hover:bg-panel/60">
                    <td className="p-2 font-mono uppercase text-[11px]">{row.severity}</td>
                    <td className="p-2 font-mono text-[11px]">{row.status}</td>
                    <td className="p-2 font-mono text-[11px]">
                      {row.source} · {row.rule}
                    </td>
                    <td className="p-2">{row.title}</td>
                    <td className="p-2 font-mono text-[11px]">
                      {row.file ? (
                        <button
                          type="button"
                          onClick={() => onInspectFile(row.file!)}
                          className="inline-flex items-center gap-1 text-accent hover:underline cursor-pointer"
                        >
                          <span>
                            {row.file}
                            {row.line ? `:${row.line}` : ''}
                          </span>
                          <ArrowUpRight className="w-3 h-3" aria-hidden="true" />
                        </button>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="border-t border-line bg-panel px-4 py-2 flex items-center justify-between text-xs text-muted">
        <span>
          {isTr
            ? `Sayfa ${safePage + 1} / ${totalPages} (sayfa başına en fazla ${PAGE_SIZE} kayıt)`
            : `Page ${safePage + 1} of ${totalPages} (bounded to ${PAGE_SIZE} rows per page)`}
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={safePage === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            className="px-2 py-0.5 rounded border border-line disabled:opacity-40 cursor-pointer"
          >
            {isTr ? 'Önceki' : 'Previous'}
          </button>
          <button
            type="button"
            disabled={safePage >= totalPages - 1}
            onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
            className="px-2 py-0.5 rounded border border-line disabled:opacity-40 cursor-pointer"
          >
            {isTr ? 'Sonraki' : 'Next'}
          </button>
        </div>
      </div>
    </section>
  );
};
