# Responsible Release Handling Plan — RepoDNA v1.0.0 -> v1.0.1

## Immutability Commitment
- Existing Git tag `v1.0.0` (`65f02ba52f33328b3639bd40c9a07afd8de93ccf`) and its uploaded GitHub Release artifacts and SHA-256 digests MUST NOT be rewritten, deleted, or silently replaced.
- External registry publication workflows (`ENABLE_PYPI_PUBLISH`, `ENABLE_GHCR_PUBLISH`, VS Code Marketplace, Open VSX) remain **disabled** until `v1.0.1` passes all mandatory release gates.

## Proposed v1.0.0 GitHub Release Note Correction (Maintainer Action)
1. Replace the erroneous `repodna serve --port 8000` snippet in the `v1.0.0` GitHub Release description with `repodna start --port 8000`.
2. Prepend the following interim upgrade advisory once `v1.0.1` is published:

> **Security & Reliability Notice:** Users of `v1.0.0` should upgrade to `v1.0.1`, which hardens workspace authorization boundaries, contract and historical evidence file access, unified secret redaction, local API session authentication, bounded YAML/regex processing, and CycloneDX 1.5 SBOM accuracy.

## Disclosure Hygiene
- Public PR descriptions and commit messages summarize root causes and mitigations responsibly without publishing weaponized exploit payloads.
- GitHub Private Vulnerability Reporting and GitHub Security Advisories remain the recommended disclosure channel (see `SECURITY.md`).
- `SECURITY.md` supported versions table will be updated to `>= 1.0.1` upon verified `v1.0.1` release.
