# RepoDNA — Release Gate & Distribution Channel Status

> **v1.0.1 Verified Status Update:** Both **PyPI** (`repodna-engine` v1.0.1 — https://pypi.org/project/repodna-engine/) and **VS Code Marketplace** (`Cihanak1.repodna-vscode` v1.0.1 — https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode) are now **PUBLISHED**. Open VSX and GitHub Actions Marketplace remain `NOT PUBLISHED`; GHCR is `RELEASE-GATED` behind `vars.ENABLE_GHCR_PUBLISH`.

## Distribution Channel Honesty Matrix (`v1.0.1`)

| Channel | Status | Notes |
| :--- | :--- | :--- |
| **GitHub Release (`v1.0.1`)** | **PUBLISHED** | Attaches `repodna_engine-1.0.1-py3-none-any.whl`, `repodna_engine-1.0.1.tar.gz`, VSIX, CycloneDX 1.5 SBOM, `SHA256SUMS.txt` |
| **PyPI (`repodna-engine`)** | **PUBLISHED (`v1.0.1`)** | Published via OIDC Trusted Publishing at https://pypi.org/project/repodna-engine/ (`pip install repodna-engine`); avoids occupied `repodna` name |
| **VS Code Marketplace** | **PUBLISHED (`v1.0.1`)** | Published as `Cihanak1.repodna-vscode` at https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode |
| **Open VSX Registry** | **NOT PUBLISHED** | Not yet published to Open VSX |
| **GitHub Actions Marketplace** | **NOT PUBLISHED** | Usable directly via `Cihanak1/RepoDNA/integrations/github-action@v1.0.1` |
| **Docker Image (GitHub CI)** | **VERIFIED** | Built & runtime-tested non-root (`10001:10001`), `--read-only`, `:ro` mount, `/api/health`, `/api/ecosystem/handshake` in `ubuntu-latest` CI |
| **GHCR Registry** | **RELEASE-GATED** | Release-gated in `.github/workflows/publish-release.yml` behind `vars.ENABLE_GHCR_PUBLISH` (unauthenticated HTTP 401 is not treated as proof of non-existence) |
