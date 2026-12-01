# RepoDNA — Launch Metrics Tracking System

This tracking system records **only real, verifiable metrics** from accessible APIs. It never fabricates download figures, star counts, or traffic estimates.

## Data Sources

| Channel | Source Endpoint | Auth Required | Metrics Captured |
| :--- | :--- | :---: | :--- |
| **GitHub Repo** | `gh api repos/Cihanak1/RepoDNA` | Public (or `gh`) | Stars, forks, watchers, open issues |
| **GitHub Traffic (14-day rolling)** | `gh api repos/Cihanak1/RepoDNA/traffic/{views,clones,popular/referrers}` | Maintainer (`repo` scope) | 14-day views, unique visitors, clones, unique cloners, top referrers |
| **PyPI (`repodna-engine`)** | `pypi.org/pypi/repodna-engine/json` + `pypistats.org/api/packages/repodna-engine/recent` | None (Public) | Latest version, last day / week / month downloads *(note: pypistats lags ~24–48h after initial publish)* |
| **VS Code Marketplace** | Visual Studio Marketplace Gallery API (`Cihanak1.repodna-vscode`) | None (Public) | Latest version, installs, downloads, average rating, rating count |

## Usage

Run locally once per week (or before/after each launch milestone) to append a timestamped JSON snapshot:

```bash
python scripts/launch_metrics.py --output launch/metrics-snapshots/snapshot-YYYY-MM-DD.json
```

> **Note on GitHub Traffic Retention:** GitHub only retains traffic (`views`, `clones`, `referrers`) for a rolling **14-day window**. Running `scripts/launch_metrics.py` weekly preserves historical launch trends without requiring third-party analytics trackers or telemetry in RepoDNA itself.
