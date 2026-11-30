import React from 'react';
import { useTranslation } from 'react-i18next';
import { Download, FileBarChart2, FileCode2, FileJson, ShieldCheck } from 'lucide-react';
import { getExportUrl } from '../api/client';
import type { AnalysisResult } from '../types/repodna';
import { APP_VERSION } from '../version';

export interface ReportCenterViewProps {
  result: AnalysisResult;
  onOpenPassport: () => void;
  onOpenHealthReport: () => void;
}

export const ReportCenterView: React.FC<ReportCenterViewProps> = ({
  result,
  onOpenPassport,
  onOpenHealthReport,
}) => {
  const { i18n } = useTranslation();
  const isTr = Boolean(i18n.language && i18n.language.toLowerCase().startsWith('tr'));

  const sarifUrl = `/api/analyses/${encodeURIComponent(result.analysis_id)}/quality?format=sarif`;
  const jsonUrl = getExportUrl(result.analysis_id, 'json');
  const htmlUrl = getExportUrl(result.analysis_id, 'html');

  return (
    <section
      data-testid="report-center-view"
      aria-label={isTr ? 'Birleşik Rapor Merkezi' : 'Unified Report Center'}
      className="flex flex-col h-full w-full overflow-y-auto bg-surface text-ink p-4 space-y-4"
    >
      <div className="border border-line rounded bg-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <FileBarChart2 className="w-4 h-4 text-accent" aria-hidden="true" />
            <h2 className="text-sm font-semibold">
              {isTr ? 'Rapor Merkezi (Report Center)' : 'Report Center'}
            </h2>
          </div>
          <p className="text-xs text-muted">
            {isTr
              ? 'Tüm dışa aktarımlar mevcut statik analiz anlık görüntüsünden deterministik olarak üretilir.'
              : 'All exports are generated deterministically from the active static analysis snapshot.'}
          </p>
        </div>

        <div className="text-xs text-muted font-mono space-y-0.5 text-right">
          <div>
            {result.repo_name} ({result.total_files} {isTr ? 'dosya' : 'files'})
          </div>
          <div>
            Analysis ID: {result.analysis_id} · RepoDNA v{APP_VERSION}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="border border-line rounded bg-panel p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold">
            <FileJson className="w-4 h-4 text-accent" aria-hidden="true" />
            <span>{isTr ? 'Mimari Analiz Raporu (JSON / HTML)' : 'Architecture Analysis Report (JSON / HTML)'}</span>
          </div>
          <p className="text-xs text-muted">
            {isTr
              ? 'Tam bağımlılık grafiği, sağlık puanı, döngüler ve bulguları içerir.'
              : 'Includes full dependency graph, architecture health score, cycles, and findings.'}
          </p>
          <div className="flex flex-wrap gap-2 pt-1">
            <a
              href={jsonUrl}
              download
              data-testid="report-download-json"
              className="px-2.5 py-1 text-xs rounded border border-line hover:bg-raised inline-flex items-center gap-1"
            >
              <Download className="w-3 h-3" aria-hidden="true" />
              <span>JSON</span>
            </a>
            <a
              href={htmlUrl}
              download
              data-testid="report-download-html"
              className="px-2.5 py-1 text-xs rounded border border-line hover:bg-raised inline-flex items-center gap-1"
            >
              <Download className="w-3 h-3" aria-hidden="true" />
              <span>HTML</span>
            </a>
            <button
              type="button"
              onClick={onOpenHealthReport}
              className="px-2.5 py-1 text-xs rounded bg-accent-solid text-white cursor-pointer"
            >
              {isTr ? 'Önizlemeyi Aç' : 'Open Preview'}
            </button>
          </div>
        </div>

        <div className="border border-line rounded bg-panel p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold">
            <ShieldCheck className="w-4 h-4 text-accent" aria-hidden="true" />
            <span>{isTr ? 'Kod Kalitesi SARIF 2.1.0 Raporu' : 'Code Quality SARIF 2.1.0 Report'}</span>
          </div>
          <p className="text-xs text-muted">
            {isTr
              ? 'GitHub Code Scanning ve CI araçları için doğrulanmış SARIF 2.1.0 çıktısı.'
              : 'Validated SARIF 2.1.0 output for GitHub Code Scanning and CI pipelines.'}
          </p>
          <div className="flex flex-wrap gap-2 pt-1">
            <a
              href={sarifUrl}
              download
              data-testid="report-download-sarif"
              className="px-2.5 py-1 text-xs rounded border border-line hover:bg-raised inline-flex items-center gap-1"
            >
              <Download className="w-3 h-3" aria-hidden="true" />
              <span>SARIF 2.1.0</span>
            </a>
          </div>
        </div>

        <div className="border border-line rounded bg-panel p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold">
            <FileCode2 className="w-4 h-4 text-accent" aria-hidden="true" />
            <span>{isTr ? 'Repository Passport (Kanıt Pasaportu)' : 'Repository Passport'}</span>
          </div>
          <p className="text-xs text-muted">
            {isTr
              ? 'Yapılandırılmış mimari kimlik, dil dağılımı ve kanıt özetini inceleyin veya dışa aktarın.'
              : 'Inspect or export structured repository identity, language coverage, and evidence summary.'}
          </p>
          <div className="flex flex-wrap gap-2 pt-1">
            <button
              type="button"
              data-testid="report-open-passport"
              onClick={onOpenPassport}
              className="px-2.5 py-1 text-xs rounded bg-accent-solid text-white cursor-pointer"
            >
              {isTr ? 'Pasaportu Aç' : 'Open Passport'}
            </button>
          </div>
        </div>
      </div>

      <div className="border border-line rounded bg-panel/60 p-3 text-[11px] text-muted">
        {isTr
          ? 'Sınırlar: Tüm raporlar statik AST ve yapısal inceleme çıktılarıdır; hedef kod yürütülmemiştir ve çalışma zamanı test kapsamının yerini almaz.'
          : 'Limitations: All reports reflect static AST and structural inspection only; target repository code is never executed and reports do not replace runtime tests.'}
      </div>
    </section>
  );
};
