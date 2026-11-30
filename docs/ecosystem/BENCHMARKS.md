# RepoDNA v0.12.0 — Ecosystem Performance Benchmarks

Measured on real repository data (`RepoDNA`, **388 analyzed files**, Python 3.12.10, Windows 11) via `benchmarks/run_v012_ecosystem_benchmarks.py`. Raw JSON output is stored in [v012_ecosystem_benchmarks.json](../../benchmarks/results/v012_ecosystem_benchmarks.json).

| Benchmark | Runs | Min (ms) | Median (ms) | Max (ms) | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `GET /api/ecosystem/handshake` | 15 | 2.670 | **3.393** | 28.440 | Protocol 1.0 negotiation |
| `GET /api/ecosystem/doctor` | 5 | 5.386 | **5.899** | 483.977 | First-run subprocess probe warms cache |
| Validate 4 official plugin packs | 10 | 5.476 | **5.783** | 6.257 | Full YAML + schema + ReDoS validation |
| Core repository analysis (self) | 1 | — | **539.180** | — | 388 files baseline |
| Evaluate 4 plugin packs on self | 5 | 0.849 | **0.925** | 1.024 | **0.172%** overhead of core analysis |

## Artifact Sizes

- VS Code Extension VSIX (`repodna-0.12.0.vsix`): ~29 KB (19 packaged files, zero bundled runtime bloat).
- Plugin evaluation adds **< 1 ms** median latency on a 388-file repository, confirming zero measurable regression on core v0.11.0 performance.
