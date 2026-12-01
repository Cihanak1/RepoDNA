# Python Packaging & PyPI Publishing Policy

## Verified PyPI Distribution (`repodna-engine`)

- **PyPI Status**: **PUBLISHED** (`v1.0.1`)
- **Live Package URL**: https://pypi.org/project/repodna-engine/
- **Install Command**:

```bash
pip install repodna-engine
repodna start --open-browser
```

### PyPI Package Naming Disclosure

The package name **`repodna`** on PyPI is registered by an unrelated third-party project (`https://github.com/repodna/repodna`). RepoDNA does **not** use or collide with `repodna` on PyPI.

- **Distribution name on PyPI**: `repodna-engine`
- **Python import name**: `import repodna`
- **CLI entry point**: `repodna`

## Release Artifacts & Integrity

Every GitHub Release builds and verifies standard PEP 517 artifacts attached to the release with SHA-256 checksums and a CycloneDX 1.5 SBOM:
- `repodna_engine-1.0.1-py3-none-any.whl` (includes the bundled production React Workstation UI)
- `repodna_engine-1.0.1.tar.gz`
- `SHA256SUMS.txt`

Publishing is handled via release-gated **PyPI OIDC Trusted Publishing** (`id-token: write`, `environment: pypi`, zero static API tokens) in `.github/workflows/publish-release.yml`.
