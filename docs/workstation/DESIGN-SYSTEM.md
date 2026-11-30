# RepoDNA v0.14.0 — Design System & Theme Architecture

Defined in [`frontend/src/tokens.css`](../../frontend/src/tokens.css) using native CSS `light-dark()` tokens and zero-slop engineering aesthetics:
- **Themes:** Light, Dark, System preference, and High-Contrast (`:root[data-contrast="high"]` toggled from `WorkstationStatusBar`).
- **Motion:** Respects `@media (prefers-reduced-motion: reduce)` (`--motion-fast: 0ms`, `--motion-fit: 0ms`).
- **Color-Independent Status:** Severity, live connection, and freshness badges pair color with explicit text labels and accessible ARIA attributes.
- **No AI Slop:** Zero decorative gradients, zero neon glows, zero fake KPI cards, zero continuous animations.
