import React from 'react';
import { useTranslation } from 'react-i18next';
import { Contrast, RotateCcw, Shield } from 'lucide-react';
import { APP_VERSION } from '../version';
import type { WorkstationMode } from '../utils/preferences';

export interface WorkstationStatusBarProps {
  repoName: string | null;
  totalFiles: number;
  liveStatus: string;
  workstationMode: WorkstationMode;
  highContrast: boolean;
  onToggleMode: () => void;
  onToggleHighContrast: () => void;
  onResetLayout: () => void;
}

export const WorkstationStatusBar: React.FC<WorkstationStatusBarProps> = ({
  repoName,
  totalFiles,
  liveStatus,
  workstationMode,
  highContrast,
  onToggleMode,
  onToggleHighContrast,
  onResetLayout,
}) => {
  const { i18n } = useTranslation();
  const isTr = Boolean(i18n.language && i18n.language.toLowerCase().startsWith('tr'));

  return (
    <footer
      data-testid="workstation-status-bar"
      role="contentinfo"
      aria-label={isTr ? 'Çalışma alanı durum çubuğu' : 'Workstation status bar'}
      className="h-7 px-3 border-t border-line bg-panel text-[11px] text-muted flex items-center justify-between gap-3 shrink-0 select-none overflow-x-auto"
    >
      <div className="flex items-center gap-3 min-w-0">
        <span className="flex items-center gap-1 font-medium text-ink truncate">
          <Shield className="w-3 h-3 text-accent shrink-0" aria-hidden="true" />
          <span>{repoName ?? (isTr ? 'Depo seçilmedi' : 'No repository loaded')}</span>
        </span>
        {repoName && (
          <span>
            {totalFiles} {isTr ? 'dosya' : 'files'}
          </span>
        )}
        <span className="px-1.5 py-0.5 rounded border border-line text-[10px]">
          {isTr ? 'Canlı:' : 'Live:'} {liveStatus}
        </span>
        <span className="hidden md:inline text-[10px]">
          {isTr ? 'Salt-Okunur · Sıfır Yürütme · 47 MCP' : 'Read-Only · Zero-Execution · 47 MCP'}
        </span>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <button
          type="button"
          data-testid="statusbar-mode-toggle"
          onClick={onToggleMode}
          className="px-1.5 py-0.5 rounded hover:bg-raised text-ink cursor-pointer"
          title={isTr ? 'Basit / Gelişmiş mod değiştir' : 'Toggle Simple / Advanced mode'}
        >
          {workstationMode === 'simple'
            ? isTr
              ? 'Mod: Basit'
              : 'Mode: Simple'
            : isTr
            ? 'Mod: Gelişmiş'
            : 'Mode: Advanced'}
        </button>
        <button
          type="button"
          data-testid="statusbar-contrast-toggle"
          aria-pressed={highContrast}
          onClick={onToggleHighContrast}
          className="px-1.5 py-0.5 rounded hover:bg-raised flex items-center gap-1 cursor-pointer"
          title={isTr ? 'Yüksek kontrast temasını değiştir' : 'Toggle high contrast'}
        >
          <Contrast className="w-3 h-3" aria-hidden="true" />
          <span className="hidden sm:inline">{isTr ? 'Kontrast' : 'Contrast'}</span>
        </button>
        <button
          type="button"
          data-testid="statusbar-reset-layout"
          onClick={onResetLayout}
          className="px-1.5 py-0.5 rounded hover:bg-raised flex items-center gap-1 cursor-pointer"
          title={isTr ? 'Panel yerleşimini sıfırla' : 'Reset panel layout'}
        >
          <RotateCcw className="w-3 h-3" aria-hidden="true" />
          <span className="hidden sm:inline">{isTr ? 'Yerleşimi Sıfırla' : 'Reset Layout'}</span>
        </button>
        <span className="font-mono text-[10px]">v{APP_VERSION}</span>
      </div>
    </footer>
  );
};
