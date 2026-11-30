export type WorkstationMode = 'simple' | 'advanced';
export type SupportedLocale = 'en' | 'tr';
export type ThemePreference = 'light' | 'dark' | 'system';

export const LAYOUT_SCHEMA_VERSION = 2;

export interface WorkstationLayoutPrefs {
  schemaVersion: number;
  leftPanelWidth: number;
  rightPanelWidth: number;
  leftCollapsed: boolean;
  rightCollapsed: boolean;
  highContrast: boolean;
}

export const DEFAULT_LAYOUT_PREFS: WorkstationLayoutPrefs = {
  schemaVersion: LAYOUT_SCHEMA_VERSION,
  leftPanelWidth: 260,
  rightPanelWidth: 340,
  leftCollapsed: false,
  rightCollapsed: false,
  highContrast: false,
};

export interface RecentWorkspaceEntry {
  id: string;
  label: string;
  kind: 'single' | 'multi';
  target: string;
  lastAnalyzedAt: string;
  pinned?: boolean;
}

function getStorage(): Storage | null {
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      return window.localStorage;
    }
  } catch {
    /* Storage unavailable */
  }
  return null;
}

export function readPreference<T>(key: string, fallback: T, validate: (value: unknown) => value is T): T {
  try {
    const storage = getStorage();
    if (!storage) return fallback;
    const raw = storage.getItem(`repodna.${key}`);
    if (raw === null) return fallback;
    const value: unknown = JSON.parse(raw);
    return validate(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

export function savePreference(key: string, value: unknown) {
  try {
    const storage = getStorage();
    if (!storage) return;
    storage.setItem(`repodna.${key}`, JSON.stringify(value));
  } catch {
    /* Storage is optional in restricted contexts */
  }
}

function clampPanelWidth(val: unknown, min: number, max: number, fallback: number): number {
  if (typeof val !== 'number' || !Number.isFinite(val)) return fallback;
  return Math.min(max, Math.max(min, Math.round(val)));
}

export function readLayoutPrefs(): WorkstationLayoutPrefs {
  try {
    const storage = getStorage();
    if (!storage) return { ...DEFAULT_LAYOUT_PREFS };
    const raw = storage.getItem('repodna.layout.v2');
    if (!raw) return { ...DEFAULT_LAYOUT_PREFS };
    const parsed = JSON.parse(raw) as Partial<WorkstationLayoutPrefs>;
    if (!parsed || typeof parsed !== 'object' || parsed.schemaVersion !== LAYOUT_SCHEMA_VERSION) {
      return { ...DEFAULT_LAYOUT_PREFS };
    }
    return {
      schemaVersion: LAYOUT_SCHEMA_VERSION,
      leftPanelWidth: clampPanelWidth(parsed.leftPanelWidth, 180, 460, DEFAULT_LAYOUT_PREFS.leftPanelWidth),
      rightPanelWidth: clampPanelWidth(parsed.rightPanelWidth, 240, 560, DEFAULT_LAYOUT_PREFS.rightPanelWidth),
      leftCollapsed: Boolean(parsed.leftCollapsed),
      rightCollapsed: Boolean(parsed.rightCollapsed),
      highContrast: Boolean(parsed.highContrast),
    };
  } catch {
    return { ...DEFAULT_LAYOUT_PREFS };
  }
}

export function saveLayoutPrefs(prefs: WorkstationLayoutPrefs): void {
  savePreference('layout.v2', {
    ...prefs,
    schemaVersion: LAYOUT_SCHEMA_VERSION,
  });
}

export function resetLayoutPrefs(): WorkstationLayoutPrefs {
  const defaults = { ...DEFAULT_LAYOUT_PREFS };
  saveLayoutPrefs(defaults);
  return defaults;
}

export function readRecentWorkspaces(): RecentWorkspaceEntry[] {
  try {
    const storage = getStorage();
    if (!storage) return [];
    const raw = storage.getItem('repodna.recentWorkspaces.v1');
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (item): item is RecentWorkspaceEntry =>
          Boolean(item) &&
          typeof item === 'object' &&
          typeof (item as RecentWorkspaceEntry).id === 'string' &&
          typeof (item as RecentWorkspaceEntry).label === 'string' &&
          typeof (item as RecentWorkspaceEntry).target === 'string' &&
          ((item as RecentWorkspaceEntry).kind === 'single' || (item as RecentWorkspaceEntry).kind === 'multi')
      )
      .slice(0, 12);
  } catch {
    return [];
  }
}

export function recordRecentWorkspace(entry: Omit<RecentWorkspaceEntry, 'lastAnalyzedAt'>): RecentWorkspaceEntry[] {
  const existing = readRecentWorkspaces().filter((e) => e.id !== entry.id);
  const updated: RecentWorkspaceEntry[] = [
    { ...entry, lastAnalyzedAt: new Date().toISOString() },
    ...existing,
  ].slice(0, 12);
  savePreference('recentWorkspaces.v1', updated);
  return updated;
}

export function removeRecentWorkspace(id: string): RecentWorkspaceEntry[] {
  const updated = readRecentWorkspaces().filter((e) => e.id !== id);
  savePreference('recentWorkspaces.v1', updated);
  return updated;
}
