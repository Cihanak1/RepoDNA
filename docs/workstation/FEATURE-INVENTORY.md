# RepoDNA v0.14.0 — Complete Feature Inventory (100% Preserved)

| Feature | Existing Component / Endpoint | Unified v0.14.0 Domain | Preserved? |
| :--- | :--- | :--- | :---: |
| First-Run Launchpad & Onboarding | `Launchpad.tsx`, `OnboardingTour.tsx` | Workspace / Onboarding | YES |
| Architecture Studio (Graph + Explorer + Inspector) | `DependencyGraph.tsx`, `ExplorerSidebar.tsx`, `InspectorPanel.tsx` | Architecture | YES |
| Code Intelligence (Brain / Symbols / Evidence) | `IntelligenceWorkstation.tsx`, `CodeExplorerView.tsx`, `SymbolRelationshipView.tsx`, `EvidenceInspectorView.tsx` | Code Intelligence | YES |
| Deep Code Quality (Complexity, Duplicates, Unused, Test Map, SARIF) | `CodeQualityWorkstationView.tsx`, `/api/analyses/{id}/quality` | Code Intelligence + Unified Findings | YES |
| Architecture Guardian & Contracts | `GuardianOverview.tsx`, `ContractInspector.tsx` | Architecture + Unified Findings | YES |
| Repository Passport | `PassportViewer.tsx` | Reports & Architecture | YES |
| Git Time Machine | `TimeMachineWorkstation.tsx` | Changes | YES |
| Live Architecture Workstation | `LiveWorkstationView.tsx` | Changes | YES |
| Refactoring Advisor | `RefactoringAdvisorView.tsx` | Architecture / Findings | YES |
| AI Agent Intelligence Workstation | `AgentIntelligenceWorkstationView.tsx` | Agent Intelligence | YES |
| Multi-Repository Workspace Intelligence | `WorkspaceIntelligenceView.tsx`, `/api/workspaces/*` | Workspace | YES |
| Command Palette & Global Search | `CommandPaletteDialog.tsx` | Global Shell (`Ctrl/Cmd+K`) | YES |
| Health Report & Exports | `HealthReportView.tsx`, `/api/analyses/{id}/export/*` | Unified Report Center | YES |
| Cache & Performance Management | `HeaderBar.tsx` cache dialog, `/api/performance/*` | Settings / Status Bar | YES |
| 47 Read-Only MCP Tools | `repodna.mcp.server` | MCP Protocol | YES |
