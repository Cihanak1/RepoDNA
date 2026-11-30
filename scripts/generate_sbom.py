"""Generates a genuine CycloneDX 1.5 JSON SBOM for RepoDNA v1.0.0 release artifacts.

Enumerates actual installed Python runtime dependencies (via importlib.metadata) and
production Node frontend dependencies (from frontend/package.json) with valid PURLs.
"""

from __future__ import annotations

import importlib.metadata
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from repodna import __version__

REPO_ROOT = Path(__file__).resolve().parents[1]


def generate_cyclonedx_sbom(output_path: Path) -> dict[str, object]:
    components: list[dict[str, object]] = []
    seen: set[str] = set()

    # 1. Python runtime dependencies from pyproject.toml core requirements
    core_pkgs = [
        "fastapi",
        "uvicorn",
        "pydantic",
        "pyyaml",
        "pathspec",
        "tree-sitter",
        "tree-sitter-python",
        "tree-sitter-javascript",
        "tree-sitter-typescript",
        "tree-sitter-go",
        "tree-sitter-rust",
        "tree-sitter-c-sharp",
        "tree-sitter-java",
        "tree-sitter-c",
        "tree-sitter-cpp",
        "watchdog",
        "mcp",
        "tiktoken",
        "httpx",
    ]
    for pkg in core_pkgs:
        try:
            ver = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            continue
        purl = f"pkg:pypi/{pkg.lower()}@{ver}"
        if purl not in seen:
            seen.add(purl)
            components.append(
                {
                    "type": "library",
                    "name": pkg,
                    "version": ver,
                    "purl": purl,
                    "scope": "required",
                }
            )

    # 2. Frontend production dependencies from frontend/package.json
    fe_pkg_json = REPO_ROOT / "frontend" / "package.json"
    if fe_pkg_json.exists():
        fe_data = json.loads(fe_pkg_json.read_text(encoding="utf-8"))
        for name, ver_range in sorted((fe_data.get("dependencies") or {}).items()):
            clean_ver = str(ver_range).lstrip("^~>= ")
            purl = f"pkg:npm/{name}@{clean_ver}"
            if purl not in seen:
                seen.add(purl)
                components.append(
                    {
                        "type": "library",
                        "name": name,
                        "version": clean_ver,
                        "purl": purl,
                        "scope": "required",
                    }
                )

    sbom: dict[str, object] = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(UTC).isoformat(),
            "component": {
                "type": "application",
                "name": "repodna-engine",
                "version": __version__,
                "purl": f"pkg:pypi/repodna-engine@{__version__}",
                "licenses": [{"license": {"id": "MIT"}}],
            },
        },
        "components": components,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")
    return sbom


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO_ROOT / "dist" / f"repodna-{__version__}.cdx.json"
    sbom = generate_cyclonedx_sbom(out)
    comps = sbom["components"]
    assert isinstance(comps, list)
    print(f"Generated CycloneDX 1.5 SBOM at {out} ({len(comps)} components).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
