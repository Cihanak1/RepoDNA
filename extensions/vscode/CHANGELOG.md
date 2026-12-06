# Changelog — RepoDNA VS Code Extension (`Cihanak1.repodna-vscode`)

## [1.0.2] - 2026-12-06

### Fixed
- **Workspace Analysis Endpoint Compatibility (`POST /api/scan`)**: Corrected `runAnalysis()` to call `POST /api/scan` instead of the non-existent `POST /api/analyze` route, resolving HTTP 404 failures against `repodna-engine` `v1.0.1` and `v1.0.2`.
- **Restored Analysis-Dependent Commands**: Restored full end-to-end operation for `repodna.analyzeWorkspace`, `repodna.refreshAnalysis`, `repodna.openArchitecture`, `repodna.showQualityFindings`, `repodna.generateTaskContext`, `repodna.inspectChangeImpact`, and `repodna.verifyChanges`.
- **Response Validation & Observable Status**: Added strict `analysis_id` and JSON response validation in `executeWorkspaceScan()`, preserved stale-generation guards, and exposed structured command outcomes for reliable integration testing.

### Testing
- Added unit regression coverage for `POST /api/scan`, HTTP 404/5xx errors, malformed/incomplete payloads, stale-generation protection, and `analysis_id`-dependent commands.
- Added automated FastAPI OpenAPI route-contract verification covering all extension API endpoints in `extension.ts` and `backend.ts`.
- Hardened the VS Code Extension Host integration suite to assert populated `analysis_id`, zero error states, and real backend outcomes.

## [1.0.1] - 2026-11-30

### Security & Hardening
- Initial VS Code Marketplace release with HMAC-SHA256 loopback handshake verification, `redirect: 'error'` enforcement, `localResourceRoots: []` webview sandboxing, UTF-16 diagnostics, and 6 Activity Bar views.
