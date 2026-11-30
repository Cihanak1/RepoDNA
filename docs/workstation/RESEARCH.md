# RepoDNA v0.14.0 — Professional Workstation Technical Research

## Reference Guidelines & Takeaways

1. **VS Code & JetBrains IDE Ergonomics**: Compact top toolbar + primary navigation rail + resizable docked panels + compact status bar maximize central canvas area while keeping keyboard navigation predictable.
2. **WCAG 2.2 AA & WAI-ARIA APG**: Tabs use `role="tablist"` / `role="tab"` / `aria-selected`; modals trap focus and close on `Escape`; status badges always pair color with explicit text labels; resizable panels expose `role="separator"` with keyboard arrow resizing and `aria-valuenow`.
3. **React Flow Performance**: Stable node/edge identities, bounded progressive rendering for large graphs, and avoiding selection-triggered global layout recomputation keep interaction latency smooth without switching graph engines.
4. **Zero New Heavyweight Dependencies**: RepoDNA's existing React 19 + TypeScript 5.8 + Tailwind CSS v4 + Lucide + React Flow + i18next stack already supports CSS design tokens (`light-dark()`), high-contrast themes, bounded pagination/windowing, and lazy route splitting with zero new supply-chain bloat.
