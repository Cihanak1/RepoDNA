# RepoDNA v0.14.0 — Selected Design Decision

**Selected Approach:** **Concept A — IDE-Inspired Docked Workstation** with **Unified 7-Domain Information Architecture** and backward-compatible sub-view switching.

## Unified 7-Domain Navigation

1. **Workspace** — Single-repo Launchpad/Onboarding + Multi-Repository Workspace Intelligence + Recent Workspaces
2. **Architecture** — Studio Graph + Guardian + Contracts + Refactoring Advisor + Passport
3. **Code Intelligence** — Brain Explorer + Deep Code Quality (Complexity, Duplicates, Unused, Test Map)
4. **Unified Findings** — Cross-category investigation table (Architecture, Quality, Security Signals, Policies) with bounded pagination & severity/status filters
5. **Changes** — Live Architecture Workstation + Git Time Machine
6. **Agent Intelligence** — Task Context Compiler, Repo Map, Preflight, Patch Inspection, Postflight
7. **Report Center** — Unified JSON, HTML, SARIF, Passport, and Workspace export hub with provenance & limitations disclosure

All legacy tab IDs (`studio`, `intelligence`, `report`, `guardian`, `passport`, `timemachine`, `advisor`, `live`, `quality`, `agent`, `workspace`) remain mapped seamlessly so existing workflows, deep links, keyboard shortcuts, and Playwright tests continue to work without regression.
