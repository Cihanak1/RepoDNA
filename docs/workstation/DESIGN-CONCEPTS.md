# RepoDNA v0.14.0 — Three Original Design Concepts

## Concept A — IDE-Inspired Docked Workstation (Selected)
- **Layout:** Compact top bar + primary Activity Rail (7 unified domains) + resizable Left Explorer + Central Workbench + Right Inspector + compact Bottom Status Bar.
- **Strengths:** Highest information density without clutter; preserves every existing RepoDNA workstation view as a first-class docked workbench; natural keyboard shortcuts (`Ctrl/Cmd+K`, arrow navigation); clean mobile adaptation (collapsible navigation bar + stacked workbench).
- **Complexity & Risk:** Low migration risk; reuses 100% of verified existing React views while unifying navigation, findings, reports, state persistence, and accessibility.

## Concept B — Investigation-Focused Analytical Workspace
- **Layout:** Full-width master-detail query canvas centered on unified findings and evidence timelines, with the dependency graph demoted to a secondary modal/drawer.
- **Trade-off:** Strong for auditing findings, but degrades architecture exploration and live dependency graph visibility.

## Concept C — Graph-First Architecture Studio
- **Layout:** Permanent full-viewport React Flow canvas with floating translucent overlays for quality, contracts, and agent context.
- **Trade-off:** Floating overlays hurt data-dense table legibility (complexity, clones, contracts, findings), create WCAG contrast/focus-trap hazards, and fail on 390px mobile viewports.

## Evaluation Matrix

| Criterion | Concept A (Docked IDE) | Concept B (Analytical) | Concept C (Graph-First) |
| :--- | :---: | :---: | :---: |
| Information Density & Clarity | **High** | Medium-High | Low (overlay clutter) |
| Graph Exploration Fidelity | **High** | Low | High |
| Existing Feature Preservation | **100% Seamless** | Partial | Awkward |
| WCAG 2.2 AA & Keyboard Flow | **Strong** | Strong | Weak |
| Mobile (`390px`) Adaptation | **Clean** | Moderate | Poor |
