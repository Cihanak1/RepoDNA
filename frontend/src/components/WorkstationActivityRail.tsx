import React from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertOctagon,
  FileBarChart2,
  GitCompare,
  Layers,
  Network,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';

export type WorkstationDomain =
  | 'workspace'
  | 'architecture'
  | 'code'
  | 'findings'
  | 'changes'
  | 'agent'
  | 'reports';

export interface WorkstationActivityRailProps {
  activeDomain: WorkstationDomain;
  onSelectDomain: (domain: WorkstationDomain) => void;
  findingsCount?: number;
}

export const WorkstationActivityRail: React.FC<WorkstationActivityRailProps> = ({
  activeDomain,
  onSelectDomain,
  findingsCount = 0,
}) => {
  const { i18n } = useTranslation();
  const isTr = Boolean(i18n.language && i18n.language.toLowerCase().startsWith('tr'));

  const items: Array<{
    id: WorkstationDomain;
    label: string;
    icon: React.ReactNode;
    badge?: number;
  }> = [
    {
      id: 'architecture',
      label: isTr ? 'Mimari' : 'Architecture',
      icon: <Network className="w-4 h-4" aria-hidden="true" />,
    },
    {
      id: 'code',
      label: isTr ? 'Kod Zekası' : 'Code Intel',
      icon: <ShieldCheck className="w-4 h-4" aria-hidden="true" />,
    },
    {
      id: 'findings',
      label: isTr ? 'Bulgular' : 'Findings',
      icon: <AlertOctagon className="w-4 h-4" aria-hidden="true" />,
      badge: findingsCount > 0 ? findingsCount : undefined,
    },
    {
      id: 'changes',
      label: isTr ? 'Değişiklikler' : 'Changes',
      icon: <GitCompare className="w-4 h-4" aria-hidden="true" />,
    },
    {
      id: 'agent',
      label: isTr ? 'Ajan' : 'Agent',
      icon: <Sparkles className="w-4 h-4" aria-hidden="true" />,
    },
    {
      id: 'workspace',
      label: isTr ? 'Çoklu Depo' : 'Workspaces',
      icon: <Layers className="w-4 h-4" aria-hidden="true" />,
    },
    {
      id: 'reports',
      label: isTr ? 'Raporlar' : 'Reports',
      icon: <FileBarChart2 className="w-4 h-4" aria-hidden="true" />,
    },
  ];

  return (
    <nav
      data-testid="workstation-activity-rail"
      aria-label={isTr ? 'Çalışma alanı ana navigasyonu' : 'Primary workstation navigation'}
      className="hidden sm:flex flex-col items-center py-2 px-1 gap-1 border-r border-line bg-panel shrink-0 w-14 select-none"
    >
      {items.map((item) => {
        const active = activeDomain === item.id;
        return (
          <button
            key={item.id}
            type="button"
            data-testid={`rail-${item.id}-btn`}
            aria-label={item.label}
            aria-current={active ? 'page' : undefined}
            title={item.label}
            onClick={() => onSelectDomain(item.id)}
            className={`relative w-11 py-1.5 rounded flex flex-col items-center justify-center gap-0.5 text-[10px] font-medium transition cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-1 ${
              active
                ? 'bg-accent-solid text-white'
                : 'text-muted hover:text-ink hover:bg-raised'
            }`}
          >
            {item.icon}
            <span className="truncate max-w-[42px] leading-tight">{item.label}</span>
            {item.badge !== undefined && (
              <span
                aria-label={`${item.badge} ${isTr ? 'bulgu' : 'findings'}`}
                className="absolute -top-0.5 -right-0.5 px-1 min-w-[16px] h-4 rounded-full bg-danger-solid text-white text-[9px] font-semibold flex items-center justify-center"
              >
                {item.badge > 99 ? '99+' : item.badge}
              </span>
            )}
          </button>
        );
      })}
    </nav>
  );
};
