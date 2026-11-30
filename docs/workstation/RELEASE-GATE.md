# RepoDNA v0.14.0 — Release Gate & Distribution Channel Status

| Channel / Gate | Status | Notes |
| :--- | :---: | :--- |
| **GitHub Release (`v0.14.0`)** | **PUBLISHED ON RELEASE** | Wheel (with bundled production WebUI!), sdist, VSIX, `SHA256SUMS.txt` |
| **Real VS Code Extension Host** | **VERIFIED** | Electron `Code.exe` `1.145.2` activated `repodna-dev.repodna-vscode` and verified all 12 commands |
| **Real Interconnected OSS Multi-Repo** | **VERIFIED** | `pallets/markupsafe` + `pallets/jinja` + `pallets/flask` (`402` files, `1.0000` precision/recall) |
| **Installed Wheel Production UI** | **VERIFIED** | `GET /` from clean isolated wheel install serves real `<div id="root">` React Workstation |
| **PyPI** | **NOT PUBLISHED** | `repodna` occupied by unrelated project `github.com/repodna/repodna` |
| **VS Code Marketplace / Open VSX / GHCR** | **NOT PUBLISHED** | No external publishing credentials in this environment |
| **Docker (GitHub CI `ubuntu-latest`)** | **VERIFIED** | Multi-stage non-root `UID 10001`, `--read-only`, `:ro` mount, `/api/ecosystem/handshake` |
