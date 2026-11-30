# Accessibility & Keyboard-First Workflows (WCAG 2.2 AA)

- **Activity Rail & Status Bar:** Semantic `<nav aria-label>` with `aria-current="page"`, `<footer role="contentinfo">`, visible focus outlines (`--focus-ring`), and high-contrast toggle (`aria-pressed`).
- **Tables & Tabs:** Proper `<th scope="col">` table headers in `UnifiedFindingsView` and `WorkspaceIntelligenceView`, `role="tablist"` / `role="tab"` / `aria-selected`.
- **Keyboard Navigation:** Full `Ctrl/Cmd+K` Command Palette, `Escape` modal dismissal, and keyboard-accessible panel resizers (`PanelResizer`).
- **TR/EN Localization:** All new v0.14.0 workstation views (`WorkstationActivityRail`, `WorkstationStatusBar`, `UnifiedFindingsView`, `ReportCenterView`, `WorkspaceIntelligenceView`) support dynamic TR/EN switching.
