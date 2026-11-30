"""Zero-execution multilingual package metadata extractor and version constraint evaluator.

Supports static manifest inspection for Python, npm/TypeScript, C# (.csproj),
Java (pom.xml), Go (go.mod), and Rust (Cargo.toml) without executing build scripts
or querying external package registries.
"""

from __future__ import annotations

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

from repodna.workspace.models import (
    PackageDependencyDecl,
    PackageIdentity,
    VersionCompatibilityStatus,
    VersionConstraintFinding,
)

_MAX_META_BYTES = 524_288
_PY_REQ_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*(.*)$")
_SEMVER_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?")
_GO_REQ_RE = re.compile(r"^\s*([^\s]+)\s+(v[\d.A-Za-z+-]+)")
_GO_REPLACE_RE = re.compile(r"^\s*([^\s]+)\s+=>\s+(\.{1,2}/[^\s]+)")


def _safe_read_text(path: Path) -> str | None:
    try:
        if not path.exists() or not path.is_file() or path.stat().st_size > _MAX_META_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _parse_semver_tuple(raw: str | None) -> tuple[int, int, int] | None:
    if not raw:
        return None
    m = _SEMVER_RE.match(raw.strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))


def extract_repository_packages(
    repo_root: Path,
    *,
    repository_id: str,
    repository_alias: str,
) -> tuple[list[PackageIdentity], list[PackageDependencyDecl]]:
    """Extracts static PackageIdentity and PackageDependencyDecl records from a repository."""
    packages: list[PackageIdentity] = []
    deps: list[PackageDependencyDecl] = []

    # 1. Python: pyproject.toml + requirements.txt
    pyproj = repo_root / "pyproject.toml"
    pyproj_txt = _safe_read_text(pyproj)
    if pyproj_txt:
        try:
            data = tomllib.loads(pyproj_txt)
            proj = data.get("project", {})
            if isinstance(proj, dict) and isinstance(proj.get("name"), str):
                pname = proj["name"].strip()
                pver = str(proj["version"]) if isinstance(proj.get("version"), str) else None
                packages.append(
                    PackageIdentity(
                        package_key=f"python:{pname.lower()}",
                        ecosystem="python",
                        name=pname,
                        version=pver,
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        manifest_file="pyproject.toml",
                        evidence=f"pyproject.toml:[project].name={pname}",
                    )
                )
            raw_deps = proj.get("dependencies", []) if isinstance(proj, dict) else []
            if isinstance(raw_deps, list):
                for item in raw_deps:
                    if not isinstance(item, str):
                        continue
                    cleaned = item.split(";")[0].split("[")[0].strip()
                    m = _PY_REQ_RE.match(cleaned)
                    if m:
                        dname, dspec = m.group(1), m.group(2).strip() or None
                        deps.append(
                            PackageDependencyDecl(
                                source_repository_id=repository_id,
                                source_alias=repository_alias,
                                ecosystem="python",
                                target_name=dname,
                                version_constraint=dspec,
                                manifest_file="pyproject.toml",
                                evidence=f"pyproject.toml:dependencies:{item.strip()}",
                            )
                        )
        except Exception:
            pass

    req_txt = _safe_read_text(repo_root / "requirements.txt")
    if req_txt:
        for idx, line in enumerate(req_txt.splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("-"):
                continue
            cleaned = stripped.split(";")[0].split("[")[0].strip()
            m = _PY_REQ_RE.match(cleaned)
            if m:
                deps.append(
                    PackageDependencyDecl(
                        source_repository_id=repository_id,
                        source_alias=repository_alias,
                        ecosystem="python",
                        target_name=m.group(1),
                        version_constraint=m.group(2).strip() or None,
                        manifest_file="requirements.txt",
                        evidence=f"requirements.txt:{idx}:{stripped}",
                    )
                )

    # 2. JS/TS: package.json
    pkg_json_txt = _safe_read_text(repo_root / "package.json")
    if pkg_json_txt:
        try:
            pdata = json.loads(pkg_json_txt)
            if isinstance(pdata, dict):
                if isinstance(pdata.get("name"), str) and pdata["name"].strip():
                    pname = pdata["name"].strip()
                    pver = str(pdata["version"]) if isinstance(pdata.get("version"), str) else None
                    packages.append(
                        PackageIdentity(
                            package_key=f"npm:{pname.lower()}",
                            ecosystem="npm",
                            name=pname,
                            version=pver,
                            repository_id=repository_id,
                            repository_alias=repository_alias,
                            manifest_file="package.json",
                            evidence=f"package.json:name={pname}",
                        )
                    )
                for sec in ("dependencies", "devDependencies", "peerDependencies"):
                    mapping = pdata.get(sec)
                    if isinstance(mapping, dict):
                        for dname, dspec in mapping.items():
                            if not isinstance(dname, str) or not isinstance(dspec, str):
                                continue
                            is_local = dspec.startswith("file:") or dspec.startswith("link:") or dspec.startswith("workspace:")
                            local_path = dspec.split(":", 1)[1] if dspec.startswith(("file:", "link:")) else None
                            deps.append(
                                PackageDependencyDecl(
                                    source_repository_id=repository_id,
                                    source_alias=repository_alias,
                                    ecosystem="npm",
                                    target_name=dname,
                                    version_constraint=None if is_local else dspec,
                                    is_local_path_ref=is_local,
                                    local_target_path=local_path,
                                    manifest_file="package.json",
                                    evidence=f"package.json:{sec}.{dname}={dspec}",
                                )
                            )
        except Exception:
            pass

    # 3. C#: *.csproj (XXE-safe)
    for csproj in sorted(repo_root.glob("**/*.csproj"))[:25]:
        rel = csproj.relative_to(repo_root).as_posix()
        txt = _safe_read_text(csproj)
        if not txt or "<!DOCTYPE" in txt.upper() or "<!ENTITY" in txt.upper():
            continue
        try:
            root = ET.fromstring(txt)
            asm = root.findtext(".//PackageId") or root.findtext(".//AssemblyName") or csproj.stem
            ver = root.findtext(".//Version")
            packages.append(
                PackageIdentity(
                    package_key=f"nuget:{asm.lower()}",
                    ecosystem="nuget",
                    name=asm,
                    version=ver,
                    repository_id=repository_id,
                    repository_alias=repository_alias,
                    manifest_file=rel,
                    evidence=f"{rel}:PackageId/AssemblyName={asm}",
                )
            )
            for pref in root.findall(".//ProjectReference"):
                inc = pref.attrib.get("Include", "").strip()
                if inc:
                    deps.append(
                        PackageDependencyDecl(
                            source_repository_id=repository_id,
                            source_alias=repository_alias,
                            ecosystem="nuget",
                            target_name=Path(inc.replace("\\", "/")).stem,
                            is_local_path_ref=True,
                            local_target_path=inc.replace("\\", "/"),
                            manifest_file=rel,
                            evidence=f"{rel}:ProjectReference={inc}",
                        )
                    )
            for pkgref in root.findall(".//PackageReference"):
                inc = pkgref.attrib.get("Include", "").strip()
                pver = pkgref.attrib.get("Version")
                if inc:
                    deps.append(
                        PackageDependencyDecl(
                            source_repository_id=repository_id,
                            source_alias=repository_alias,
                            ecosystem="nuget",
                            target_name=inc,
                            version_constraint=pver,
                            manifest_file=rel,
                            evidence=f"{rel}:PackageReference={inc}@{pver or '*'}",
                        )
                    )
        except ET.ParseError:
            continue

    # 4. Go: go.mod
    gomod_txt = _safe_read_text(repo_root / "go.mod")
    if gomod_txt:
        for idx, line in enumerate(gomod_txt.splitlines(), 1):
            s = line.strip()
            if s.startswith("module "):
                mod_name = s.split()[1].strip()
                packages.append(
                    PackageIdentity(
                        package_key=f"go:{mod_name.lower()}",
                        ecosystem="go",
                        name=mod_name,
                        version=None,
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        manifest_file="go.mod",
                        evidence=f"go.mod:{idx}:module {mod_name}",
                    )
                )
            else:
                rm = _GO_REPLACE_RE.match(line)
                if rm:
                    deps.append(
                        PackageDependencyDecl(
                            source_repository_id=repository_id,
                            source_alias=repository_alias,
                            ecosystem="go",
                            target_name=rm.group(1),
                            is_local_path_ref=True,
                            local_target_path=rm.group(2),
                            manifest_file="go.mod",
                            evidence=f"go.mod:{idx}:replace {rm.group(1)} => {rm.group(2)}",
                        )
                    )
                else:
                    qm = _GO_REQ_RE.match(line)
                    if qm and not s.startswith(("module ", "go ", "//", "replace ")):
                        deps.append(
                            PackageDependencyDecl(
                                source_repository_id=repository_id,
                                source_alias=repository_alias,
                                ecosystem="go",
                                target_name=qm.group(1),
                                version_constraint=qm.group(2),
                                manifest_file="go.mod",
                                evidence=f"go.mod:{idx}:require {qm.group(1)} {qm.group(2)}",
                            )
                        )

    # 5. Rust: Cargo.toml
    cargo_txt = _safe_read_text(repo_root / "Cargo.toml")
    if cargo_txt:
        try:
            cdata = tomllib.loads(cargo_txt)
            cpkg = cdata.get("package", {})
            if isinstance(cpkg, dict) and isinstance(cpkg.get("name"), str):
                cname = cpkg["name"].strip()
                cver = str(cpkg["version"]) if isinstance(cpkg.get("version"), str) else None
                packages.append(
                    PackageIdentity(
                        package_key=f"cargo:{cname.lower()}",
                        ecosystem="cargo",
                        name=cname,
                        version=cver,
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        manifest_file="Cargo.toml",
                        evidence=f"Cargo.toml:[package].name={cname}",
                    )
                )
            cdeps = cdata.get("dependencies", {})
            if isinstance(cdeps, dict):
                for dname, spec in cdeps.items():
                    if isinstance(spec, str):
                        deps.append(
                            PackageDependencyDecl(
                                source_repository_id=repository_id,
                                source_alias=repository_alias,
                                ecosystem="cargo",
                                target_name=dname,
                                version_constraint=spec,
                                manifest_file="Cargo.toml",
                                evidence=f"Cargo.toml:dependencies.{dname}={spec}",
                            )
                        )
                    elif isinstance(spec, dict):
                        lpath = spec.get("path") if isinstance(spec.get("path"), str) else None
                        cver = spec.get("version") if isinstance(spec.get("version"), str) else None
                        deps.append(
                            PackageDependencyDecl(
                                source_repository_id=repository_id,
                                source_alias=repository_alias,
                                ecosystem="cargo",
                                target_name=dname,
                                version_constraint=cver,
                                is_local_path_ref=bool(lpath),
                                local_target_path=lpath,
                                manifest_file="Cargo.toml",
                                evidence=f"Cargo.toml:dependencies.{dname}",
                            )
                        )
        except Exception:
            pass

    # 6. Java: pom.xml (XXE-safe)
    pom_txt = _safe_read_text(repo_root / "pom.xml")
    if pom_txt and "<!DOCTYPE" not in pom_txt.upper() and "<!ENTITY" not in pom_txt.upper():
        try:
            proot = ET.fromstring(pom_txt)
            ns_strip = lambda tag: tag.split("}", 1)[-1]  # noqa: E731
            gid = next((el.text.strip() for el in proot if ns_strip(el.tag) == "groupId" and el.text), None)
            aid = next((el.text.strip() for el in proot if ns_strip(el.tag) == "artifactId" and el.text), None)
            ver = next((el.text.strip() for el in proot if ns_strip(el.tag) == "version" and el.text), None)
            if aid:
                coord = f"{gid}:{aid}" if gid else aid
                packages.append(
                    PackageIdentity(
                        package_key=f"maven:{coord.lower()}",
                        ecosystem="maven",
                        name=coord,
                        version=ver,
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        manifest_file="pom.xml",
                        evidence=f"pom.xml:{coord}",
                    )
                )
        except ET.ParseError:
            pass

    return packages, deps


def _check_single_constraint(ecosystem: str, constraint: str, provider_version: str) -> VersionCompatibilityStatus:
    """Ecosystem-aware version constraint check; returns CONSTRAINT_UNSUPPORTED when syntax is outside scope."""
    c = constraint.strip()
    if not c or c == "*":
        return VersionCompatibilityStatus.DECLARED_COMPATIBLE

    if ecosystem == "python":
        try:
            from packaging.specifiers import SpecifierSet
            from packaging.version import Version

            spec = SpecifierSet(c)
            ver = Version(provider_version)
            return (
                VersionCompatibilityStatus.DECLARED_COMPATIBLE
                if ver in spec
                else VersionCompatibilityStatus.DECLARED_INCOMPATIBLE
            )
        except Exception:
            return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED

    pv = _parse_semver_tuple(provider_version)
    if pv is None:
        return VersionCompatibilityStatus.VERSION_UNKNOWN

    if ecosystem in ("npm", "cargo"):
        if "||" in c or " - " in c:
            return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED
        if c.startswith("^"):
            base = _parse_semver_tuple(c[1:])
            if base is None:
                return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED
            ok = (pv >= base) and (pv[0] == base[0] if base[0] > 0 else pv[0] == 0 and pv[1] == base[1])
            return VersionCompatibilityStatus.DECLARED_COMPATIBLE if ok else VersionCompatibilityStatus.DECLARED_INCOMPATIBLE
        if c.startswith("~"):
            base = _parse_semver_tuple(c[1:])
            if base is None:
                return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED
            ok = (pv >= base) and (pv[0] == base[0] and pv[1] == base[1])
            return VersionCompatibilityStatus.DECLARED_COMPATIBLE if ok else VersionCompatibilityStatus.DECLARED_INCOMPATIBLE
        if c.startswith(">="):
            base = _parse_semver_tuple(c[2:])
            if base is None:
                return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED
            return VersionCompatibilityStatus.DECLARED_COMPATIBLE if pv >= base else VersionCompatibilityStatus.DECLARED_INCOMPATIBLE
        if c.startswith("<="):
            base = _parse_semver_tuple(c[2:])
            if base is None:
                return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED
            return VersionCompatibilityStatus.DECLARED_COMPATIBLE if pv <= base else VersionCompatibilityStatus.DECLARED_INCOMPATIBLE
        if c.startswith("=="):
            base = _parse_semver_tuple(c[2:])
            if base is None:
                return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED
            return VersionCompatibilityStatus.DECLARED_COMPATIBLE if pv == base else VersionCompatibilityStatus.DECLARED_INCOMPATIBLE
        exact = _parse_semver_tuple(c.lstrip("="))
        if exact is not None:
            return VersionCompatibilityStatus.DECLARED_COMPATIBLE if pv == exact else VersionCompatibilityStatus.DECLARED_INCOMPATIBLE
        return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED

    # NuGet / Go / Maven: exact version match only, ranges honestly marked CONSTRAINT_UNSUPPORTED
    if any(ch in c for ch in ("[", "]", "(", ")", ",")):
        return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED
    exact = _parse_semver_tuple(c)
    if exact is not None:
        return VersionCompatibilityStatus.DECLARED_COMPATIBLE if pv == exact else VersionCompatibilityStatus.DECLARED_INCOMPATIBLE
    return VersionCompatibilityStatus.CONSTRAINT_UNSUPPORTED


def evaluate_version_constraints(
    packages: list[PackageIdentity],
    dependencies: list[PackageDependencyDecl],
) -> list[VersionConstraintFinding]:
    """Evaluates declared consumer version constraints against workspace package providers."""
    by_key: dict[str, list[PackageIdentity]] = {}
    for pkg in packages:
        by_key.setdefault(pkg.package_key, []).append(pkg)

    findings: list[VersionConstraintFinding] = []
    for dep in dependencies:
        if not dep.version_constraint:
            continue
        key = f"{dep.ecosystem}:{dep.target_name.lower()}"
        providers = [p for p in by_key.get(key, []) if p.repository_id != dep.source_repository_id]
        if not providers:
            continue
        if len(providers) > 1:
            findings.append(
                VersionConstraintFinding(
                    source_repository_id=dep.source_repository_id,
                    source_alias=dep.source_alias,
                    ecosystem=dep.ecosystem,
                    package_name=dep.target_name,
                    declared_constraint=dep.version_constraint,
                    status=VersionCompatibilityStatus.AMBIGUOUS_PROVIDER,
                    reason=f"Multiple workspace repositories declare package '{dep.target_name}': {[p.repository_alias for p in providers]}.",
                    evidence=dep.evidence,
                )
            )
            continue

        prov = providers[0]
        if not prov.version:
            findings.append(
                VersionConstraintFinding(
                    source_repository_id=dep.source_repository_id,
                    source_alias=dep.source_alias,
                    target_repository_id=prov.repository_id,
                    target_alias=prov.repository_alias,
                    ecosystem=dep.ecosystem,
                    package_name=dep.target_name,
                    declared_constraint=dep.version_constraint,
                    provider_version=None,
                    status=VersionCompatibilityStatus.VERSION_UNKNOWN,
                    reason=f"Provider '{prov.repository_alias}' does not declare a static version.",
                    evidence=dep.evidence,
                )
            )
            continue

        status = _check_single_constraint(dep.ecosystem, dep.version_constraint, prov.version)
        findings.append(
            VersionConstraintFinding(
                source_repository_id=dep.source_repository_id,
                source_alias=dep.source_alias,
                target_repository_id=prov.repository_id,
                target_alias=prov.repository_alias,
                ecosystem=dep.ecosystem,
                package_name=dep.target_name,
                declared_constraint=dep.version_constraint,
                provider_version=prov.version,
                status=status,
                reason=f"Consumer declares '{dep.version_constraint}' vs local checkout version '{prov.version}' ({status.value}).",
                evidence=f"{dep.evidence} -> {prov.evidence}",
            )
        )

    return findings
