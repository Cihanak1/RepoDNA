# RepoDNA — Launch Metrics Tracking System

This tracking system records **only real, verifiable metrics** from accessible APIs. It never fabricates download figures, star counts, or traffic estimates.

## Data Sources & Metric Semantics (Downloads/Clones ≠ Unique Users)

| Channel | Source Endpoint | Auth Required | Metrics Captured & Interpretation Caveat |
| :--- | :--- | :---: | :--- |
| **GitHub Repo** | `gh api repos/Cihanak1/RepoDNA` | Public (or `gh`) | Stars, forks, watchers, open issues |
| **GitHub Traffic (14-day rolling)** | `gh api repos/Cihanak1/RepoDNA/traffic/{views,clones,popular/referrers}` | Maintainer (`repo` scope) | `traffic_14d_views` / `traffic_14d_unique_visitors` (browser traffic) vs. `traffic_14d_clones` / `traffic_14d_unique_cloners`. **Important:** Git clones include CI runners, bots, automated mirrors, and repeat checkouts — **never** equate total clones or unique cloners with active human users. |
| **PyPI (`repodna-engine`)** | `pypi.org/pypi/repodna-engine/json` + `pypistats.org/api/packages/repodna-engine/recent` | None (Public) | `downloads_last_day/week/month` (lags ~24–48h after publish). **Important:** PyPI downloads include CI pipelines, mirrors, and automated indexers — **not** unique human installations. |
| **VS Code Marketplace** | Visual Studio Marketplace Gallery API (`Cihanak1.repodna-vscode`) | None (Public) | `downloads` (total gallery downloads/updates) vs. `installs` (unique install counter when populated by the gallery API), `average_rating`, `rating_count`. **Important:** Never conflate `downloads` with `installs` or active daily users. |

## Usage

Run locally once per week (or before/after each launch milestone) to append a timestamped JSON snapshot:

```bash
python scripts/launch_metrics.py --output launch/metrics-snapshots/snapshot-YYYY-MM-DD.json
```

> **Note on GitHub Traffic Retention:** GitHub only retains traffic (`views`, `clones`, `referrers`) for a rolling **14-day window**. Running `scripts/launch_metrics.py` weekly preserves historical launch trends without requiring third-party analytics trackers or telemetry in RepoDNA itself.
