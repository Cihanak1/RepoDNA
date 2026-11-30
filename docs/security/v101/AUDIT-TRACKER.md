# RepoDNA v1.0.1 — Independent Security & Reliability Audit Tracker (FINAL — ALL VERIFIED)

**Baseline SHA:** `65f02ba52f33328b3639bd40c9a07afd8de93ccf` (`v1.0.0`, `274` commits)  
**Target Release:** `v1.0.1` — Security & Reliability Update  
**Independent Reviewer Verdict:** `PASS` (zero Critical or High findings remaining)

---

## Security Findings (`SEC-01` – `SEC-15`)

| Finding ID | Original Severity | Source File & Function | Fix Commit(s) | Regression Test | Fixed-Version Result | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **SEC-01** | CRITICAL | `workspace/manifest.py`, `federation.py`, `mcp/workspace_tools.py`, `mcp/server.py`, `api/app.py` | `6f93094`, `bf92e3b` | `test_v101_sec01_workspace_auth.py` | Fail-closed `authorized_roots`, NTFS junction + all 5 MCP + 4 REST routes verified | `VERIFIED` |
| **SEC-02** | HIGH | `contract/loader.py`, `mcp/server.py` (`tool_get_contract`) | `5d2d6d3`, `f330a0c` | `test_v101_sec02_03_04_evidence_secrets.py::test_sec02_*` | Symlink/containment/size/binary guards + happy-path 3-tuple unpack verified | `VERIFIED` |
| **SEC-03** | HIGH | `history/evidence.py`, `security/validators.py` (`is_sensitive_relative_path`) | `5d2d6d3` | `test_v101_sec02_03_04_evidence_secrets.py::test_sec03_*` | `.env*`, `id_rsa`, `credentials.json`, `.ssh/*` blocked in Git history | `VERIFIED` |
| **SEC-04** | HIGH | `security/validators.py`, `brain/evidence.py`, `agent/safety.py`, `agent/context.py`, `agent/evidence.py` | `21c7c57`, `f330a0c` | `test_v101_sec02_03_04_evidence_secrets.py::test_sec04_*` | Unified redaction active across Brain, History, Legacy Context, Agent, REST, MCP | `VERIFIED` |
| **SEC-05** | HIGH | `api/app.py`, `cli/main.py`, `extensions/vscode/src/{backend,extension}.ts` | `0092dec`, `8fab001`, `f330a0c` | `test_v101_sec05_14_local_auth.py`, `extensions/vscode/src/test/extension.test.ts` | Per-launch `REPODNA_API_TOKEN`, separate `repodna_ui_session` cookie, HMAC `instance_proof` verified | `VERIFIED` |
| **SEC-06** | HIGH | `scripts/generate_sbom.py`, `.github/workflows/ci.yml` | `67795cb` | `test_v101_sec06_15_sbom_supply_chain.py` | Transitive Python + lockfile npm (`68` components, `42` dep nodes), `watchfiles` present, `pip-audit` & `npm audit` 0 CVEs | `VERIFIED` |
| **SEC-07** | MEDIUM | `security/safe_yaml.py`, `workspace/{manifest,contracts,services}.py`, `contract/loader.py`, `plugins/validator.py`, `quality/config.py` | `b7c7ff7`, `f330a0c` | `test_v101_sec07_08_09_10_parsing_live_plugins.py::test_sec07_*` | Zero raw `yaml.safe_load` on untrusted repo YAML; alias bombs rejected in `<1s` | `VERIFIED` |
| **SEC-08** | MEDIUM | `workspace/contracts.py` | `19441d1` | `test_v101_sec07_08_09_10_parsing_live_plugins.py::test_sec08_*` | Explicit paths & globs enforce `not is_symlink()` and `is_safe_subpath` | `VERIFIED` |
| **SEC-09** | MEDIUM | `live/history.py` (`LiveStatePersistence`) | `f5a1504` | `test_v101_sec07_08_09_10_parsing_live_plugins.py::test_sec09_*` | Non-blocking exclusive lock, post-lock `quick_check(1)`, in-lock rebuild, 0 double-quarantine | `VERIFIED` |
| **SEC-10** | MEDIUM | `plugins/validator.py` (`validate_safe_regex`) | `401eacd` | `test_v101_sec07_08_09_10_parsing_live_plugins.py::test_sec10_*` | Structural group-depth ReDoS validator rejects `((a)+)+$`, `(a+){1,50}$`, `.*.*.*.*.*$` | `VERIFIED` |
| **SEC-11** | MEDIUM | `agent/expansion.py` (`ProgressiveContextExpander`) | `b2f9a30`, `f330a0c` | `test_v101_sec02_03_04_evidence_secrets.py::test_sec11_*` | Bounded `safe_read_evidence_file` + 3-tuple unpack verified on valid, oversized, and binary files | `VERIFIED` |
| **SEC-12** | MEDIUM | `security/validators.py` (`redact_secrets_unified`) | `21c7c57` | `test_v101_sec02_03_04_evidence_secrets.py::test_sec04_*` | Full PEM bodies, `github_pat_`, `sk-proj-`, `Bearer`, DB URIs, unquoted assignments redacted | `VERIFIED` |
| **SEC-13** | MEDIUM | `extensions/vscode/src/{backend,extension,webview,diagnostics}.ts` | `8fab001` | `extensions/vscode/src/test/extension.test.ts` | `redirect: 'error'` on all fetches, `localResourceRoots: []`, `realpathSync` containment | `VERIFIED` |
| **SEC-14** | MEDIUM | `api/app.py` (`loopback_security_middleware`) | `0092dec` | `test_v101_sec05_14_local_auth.py::test_sec14_*` | Missing `Host` and production `testserver` rejected with `403 FORBIDDEN_HOST` | `VERIFIED` |
| **SEC-15** | MEDIUM | `.github/workflows/{ci,publish-release}.yml`, `action.yml` | `beb0a42`, `0e29961` | `test_v101_sec06_15_sbom_supply_chain.py::test_sec15_*` | All third-party GitHub Actions pinned to verified 40-char commit SHAs | `VERIFIED` |

---

## Correctness & Reliability Findings (`COR-01` – `COR-04`)

| Finding ID | Severity | Fix Commit(s) | Regression Test | Status |
| :--- | :--- | :--- | :--- | :--- |
| **COR-01** | MEDIUM | `bf92e3b` | `test_v101_sec01_workspace_auth.py::test_cor01_*` | `VERIFIED` |
| **COR-02** | MEDIUM | `e1bf65b` | `test_v101_cor02_03_freshness_cache.py::test_cor02_*` | `VERIFIED` |
| **COR-03** | LOW | `441603f`, `f330a0c` | `test_v101_cor02_03_freshness_cache.py::test_cor03_*` | `VERIFIED` |
| **COR-04** | MEDIUM | `aefce89` | Installed Wheel 20/20 Playwright runs + CI E2E PASS | `VERIFIED` |
