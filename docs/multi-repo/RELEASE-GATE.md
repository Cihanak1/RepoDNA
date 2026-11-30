# RepoDNA v0.13.0 — Release Gate & Distribution Channel Status

| Channel | Status | Notes |
| :--- | :---: | :--- |
| **GitHub Release (`v0.13.0`)** | **PUBLISHED ON RELEASE** | `repodna-0.13.0-py3-none-any.whl`, `repodna-0.13.0.tar.gz`, `repodna-0.13.0.vsix`, `SHA256SUMS.txt` |
| **PyPI** | **NOT PUBLISHED** | `repodna` is occupied by unrelated project `github.com/repodna/repodna`. Candidate v1.0.0 distribution names (`repodna-engine`, `repodna-cli`, `repodna-toolkit`) documented without unauthorized reservation. |
| **VS Code Marketplace / Open VSX** | **NOT PUBLISHED** | No external publishing tokens; clean-profile VSIX verified locally. |
| **GitHub Actions Marketplace** | **NOT PUBLISHED** | Usable directly via `Cihanak1/RepoDNA/integrations/github-action@v0.13.0`. |
| **Docker (GitHub CI `ubuntu-latest`)** | **VERIFIED** | Non-root `UID 10001`, `--read-only`, `:ro` mount, `/api/ecosystem/handshake` (`mcp_tool_count == 47`). |
| **Docker (Local Windows Host) / GHCR** | **NOT VERIFIED / NOT PUBLISHED** | Local Docker Desktop daemon stopped; GHCR gated behind `vars.ENABLE_GHCR_PUBLISH`. |
