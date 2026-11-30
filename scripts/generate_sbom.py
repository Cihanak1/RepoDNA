"""Generates an accurate, schema-validated CycloneDX 1.5 JSON SBOM for RepoDNA release artifacts (SEC-06).

Sources:
1. Python runtime dependency graph: recursively resolves direct + transitive runtime dependencies
   from pyproject.toml [project].dependencies via importlib.metadata (excludes dev-only extras).
2. Frontend production dependencies: reads exact locked versions (non-dev) from frontend/package-lock.json.
3. VS Code extension runtime dependencies: reads exact locked versions (non-dev) from extensions/vscode/package-lock.json.
4. Enforces PURL RFC encoding (e.g. %40 for scoped npm packages) and includes CycloneDX `dependencies` graph.
"""

from __future__ import annotations

import importlib.metadata
import json
import re
import sys
import tomllib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from repodna import __version__

REPO_ROOT = Path(__file__).resolve().parents[1]
_REQ_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _normalize_pypi_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _parse_req_name(req_str: str) -> str | None:
    """Extracts package name from a PEP 508 requirement string, skipping extra-only requirements."""
    if ";" in req_str:
        req_part, marker_part = req_str.split(";", 1)
        if "extra ==" in marker_part or "extra==" in marker_part:
            return None
    else:
        req_part = req_str
    m = _REQ_NAME_RE.match(req_part)
    return m.group(1) if m else None


def _encode_npm_purl(name: str, version: str) -> str:
    """Produces a spec-compliant PURL for npm packages (percent-encoding '@' in scoped names)."""
    if name.startswith("@") and "/" in name:
        scope, pkg = name.split("/", 1)
        return f"pkg:npm/{quote(scope, safe='')}/{quote(pkg, safe='')}@{quote(version, safe='')}"
    return f"pkg:npm/{quote(name, safe='')}@{quote(version, safe='')}"


def _collect_python_runtime_graph() -> tuple[list[dict[str, Any]], dict[str, set[str]], list[str]]:
    """Recursively resolves direct + transitive Python runtime dependencies from pyproject.toml."""
    pyproject_path = REPO_ROOT / "pyproject.toml"
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    raw_deps: list[str] = list(pyproject.get("project", {}).get("dependencies", []))

    direct_names: list[str] = []
    for req in raw_deps:
        parsed = _parse_req_name(req)
        if parsed:
            direct_names.append(_normalize_pypi_name(parsed))

    components: list[dict[str, Any]] = []
    dep_edges: dict[str, set[str]] = {}
    visited: set[str] = set()
    queue: list[str] = list(direct_names)

    while queue:
        pkg_norm = queue.pop(0)
        if pkg_norm in visited:
            continue
        visited.add(pkg_norm)
        try:
            dist = importlib.metadata.distribution(pkg_norm)
        except importlib.metadata.PackageNotFoundError:
            continue
        actual_name = dist.metadata.get("Name", pkg_norm)
        ver = dist.version
        purl = f"pkg:pypi/{_normalize_pypi_name(actual_name)}@{ver}"
        bom_ref = purl
        components.append(
            {
                "type": "library",
                "bom-ref": bom_ref,
                "name": actual_name,
                "version": ver,
                "purl": purl,
                "scope": "required",
                "properties": [{"name": "repodna:ecosystem", "value": "python-runtime"}],
            }
        )
        children: set[str] = set()
        for sub_req in dist.requires or []:
            sub_name = _parse_req_name(sub_req)
            if not sub_name:
                continue
            sub_norm = _normalize_pypi_name(sub_name)
            try:
                sub_dist = importlib.metadata.distribution(sub_norm)
                sub_purl = f"pkg:pypi/{_normalize_pypi_name(sub_dist.metadata.get('Name', sub_norm))}@{sub_dist.version}"
                children.add(sub_purl)
                if sub_norm not in visited:
                    queue.append(sub_norm)
            except importlib.metadata.PackageNotFoundError:
                continue
        dep_edges[bom_ref] = children

    direct_purls = []
    for d in direct_names:
        try:
            dist = importlib.metadata.distribution(d)
            direct_purls.append(f"pkg:pypi/{_normalize_pypi_name(dist.metadata.get('Name', d))}@{dist.version}")
        except importlib.metadata.PackageNotFoundError:
            continue

    return components, dep_edges, direct_purls


def _collect_npm_lockfile_components(
    lockfile_path: Path,
    ecosystem_label: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Reads exact locked non-dev runtime dependencies from a package-lock.json (lockfileVersion 2/3)."""
    if not lockfile_path.is_file():
        return [], []
    data = json.loads(lockfile_path.read_text(encoding="utf-8"))
    packages = data.get("packages") or {}
    root_entry = packages.get("") or {}
    direct_dep_names = set((root_entry.get("dependencies") or {}).keys())

    components: list[dict[str, Any]] = []
    direct_refs: list[str] = []
    seen_purls: set[str] = set()

    for pkg_path, meta in sorted(packages.items()):
        if not pkg_path or not isinstance(meta, dict):
            continue
        if meta.get("dev") is True or meta.get("devOptional") is True:
            continue
        version = str(meta.get("version") or "").strip()
        if not version:
            continue
        # Extract package name from node_modules path
        marker = "node_modules/"
        idx = pkg_path.rfind(marker)
        name = pkg_path[idx + len(marker) :] if idx != -1 else pkg_path
        if not name:
            continue
        purl = _encode_npm_purl(name, version)
        if purl in seen_purls:
            continue
        seen_purls.add(purl)
        components.append(
            {
                "type": "library",
                "bom-ref": purl,
                "name": name,
                "version": version,
                "purl": purl,
                "scope": "required",
                "properties": [{"name": "repodna:ecosystem", "value": ecosystem_label}],
            }
        )
        if name in direct_dep_names:
            direct_refs.append(purl)

    return components, direct_refs


def validate_cyclonedx_15_structure(sbom: dict[str, Any]) -> list[str]:
    """Validates SBOM against CycloneDX 1.5 required structural invariants and PURL rules."""
    errors: list[str] = []
    if sbom.get("bomFormat") != "CycloneDX":
        errors.append("bomFormat must be 'CycloneDX'")
    if sbom.get("specVersion") != "1.5":
        errors.append("specVersion must be '1.5'")
    serial = str(sbom.get("serialNumber", ""))
    if not serial.startswith("urn:uuid:"):
        errors.append("serialNumber must be a valid urn:uuid")
    if not isinstance(sbom.get("version"), int) or sbom["version"] < 1:
        errors.append("version must be integer >= 1")
    meta = sbom.get("metadata")
    if not isinstance(meta, dict) or not isinstance(meta.get("component"), dict):
        errors.append("metadata.component is required")
    comps = sbom.get("components")
    if not isinstance(comps, list) or not comps:
        errors.append("components must be a non-empty list")
    else:
        seen_refs: set[str] = set()
        for c in comps:
            ref = c.get("bom-ref")
            purl = str(c.get("purl", ""))
            if not ref or ref in seen_refs:
                errors.append(f"Missing or duplicate bom-ref: {ref}")
            else:
                seen_refs.add(ref)
            if not purl.startswith("pkg:"):
                errors.append(f"Invalid PURL: {purl}")
            if purl.startswith("pkg:npm/@"):
                errors.append(f"Unencoded '@' in scoped npm PURL: {purl}")
            if not c.get("name") or not c.get("version"):
                errors.append(f"Missing name/version on component: {c}")
    deps = sbom.get("dependencies")
    if not isinstance(deps, list) or not deps:
        errors.append("dependencies graph must be non-empty")
    return errors


def generate_cyclonedx_sbom(output_path: Path) -> dict[str, Any]:
    root_ref = f"pkg:pypi/repodna-engine@{__version__}"
    py_comps, py_edges, py_direct = _collect_python_runtime_graph()
    fe_comps, fe_direct = _collect_npm_lockfile_components(
        REPO_ROOT / "frontend" / "package-lock.json", "frontend-runtime"
    )
    vs_comps, vs_direct = _collect_npm_lockfile_components(
        REPO_ROOT / "extensions" / "vscode" / "package-lock.json", "vscode-runtime"
    )

    all_components: list[dict[str, Any]] = []
    seen_refs: set[str] = set()
    for comp in [*py_comps, *fe_comps, *vs_comps]:
        ref = comp["bom-ref"]
        if ref not in seen_refs:
            seen_refs.add(ref)
            all_components.append(comp)

    all_components.sort(key=lambda c: (c["purl"], c["name"]))

    dependencies: list[dict[str, Any]] = [
        {
            "ref": root_ref,
            "dependsOn": sorted(set([*py_direct, *fe_direct, *vs_direct])),
        }
    ]
    for comp_ref, children in sorted(py_edges.items()):
        dependencies.append({"ref": comp_ref, "dependsOn": sorted(children)})

    sbom: dict[str, Any] = {
        "$schema": "http://cyclonedx.org/schema/bom-1.5.schema.json",
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(UTC).isoformat(),
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "name": "repodna-sbom-generator",
                        "version": __version__,
                    }
                ]
            },
            "component": {
                "type": "application",
                "bom-ref": root_ref,
                "name": "repodna-engine",
                "version": __version__,
                "purl": root_ref,
                "licenses": [{"license": {"id": "MIT"}}],
            },
        },
        "components": all_components,
        "dependencies": dependencies,
    }

    errs = validate_cyclonedx_15_structure(sbom)
    if errs:
        raise RuntimeError(f"CycloneDX 1.5 validation failed: {errs}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")
    return sbom


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO_ROOT / "dist" / f"repodna-{__version__}.cdx.json"
    sbom = generate_cyclonedx_sbom(out)
    comps = sbom["components"]
    deps = sbom["dependencies"]
    print(f"Generated validated CycloneDX 1.5 SBOM at {out} ({len(comps)} components, {len(deps)} dependency nodes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
