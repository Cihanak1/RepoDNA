# Product Security Review (v0.14.0)

- **WebUI Asset Path Containment:** `serve_workstation_asset()` resolves and checks `target.relative_to(assets_root)` (`test_webui_serving.py` verifies `../../pyproject.toml` returns `400`/`404`).
- **Safe `localStorage` Persistence:** Only layout geometry, theme/contrast flags, and sanitized recent-workspace metadata are stored — zero raw source code or secrets.
- **Zero-Execution & Read-Only MCP:** All `47` MCP tools remain strictly read-only; zero target code execution across all single-repo and multi-repo workflows.
- **Real VS Code Extension Host Isolation:** `extensions/vscode/scripts/run-host-test.mjs` uses isolated temp `--user-data-dir` and `--extensions-dir`, verifying all 12 commands inside genuine Electron `Code.exe` (`1.145.2`) without modifying user profiles.
