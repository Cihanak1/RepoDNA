# Frontend State Architecture & Safe Persistence (`preferences.ts`)

- **Versioned Layout Schema (`LAYOUT_SCHEMA_VERSION = 2`):** `readLayoutPrefs()`, `saveLayoutPrefs()`, and `resetLayoutPrefs()` validate types, clamp panel widths (`180..460px` / `240..560px`), and recover gracefully from corrupted `localStorage` JSON.
- **Recent Workspaces (`repodna.recentWorkspaces.v1`):** Stores sanitized metadata only (never raw source files or sensitive context packs). Removing a recent entry never touches files on disk.
- **Async Request Cancellation:** `UnifiedFindingsView` cancels in-flight quality fetches on unmount or `analysis_id` switch so stale responses never overwrite active workspace state.
