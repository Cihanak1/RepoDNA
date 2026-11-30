# RepoDNA v0.12.0 — 30-Point Engineering & Security Self-Review

| # | Check | Status | Verification Evidence |
| :---: | :--- | :---: | :--- |
| 1 | Zero target repository code execution | PASS | Static AST + declarative YAML only (`plugins/evaluator.py`) |
| 2 | Zero Python plugin auto-import | PASS | `EXECUTABLE_PLUGIN_DISALLOWED` tested for 6+ keys in `test_ecosystem_plugins_action_and_contracts.py` |
| 3 | ReDoS regex guard active | PASS | `validate_safe_regex` rejects `(a+)+$` (`UNSAFE_REDOS_REGEX`) |
| 4 | Plugin path traversal blocked | PASS | `PATH_OUTSIDE_REPO` verified against `tmp_path` escape |
| 5 | Plugin size & nesting caps enforced | PASS | `MAX_MANIFEST_BYTES=256KiB`, `MAX_YAML_DEPTH=16` |
| 6 | Plugin cache fingerprint determinism | PASS | `compute_plugins_fingerprint` SHA-256 changes on rule edit |
| 7 | Bounded plugin evaluation | PASS | `MAX_FINDINGS_PER_RULE=200`, `MAX_EVAL_TIME_MS=5000` |
| 8 | 4 official example packs valid | PASS | All 4 packs pass `repodna plugin validate` in unit & CI tests |
| 9 | Shared protocol handshake (`1.0`) | PASS | `/api/ecosystem/handshake` compatible + major mismatch tested |
| 10 | Expanded `repodna doctor` | PASS | `/api/ecosystem/doctor` and `repodna doctor --format json` tested |
| 11 | Standardized CLI exit codes (0–4) | PASS | `CLIExitCode` enum used across CLI and GitHub Action |
| 12 | All 42 MCP tools preserved | PASS | Verified via handshake (`mcp_tool_count == 42`) and existing MCP tests |
| 13 | VS Code Workspace Trust `limited` | PASS | `package.json` `restrictedConfigurations` + `src/test/extension.test.ts` |
| 14 | VS Code loopback-only backend URL | PASS | `validateLoopbackUrl` rejects non-loopback hosts in `extension.test.ts` |
| 15 | VS Code UTF-16 Unicode diagnostics | PASS | `src/unicodeRange.ts` verified with emoji & multi-byte chars |
| 16 | VS Code Webview strict CSP nonce | PASS | 128-bit random nonce + HTML escaping verified in `extension.test.ts` |
| 17 | VS Code VSIX builds & installs cleanly | PASS | Clean isolated profile install verified in VS Code `1.145.2` |
| 18 | GitHub Action zero shell interpolation | PASS | `integrations/github-action/action.yml` passes all inputs via `env:` |
| 19 | GitHub Action Git ref validation | PASS | Rejects `;`, `$()`, `--upload-pack`, newlines (`INVALID_CONFIG`) |
| 20 | GitHub Action safe `GITHUB_OUTPUT` | PASS | Randomized `EOF_<24-hex>` delimiters verified |
| 21 | GitHub Action shallow-clone honesty | PASS | Missing baseline reports `incomplete` / `INCONCLUSIVE` / exit `3` |
| 22 | GitHub Action SARIF 2.1.0 validated | PASS | `validate_sarif_document` passes; zero raw secrets leaked |
| 23 | Fork-safe reusable CI templates | PASS | 4 workflows in `examples/workflows/` use `pull_request` + `contents: read` |
| 24 | Docker multi-stage non-root UID 10001 | PASS | `docker/Dockerfile` + CI `ecosystem-integration` asserts `id -u == 10001` |
| 25 | Docker read-only mount & loopback bind | PASS | `docker-compose.yml` uses `/workspace:ro`, `127.0.0.1:8000:8000`, `cap_drop: ALL` |
| 26 | PyPI OIDC Trusted Publishing isolated | PASS | `.github/workflows/publish-release.yml` release-only + `vars.ENABLE_PYPI_PUBLISH` guard |
| 27 | Honest PyPI ownership disclosure | PASS | `repodna` occupied by `github.com/repodna/repodna` → reported `NOT PUBLISHED` |
| 28 | Honest external marketplace reporting | PASS | VS Code Marketplace, Open VSX, GitHub Marketplace, GHCR reported `NOT PUBLISHED` |
| 29 | Zero regression on existing tests | PASS | All 335+ backend & 50 frontend tests preserved and passing |
| 30 | Zero hardcoded/fake benchmarks | PASS | Measured real latencies saved in `benchmarks/results/v012_ecosystem_benchmarks.json` |
