# RepoDNA v0.13.0 — Multi-Repository Benchmarks

Measured via [`benchmarks/run_v013_multi_repo_benchmarks.py`](../../benchmarks/run_v013_multi_repo_benchmarks.py) (raw JSON: [`v013_multi_repo_benchmarks.json`](../../benchmarks/results/v013_multi_repo_benchmarks.json), Python 3.12.10, Windows 11).

> **Disclosure:** These measurements evaluate deterministic synthetic multi-repository workspaces (`2`, `5`, `10` repos) under static zero-execution analysis — NOT live production microservice telemetry.

| Workspace Size | Cold (ms) | Warm Median (ms) | Warm Reused | Single-Edit (ms) | Edit Reused / Recomputed | Impact (ms) | Context (ms) | Fixture Precision / Recall |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **2 repos** | 218.00 | 98.32 | 2/2 | 156.61 | 1 / 1 | 0.029 | 0.126 | 1.0000 / 1.0000 |
| **5 repos** | 408.08 | 239.10 | 5/5 | 286.02 | 4 / 1 | 0.037 | 0.202 | 1.0000 / 1.0000 |
| **10 repos** | 768.01 | 476.31 | 10/10 | 508.71 | 9 / 1 | 0.031 | 0.360 | 1.0000 / 1.0000 |

- **OpenAPI Parse + Compatibility Diff**: `10.498 ms`
- **Global Context Token Budget Compliance**: `100%` (`168`, `453`, `928` ≤ `2048` budget).
