# Performance & Real Multi-Repository Benchmarks

- **Frontend Bundle (`vite build`):**
  - `index.js`: `827.80 kB` (`227.51 kB` gzip) — minimal delta (+5 kB gzip) for full Activity Rail, Status Bar, Unified Findings, Report Center, and Multi-Repository UI.
  - `UnifiedFindingsView`: bounded to `25` rows/page (`PAGE_SIZE = 25`), preventing DOM explosion on large finding lists.
- **Real Open-Source Multi-Repository Validation** ([`v014_real_multi_repo_validation.json`](../../benchmarks/results/v014_real_multi_repo_validation.json)):
  - **Repositories:** `pallets/markupsafe@3.0.2` (`28ace20b`), `pallets/jinja@3.1.5` (`877f6e51`), `pallets/flask@3.1.0` (`ab814966`) — `402` real files.
  - **Precision / Recall:** **1.0000 / 1.0000** (`flask -> jinja`, `jinja -> markupsafe`).
  - **Cold / Warm Analysis:** `3,675.03 ms` → `957.19 ms` (`3/3` repos reused).
  - **Cross-Repo Impact (`markupsafe` → `jinja` → `flask`):** `0.053 ms`.
  - **Global Context Compilation:** `0.217 ms` (`292 / 2048` tokens).
