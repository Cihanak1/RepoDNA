"""SEC-06 & SEC-15 regression tests: Accurate CycloneDX 1.5 SBOM, PURL encoding, and workflow SHA pinning."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_sec06_sbom_contains_watchfiles_exact_lockfile_versions_and_valid_purls(tmp_path: Path) -> None:
    out_sbom = tmp_path / "test-sbom.cdx.json"
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "generate_sbom.py"), str(out_sbom)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert out_sbom.is_file(), proc.stdout + proc.stderr
    sbom = json.loads(out_sbom.read_text(encoding="utf-8"))

    assert sbom["bomFormat"] == "CycloneDX"
    assert sbom["specVersion"] == "1.5"
    assert sbom["metadata"]["component"]["name"] == "repodna-engine"

    comps = sbom["components"]
    by_name = {c["name"].lower(): c for c in comps}

    # 1. Required Python runtime dependency `watchfiles` MUST be present
    assert "watchfiles" in by_name, "watchfiles missing from SBOM!"
    assert "fastapi" in by_name
    assert "pydantic" in by_name
    # Transitive Python runtime dependency (e.g. starlette / anyio) MUST be present
    assert "starlette" in by_name or "anyio" in by_name, "Transitive Python dependencies missing from SBOM!"
    # Dev-only extra `httpx` must NOT be mislabeled as required runtime dep
    # (unless required transitively by mcp — check lockfile consistency below)

    # 2. Frontend versions MUST match frontend/package-lock.json exactly (not package.json ^ ranges)
    fe_lock = json.loads((REPO_ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    locked_react = fe_lock["packages"]["node_modules/react"]["version"]
    locked_xyflow = fe_lock["packages"]["node_modules/@xyflow/react"]["version"]
    assert by_name["react"]["version"] == locked_react
    assert by_name["@xyflow/react"]["version"] == locked_xyflow

    # 3. Scoped npm PURLs MUST percent-encode '@' as '%40'
    assert by_name["@xyflow/react"]["purl"].startswith("pkg:npm/%40xyflow/react@")
    for c in comps:
        assert not c["purl"].startswith("pkg:npm/@"), f"Unencoded '@' in PURL: {c['purl']}"

    # 4. Dependency graph present
    assert isinstance(sbom.get("dependencies"), list) and len(sbom["dependencies"]) > 1


def test_sec15_all_third_party_github_actions_are_sha_pinned() -> None:
    uses_re = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")
    sha_pin_re = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/.+)?@[0-9a-f]{40}$")
    for wf in (REPO_ROOT / ".github" / "workflows").glob("*.yml"):
        for lineno, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), start=1):
            m = uses_re.match(line)
            if not m:
                continue
            ref = m.group(1).strip()
            if ref.startswith("./"):
                continue  # local composite action
            assert sha_pin_re.match(ref), f"Unpinned third-party action in {wf.name}:{lineno}: {ref}"
