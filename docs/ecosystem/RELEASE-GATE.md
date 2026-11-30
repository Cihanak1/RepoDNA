# RepoDNA v0.12.0 — Release Gate & Distribution Channel Status

## Distribution Channel Honesty Matrix

| Channel | Status | Notes |
| :--- | :--- | :--- |
| **GitHub Release (`v0.12.0`)** | **READY / PUBLISHED ON RELEASE** | Attaches `repodna-0.12.0-py3-none-any.whl`, `repodna-0.12.0.tar.gz`, `repodna-0.12.0.vsix`, `SHA256SUMS.txt` |
| **PyPI** | **NOT PUBLISHED** | Package name `repodna` is already occupied on PyPI by unrelated project `github.com/repodna/repodna`; OIDC Trusted Publishing workflow is ready and gated behind `vars.ENABLE_PYPI_PUBLISH` |
| **VS Code Marketplace** | **NOT PUBLISHED** | No external Marketplace PAT in this environment; installable `repodna-0.12.0.vsix` verified in clean local VS Code `1.145.2` profile |
| **Open VSX Registry** | **NOT PUBLISHED** | No external Open VSX token in this environment |
| **GitHub Actions Marketplace** | **NOT PUBLISHED** | Usable directly via `Cihanak1/RepoDNA/integrations/github-action@v0.12.0` |
| **Docker Image (Local Host)** | **NOT VERIFIED** | Local Windows Docker Desktop Linux daemon is stopped |
| **Docker Image (GitHub CI)** | **VERIFIED** | Built & runtime-tested non-root (`10001:10001`), `--read-only`, `:ro` mount, `/api/health`, `/api/ecosystem/handshake` in `ubuntu-latest` CI |
| **GHCR Registry** | **NOT PUBLISHED** | Release-gated in `.github/workflows/publish-release.yml` behind `vars.ENABLE_GHCR_PUBLISH` |
