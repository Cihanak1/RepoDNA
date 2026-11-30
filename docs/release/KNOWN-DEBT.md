# RepoDNA v1.0.0 — Known Debt & Resolution Plan

| ID | Carryover Item | Target Resolution in v1.0.0 |
| :---: | :--- | :--- |
| `DEBT-01` | PyPI package-name collision (`repodna` occupied by `github.com/repodna/repodna`) | Adopt unambiguous Python distribution name `repodna-engine` (HTTP 404 on PyPI; preserves `import repodna` & `repodna` CLI) across `pyproject.toml`, docs, and `.github/workflows/publish-release.yml` (still `NOT PUBLISHED` without owner PyPI Trusted Publisher setup). |
| `DEBT-02` | VS Code Extension Host tested activation + command registration only (not runtime command execution) | Upgrade `extensions/vscode/src/hostTest/index.ts` to execute real commands (`repodna.doctor`, `repodna.analyzeWorkspace`) against a live loopback RepoDNA backend inside genuine Electron `Code.exe 1.145.2` and verify clean process teardown. |
| `DEBT-03` | Real OSS multi-repo validation covered 1 stack (Pallets) | Expand to **3** genuinely interconnected open-source stacks (Pallets `markupsafe/jinja/flask`, Encode `anyio/httpcore/httpx`, Click/Werkzeug/Flask) at pinned immutable SHAs. |
| `DEBT-04` | Supply-chain SBOM & `SECURITY.md` / `CONTRIBUTING.md` | Generate real CycloneDX 1.5 JSON SBOM (`repodna-1.0.0.cdx.json`), run `npm audit`, publish `SECURITY.md`, `CONTRIBUTING.md`, `THREAT-MODEL.md`, and `PUBLIC-API-FREEZE.md`. |
| `DEBT-05` | Reproducible demo project & public launch assets | Create real static demo workspace (`demo/`), LinkedIn TR/EN drafts (`launch/`), and overhaul `README.md` for v1.0.0 general users. |
