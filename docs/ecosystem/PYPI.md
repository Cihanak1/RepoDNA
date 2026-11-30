# Python Packaging & PyPI Publishing Policy

## Honest PyPI Ownership Disclosure

During baseline verification (`GET https://pypi.org/pypi/repodna/json`), we confirmed that the package name **`repodna`** is already registered on PyPI (version `0.1.0`) by an unrelated third-party project (`https://github.com/repodna/repodna`).

Consequently:
- **PyPI Status**: `NOT PUBLISHED`
- RepoDNA v0.12.0 **does not** attempt to publish under the occupied `repodna` name.
- `.github/workflows/publish-release.yml` implements a secure, release-gated **PyPI OIDC Trusted Publishing** job (`id-token: write`, `environment: pypi`, zero static API tokens) explicitly gated behind repository variable `vars.ENABLE_PYPI_PUBLISH == 'true'` until package name ownership or a distinct PyPI package name is decided by the repository maintainer.

## Verified Installable Python Distributions

Every release builds and verifies standard PEP 517 artifacts attached directly to the GitHub Release:
- `repodna-0.12.0-py3-none-any.whl`
- `repodna-0.12.0.tar.gz`
- `SHA256SUMS.txt`

Users can install directly from the GitHub Release wheel or tarball into any Python 3.12+ virtual environment:

```bash
pip install repodna-0.12.0-py3-none-any.whl
```
