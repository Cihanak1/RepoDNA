# Visual & Real-Browser E2E Validation

- **Playwright Chromium E2E Suite** (`frontend/e2e/professional-workstation.spec.ts` + 7 existing E2E specs) executes against the real FastAPI backend and Vite dev server on GitHub Actions `ubuntu-latest` CI.
- Verifies live `WorkstationStatusBar`, `WorkstationActivityRail`, `UnifiedFindingsView`, `ReportCenterView`, High-Contrast toggle (`data-contrast="high"`), and `WorkspaceIntelligenceView`.
- All existing 5-viewport screenshots (`1920x1080`, `1440x900`, `1366x768`, `768x1024`, `390x844`) and TR/EN workstation views remain preserved.
