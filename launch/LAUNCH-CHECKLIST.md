# RepoDNA v1.0.0 — Public Launch Checklist

- [x] `v1.0.0` annotated tag & GitHub Release published with `whl`, `tar.gz`, `vsix`, `cdx.json` SBOM, and `SHA256SUMS.txt`
- [x] All 8 GitHub Actions CI jobs green on exact `main` HEAD
- [x] Clean isolated Python 3.12 wheel & sdist installations verified outside source tree
- [x] Real Electron VS Code Extension Host runtime workflow verified
- [x] `SECURITY.md`, `CONTRIBUTING.md`, `README.md`, and `CHANGELOG.md` finalized
- [ ] User reviews and optionally publishes `launch/LINKEDIN-TR.md` or `launch/LINKEDIN-EN.md` manually
- [ ] Optional: Maintainer configures PyPI Trusted Publisher for `repodna-engine` and enables `vars.ENABLE_PYPI_PUBLISH = true`
