#!/usr/bin/env python3
"""Collect real, publicly/authenticated accessible RepoDNA launch metrics.

Sources:
- GitHub Repository & Traffic API (via `gh api` when authenticated, else public REST API)
- PyPI JSON API & pypistats.org recent downloads API (`repodna-engine`)
- Visual Studio Marketplace Gallery API (`Cihanak1.repodna-vscode`)

Never invents or interpolates missing figures; unavailable metrics are recorded as `null`
with an explicit reason.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

OWNER = "Cihanak1"
REPO = "RepoDNA"
PYPI_PACKAGE = "repodna-engine"
VSCODE_EXTENSION = "Cihanak1.repodna-vscode"


def _http_json(url: str, *, method: str = "GET", data: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[Any | None, str | None]:
    req_headers = {"User-Agent": "RepoDNA-LaunchMetrics/1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8")), None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def _gh_api(endpoint: str) -> tuple[Any | None, str | None]:
    try:
        proc = subprocess.run(
            ["gh", "api", endpoint],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            return None, (proc.stderr or proc.stdout).strip() or f"gh exit {proc.returncode}"
        return json.loads(proc.stdout), None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def collect_github() -> dict[str, Any]:
    repo_data, repo_err = _gh_api(f"repos/{OWNER}/{REPO}")
    if repo_data is None:
        repo_data, repo_err = _http_json(f"https://api.github.com/repos/{OWNER}/{REPO}")

    views_data, views_err = _gh_api(f"repos/{OWNER}/{REPO}/traffic/views")
    clones_data, clones_err = _gh_api(f"repos/{OWNER}/{REPO}/traffic/clones")
    referrers_data, referrers_err = _gh_api(f"repos/{OWNER}/{REPO}/traffic/popular/referrers")

    return {
        "repository": f"{OWNER}/{REPO}",
        "stars": repo_data.get("stargazers_count") if isinstance(repo_data, dict) else None,
        "forks": repo_data.get("forks_count") if isinstance(repo_data, dict) else None,
        "watchers": repo_data.get("subscribers_count") if isinstance(repo_data, dict) else None,
        "open_issues": repo_data.get("open_issues_count") if isinstance(repo_data, dict) else None,
        "repo_error": repo_err if repo_data is None else None,
        "traffic_14d_views": views_data.get("count") if isinstance(views_data, dict) else None,
        "traffic_14d_unique_visitors": views_data.get("uniques") if isinstance(views_data, dict) else None,
        "traffic_views_error": views_err if views_data is None else None,
        "traffic_14d_clones": clones_data.get("count") if isinstance(clones_data, dict) else None,
        "traffic_14d_unique_cloners": clones_data.get("uniques") if isinstance(clones_data, dict) else None,
        "traffic_clones_error": clones_err if clones_data is None else None,
        "top_referrers": referrers_data if isinstance(referrers_data, list) else None,
        "referrers_error": referrers_err if referrers_data is None else None,
    }


def collect_pypi() -> dict[str, Any]:
    meta, meta_err = _http_json(f"https://pypi.org/pypi/{PYPI_PACKAGE}/json")
    stats, stats_err = _http_json(f"https://pypistats.org/api/packages/{PYPI_PACKAGE}/recent")

    recent = stats.get("data", {}) if isinstance(stats, dict) else {}
    return {
        "package": PYPI_PACKAGE,
        "latest_version": meta.get("info", {}).get("version") if isinstance(meta, dict) else None,
        "meta_error": meta_err if meta is None else None,
        "downloads_last_day": recent.get("last_day"),
        "downloads_last_week": recent.get("last_week"),
        "downloads_last_month": recent.get("last_month"),
        "stats_error": stats_err if stats is None else None,
    }


def collect_vscode_marketplace() -> dict[str, Any]:
    payload = json.dumps({
        "filters": [{"criteria": [{"filterType": 7, "value": VSCODE_EXTENSION}]}],
        "flags": 914,
    }).encode("utf-8")
    data, err = _http_json(
        "https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery",
        method="POST",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json;api-version=3.0-preview.1",
        },
    )

    version = None
    stats_map: dict[str, float] = {}
    if isinstance(data, dict):
        exts = data.get("results", [{}])[0].get("extensions", [])
        if exts:
            ext = exts[0]
            versions = ext.get("versions", [])
            if versions:
                version = versions[0].get("version")
            for item in ext.get("statistics", []):
                name = item.get("statisticName")
                val = item.get("value")
                if name is not None and val is not None:
                    stats_map[str(name)] = float(val)

    return {
        "extension": VSCODE_EXTENSION,
        "latest_version": version,
        "installs": int(stats_map["install"]) if "install" in stats_map else None,
        "downloads": int(stats_map["downloadCount"]) if "downloadCount" in stats_map else None,
        "average_rating": stats_map.get("averagerating"),
        "rating_count": int(stats_map["ratingcount"]) if "ratingcount" in stats_map else None,
        "error": err if data is None else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect real RepoDNA launch metrics snapshot.")
    parser.add_argument("--output", type=Path, help="Optional JSON file path to write snapshot.")
    args = parser.parse_args()

    snapshot = {
        "collected_at_utc": datetime.now(UTC).isoformat(),
        "metric_definitions_note": (
            "Raw download/clone counts include CI runners, bots, mirrors, and repeat fetches; "
            "never equate downloads or clones with unique human users. Distinguish "
            "traffic_14d_unique_visitors/cloners from totals and VS Code Marketplace downloads from installs."
        ),
        "github": collect_github(),
        "pypi": collect_pypi(),
        "vscode_marketplace": collect_vscode_marketplace(),
    }

    rendered = json.dumps(snapshot, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
