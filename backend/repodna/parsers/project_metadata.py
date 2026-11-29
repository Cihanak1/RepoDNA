"""Safe, read-only, zero-execution project metadata readers (.csproj, pom.xml, Gradle, compile_commands.json).

Security invariants:
- NEVER executes MSBuild, dotnet, Maven, Gradle, or compiler commands.
- Rejects XML documents containing <!DOCTYPE or <!ENTITY declarations (XXE / Billion Laughs protection).
- Enforces strict file size caps (<= 512 KB for XML/Gradle, <= 4 MB for compile_commands.json).
- Validates every extracted include path strictly inside the canonical repository root (blocks traversal/escapes).
"""

from __future__ import annotations

import json
import re
import shlex
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from repodna.security.validators import is_safe_subpath

_MAX_METADATA_BYTES = 512 * 1024
_MAX_COMPILE_COMMANDS_BYTES = 4 * 1024 * 1024
_UNSAFE_XML_DECL_RE = re.compile(r"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)


class UnsafeMetadataError(ValueError):
    """Raised when a metadata file contains unsafe constructs such as XML DOCTYPE/ENTITY."""


@dataclass(frozen=True)
class CSharpProjectMetadata:
    rel_path: str
    root_namespace: str | None = None
    assembly_name: str | None = None
    target_framework: str | None = None
    implicit_usings: bool = False
    nullable: str | None = None
    project_references: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class JavaProjectMetadata:
    rel_path: str
    build_system: str
    group_id: str | None = None
    artifact_id: str | None = None
    source_roots: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CppCompileMetadata:
    rel_path: str
    include_dirs: list[str] = field(default_factory=list)
    rejected_external_paths: int = 0


def _safe_parse_xml(raw_text: str) -> ET.Element:
    """Parse XML strictly without DTD or entity expansion (prevents XXE and entity bombs)."""
    if len(raw_text.encode("utf-8", errors="replace")) > _MAX_METADATA_BYTES:
        raise UnsafeMetadataError("XML metadata file exceeds 512 KB safety limit.")
    if _UNSAFE_XML_DECL_RE.search(raw_text):
        raise UnsafeMetadataError("XML DOCTYPE/ENTITY declarations are blocked by security policy.")
    return ET.fromstring(raw_text)


def _strip_xml_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_csproj_metadata(rel_path: str, raw_text: str) -> CSharpProjectMetadata:
    """Safely extract read-only metadata from a .csproj XML file."""
    root = _safe_parse_xml(raw_text)
    root_ns: str | None = None
    assembly_name: str | None = None
    target_fw: str | None = None
    implicit_usings = False
    nullable: str | None = None
    proj_refs: list[str] = []

    for elem in root.iter():
        tag = _strip_xml_ns(elem.tag)
        text = (elem.text or "").strip()
        if tag == "RootNamespace" and text and root_ns is None:
            root_ns = text
        elif tag == "AssemblyName" and text and assembly_name is None:
            assembly_name = text
        elif tag in ("TargetFramework", "TargetFrameworks") and text and target_fw is None:
            target_fw = text
        elif tag == "ImplicitUsings" and text.lower() in ("enable", "true"):
            implicit_usings = True
        elif tag == "Nullable" and text and nullable is None:
            nullable = text
        elif tag == "ProjectReference":
            inc = elem.attrib.get("Include", "").strip()
            if inc:
                proj_refs.append(inc.replace("\\", "/"))

    return CSharpProjectMetadata(
        rel_path=rel_path,
        root_namespace=root_ns,
        assembly_name=assembly_name,
        target_framework=target_fw,
        implicit_usings=implicit_usings,
        nullable=nullable,
        project_references=proj_refs[:64],
    )


def parse_pom_xml_metadata(rel_path: str, raw_text: str) -> JavaProjectMetadata:
    """Safely extract read-only metadata from a Maven pom.xml file."""
    root = _safe_parse_xml(raw_text)
    group_id: str | None = None
    artifact_id: str | None = None
    for child in list(root):
        tag = _strip_xml_ns(child.tag)
        text = (child.text or "").strip()
        if tag == "groupId" and text:
            group_id = text
        elif tag == "artifactId" and text:
            artifact_id = text

    base_dir = PurePosixPath(rel_path).parent.as_posix()
    prefix = "" if base_dir in ("", ".") else base_dir + "/"
    return JavaProjectMetadata(
        rel_path=rel_path,
        build_system="maven",
        group_id=group_id,
        artifact_id=artifact_id,
        source_roots=[f"{prefix}src/main/java", f"{prefix}src/test/java"],
    )


def parse_gradle_metadata(rel_path: str, raw_text: str) -> JavaProjectMetadata:
    """Safely extract read-only metadata from build.gradle / build.gradle.kts via regex (zero execution)."""
    bounded = raw_text[:_MAX_METADATA_BYTES]
    group_m = re.search(r"""^\s*group\s*=?\s*['"]([^'"]+)['"]""", bounded, re.MULTILINE)
    base_dir = PurePosixPath(rel_path).parent.as_posix()
    prefix = "" if base_dir in ("", ".") else base_dir + "/"
    return JavaProjectMetadata(
        rel_path=rel_path,
        build_system="gradle",
        group_id=group_m.group(1).strip() if group_m else None,
        artifact_id=None,
        source_roots=[f"{prefix}src/main/java", f"{prefix}src/test/java"],
    )


def parse_compile_commands_metadata(
    root_path: Path,
    rel_path: str,
    raw_text: str,
) -> CppCompileMetadata:
    """
    Safely inspect compile_commands.json strictly as static JSON data to discover
    repository-internal `-I` / `-isystem` include directories.
    NEVER executes compiler commands and rejects any path escaping `root_path`.
    """
    if len(raw_text.encode("utf-8", errors="replace")) > _MAX_COMPILE_COMMANDS_BYTES:
        return CppCompileMetadata(rel_path=rel_path)

    try:
        entries = json.loads(raw_text)
    except Exception:
        return CppCompileMetadata(rel_path=rel_path)

    if not isinstance(entries, list):
        return CppCompileMetadata(rel_path=rel_path)

    root_resolved = root_path.resolve()
    discovered: list[str] = []
    seen: set[str] = set()
    rejected = 0

    for item in entries[:2000]:
        if not isinstance(item, dict):
            continue
        base_dir_raw = str(item.get("directory") or "").strip()
        args: list[str] = []
        raw_args = item.get("arguments")
        if isinstance(raw_args, list):
            args = [str(a) for a in raw_args[:200]]
        elif isinstance(item.get("command"), str):
            try:
                args = shlex.split(item["command"][:8192], posix=True)[:200]
            except ValueError:
                args = item["command"][:8192].split()[:200]

        i = 0
        while i < len(args):
            tok = args[i]
            inc_raw: str | None = None
            if tok in ("-I", "-isystem", "/I") and i + 1 < len(args):
                inc_raw = args[i + 1]
                i += 2
            elif tok.startswith("-I") and len(tok) > 2:
                inc_raw = tok[2:]
                i += 1
            elif tok.startswith("/I") and len(tok) > 2:
                inc_raw = tok[2:]
                i += 1
            else:
                i += 1
                continue

            if not inc_raw or "\x00" in inc_raw:
                rejected += 1
                continue

            try:
                p = Path(inc_raw)
                if not p.is_absolute():
                    base_p = Path(base_dir_raw) if base_dir_raw else root_resolved
                    p = (base_p / p).resolve(strict=False)
                else:
                    p = p.resolve(strict=False)
                if p.is_relative_to(root_resolved) and is_safe_subpath(root_resolved, p):
                    rel = p.relative_to(root_resolved).as_posix()
                    if rel == ".":
                        rel = ""
                    if rel not in seen:
                        seen.add(rel)
                        discovered.append(rel)
                else:
                    rejected += 1
            except (ValueError, OSError):
                rejected += 1

    return CppCompileMetadata(
        rel_path=rel_path,
        include_dirs=sorted(discovered)[:128],
        rejected_external_paths=rejected,
    )
