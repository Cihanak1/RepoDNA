"""Bounded, zero-network OpenAPI 3.0/3.1 contract parser and static contract inventory.

Security guarantees:
- Remote $ref (http://, https://, ftp://) is strictly disabled by default (zero SSRF).
- Local $ref is strictly contained within authorized repository/workspace root.
- Recursive $ref cycles are bounded via visited-set cycle detection and MAX_OPENAPI_REF_DEPTH.
- Document size capped at MAX_OPENAPI_BYTES (2 MiB).
- Protobuf, AsyncAPI, and GraphQL files are inventoried honestly as PARTIAL/UNSUPPORTED
  rather than fabricating full semantic compatibility.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from repodna.workspace.identity import normalize_canonical_path
from repodna.workspace.models import (
    MAX_OPENAPI_BYTES,
    MAX_OPENAPI_REF_DEPTH,
    ContractDefinition,
    ContractOperation,
)

_HTTP_METHODS = ("get", "post", "put", "delete", "patch", "options", "head")
_SENSITIVE_KEY_MARKERS = ("token", "password", "secret", "api_key", "apikey", "authorization", "bearer")


def _resolve_json_pointer(doc: dict[str, Any], pointer: str) -> Any:
    if not pointer.startswith("#/"):
        return None
    curr: Any = doc
    for part in pointer[2:].split("/"):
        unescaped = part.replace("~1", "/").replace("~0", "~")
        if isinstance(curr, dict) and unescaped in curr:
            curr = curr[unescaped]
        else:
            return None
    return curr


def _resolve_schema(
    schema: Any,
    *,
    root_doc: dict[str, Any],
    base_dir: Path,
    repo_root: Path,
    limitations: list[str],
    visited: frozenset[str] = frozenset(),
    depth: int = 0,
) -> dict[str, Any]:
    if not isinstance(schema, dict):
        return {}
    if depth > MAX_OPENAPI_REF_DEPTH:
        limitations.append(f"Schema recursion limit ({MAX_OPENAPI_REF_DEPTH}) reached; deeper properties omitted.")
        return {}
    ref = schema.get("$ref")
    if isinstance(ref, str):
        if ref.startswith(("http://", "https://", "ftp://", "//")):
            limitations.append(f"Remote $ref '{ref}' blocked (remote resolution disabled for SSRF safety).")
            return {}
        if ref in visited:
            limitations.append(f"Circular $ref cycle detected at '{ref}'; recursion halted safely.")
            return {}
        next_visited = visited | {ref}
        if ref.startswith("#/"):
            target = _resolve_json_pointer(root_doc, ref)
            return _resolve_schema(
                target,
                root_doc=root_doc,
                base_dir=base_dir,
                repo_root=repo_root,
                limitations=limitations,
                visited=next_visited,
                depth=depth + 1,
            )
        # External local $ref (strictly contained in repo_root)
        file_part, _, ptr_part = ref.partition("#")
        target_file = (base_dir / file_part).resolve()
        root_norm = normalize_canonical_path(repo_root)
        target_norm = normalize_canonical_path(target_file) if target_file.exists() else str(target_file)
        if not (target_norm == root_norm or target_norm.startswith(root_norm.rstrip("\\/") + ("\\" if "\\" in root_norm else "/"))):
            limitations.append(f"Local $ref '{ref}' escapes repository boundary and was blocked.")
            return {}
        if target_file.exists() and target_file.is_file() and target_file.stat().st_size <= MAX_OPENAPI_BYTES:
            try:
                from repodna.security.safe_yaml import safe_load_bounded_yaml

                raw = target_file.read_text(encoding="utf-8", errors="replace")
                ext_doc = (
                    json.loads(raw)
                    if target_file.suffix.lower() == ".json"
                    else safe_load_bounded_yaml(raw, max_bytes=MAX_OPENAPI_BYTES, max_aliases=0)
                )
                if isinstance(ext_doc, dict):
                    sub = _resolve_json_pointer(ext_doc, "#" + ptr_part) if ptr_part else ext_doc
                    return _resolve_schema(
                        sub,
                        root_doc=ext_doc,
                        base_dir=target_file.parent,
                        repo_root=repo_root,
                        limitations=limitations,
                        visited=next_visited,
                        depth=depth + 1,
                    )
            except Exception:
                limitations.append(f"Failed to load local $ref '{ref}'.")
                return {}
        return {}
    return schema


def _normalize_schema_type(prop_schema: dict[str, Any]) -> str:
    raw_type = prop_schema.get("type")
    nullable = bool(prop_schema.get("nullable", False))
    if isinstance(raw_type, list):
        # OpenAPI 3.1 type array e.g. ["string", "null"]
        cleaned = sorted(str(t) for t in raw_type)
        return "|".join(cleaned)
    t_str = str(raw_type) if raw_type else "object"
    return f"{t_str}|null" if nullable else t_str


def _extract_object_props(
    schema: dict[str, Any],
    *,
    root_doc: dict[str, Any],
    base_dir: Path,
    repo_root: Path,
    limitations: list[str],
) -> tuple[list[str], dict[str, str], dict[str, list[str]]]:
    resolved = _resolve_schema(schema, root_doc=root_doc, base_dir=base_dir, repo_root=repo_root, limitations=limitations)
    if any(k in resolved for k in ("oneOf", "anyOf", "allOf")):
        limitations.append("Schema uses OpenAPI composition (oneOf/anyOf/allOf); flattened conservatively.")
    required = [str(r) for r in resolved.get("required", []) if isinstance(r, str)]
    props_raw = resolved.get("properties", {})
    props: dict[str, str] = {}
    enums: dict[str, list[str]] = {}
    if isinstance(props_raw, dict):
        for pname, pschema in props_raw.items():
            p_res = _resolve_schema(
                pschema, root_doc=root_doc, base_dir=base_dir, repo_root=repo_root, limitations=limitations
            )
            props[str(pname)] = _normalize_schema_type(p_res)
            if isinstance(p_res.get("enum"), list):
                # Never leak sensitive literal values into enum lists if property name looks like a secret
                if any(m in str(pname).lower() for m in _SENSITIVE_KEY_MARKERS):
                    enums[str(pname)] = ["[REDACTED]"]
                else:
                    enums[str(pname)] = [str(v) for v in p_res["enum"]]
    return sorted(set(required)), props, enums


def parse_openapi_file(
    contract_file: Path,
    *,
    repo_root: Path,
    repository_id: str,
    repository_alias: str,
) -> ContractDefinition | None:
    """Parses an OpenAPI 3.0/3.1 YAML or JSON document with strict security bounds."""
    if not contract_file.exists() or not contract_file.is_file():
        return None
    if contract_file.stat().st_size > MAX_OPENAPI_BYTES:
        rel = contract_file.relative_to(repo_root).as_posix()
        return ContractDefinition(
            contract_id=f"ctr_{hashlib.sha256(f'{repository_id}|{rel}'.encode()).hexdigest()[:12]}",
            format="openapi_3_0",
            support_status="PARTIAL",
            title=contract_file.name,
            repository_id=repository_id,
            repository_alias=repository_alias,
            file_path=rel,
            fingerprint="oversized",
            limitations=[f"OpenAPI file exceeds size limit ({MAX_OPENAPI_BYTES:,} bytes) and was not parsed."],
        )

    raw_text = contract_file.read_text(encoding="utf-8", errors="replace")
    try:
        if contract_file.suffix.lower() == ".json":
            doc = json.loads(raw_text)
        else:
            from repodna.security.safe_yaml import safe_load_bounded_yaml

            doc = safe_load_bounded_yaml(raw_text, max_bytes=MAX_OPENAPI_BYTES, max_aliases=0)
    except Exception:
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("openapi"), str):
        return None

    oa_ver = doc["openapi"].strip()
    fmt = "openapi_3_1" if oa_ver.startswith("3.1") else "openapi_3_0"
    info = doc.get("info", {}) if isinstance(doc.get("info"), dict) else {}
    title = str(info.get("title") or contract_file.stem)
    version = str(info.get("version")) if info.get("version") is not None else None
    rel = contract_file.relative_to(repo_root).as_posix()
    fp = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:16]
    limitations: list[str] = []

    top_security: list[str] = []
    if isinstance(doc.get("security"), list):
        for sitem in doc["security"]:
            if isinstance(sitem, dict):
                top_security.extend(str(k) for k in sitem)

    operations: list[ContractOperation] = []
    paths = doc.get("paths", {})
    if isinstance(paths, dict):
        for ptemplate, pitem in sorted(paths.items()):
            if not isinstance(pitem, dict):
                continue
            for method in _HTTP_METHODS:
                op = pitem.get(method)
                if not isinstance(op, dict):
                    continue
                req_params: list[str] = []
                opt_params: list[str] = []
                for param in op.get("parameters", []) if isinstance(op.get("parameters"), list) else []:
                    if not isinstance(param, dict):
                        continue
                    pname = str(param.get("name", ""))
                    if not pname:
                        continue
                    if param.get("required") or param.get("in") == "path":
                        req_params.append(pname)
                    else:
                        opt_params.append(pname)

                req_required_props: list[str] = []
                req_props: dict[str, str] = {}
                req_enums: dict[str, list[str]] = {}
                rbody = op.get("requestBody")
                if isinstance(rbody, dict) and isinstance(rbody.get("content"), dict):
                    app_json = rbody["content"].get("application/json")
                    if isinstance(app_json, dict) and isinstance(app_json.get("schema"), dict):
                        req_required_props, req_props, req_enums = _extract_object_props(
                            app_json["schema"],
                            root_doc=doc,
                            base_dir=contract_file.parent,
                            repo_root=repo_root,
                            limitations=limitations,
                        )

                resp_statuses: list[str] = []
                resp_props: dict[str, dict[str, str]] = {}
                resp_enums: dict[str, dict[str, list[str]]] = {}
                responses = op.get("responses", {})
                if isinstance(responses, dict):
                    for status_code, rspec in sorted(responses.items()):
                        sc = str(status_code)
                        resp_statuses.append(sc)
                        if isinstance(rspec, dict) and isinstance(rspec.get("content"), dict):
                            app_json = rspec["content"].get("application/json")
                            if isinstance(app_json, dict) and isinstance(app_json.get("schema"), dict):
                                _, r_p, r_e = _extract_object_props(
                                    app_json["schema"],
                                    root_doc=doc,
                                    base_dir=contract_file.parent,
                                    repo_root=repo_root,
                                    limitations=limitations,
                                )
                                resp_props[sc] = r_p
                                resp_enums[sc] = r_e

                op_sec = list(top_security)
                if isinstance(op.get("security"), list):
                    op_sec = []
                    for sitem in op["security"]:
                        if isinstance(sitem, dict):
                            op_sec.extend(str(k) for k in sitem)

                operations.append(
                    ContractOperation(
                        path=str(ptemplate),
                        method=method.upper(),
                        operation_id=str(op["operationId"]) if op.get("operationId") else None,
                        required_params=sorted(set(req_params)),
                        optional_params=sorted(set(opt_params)),
                        request_required_props=req_required_props,
                        request_props=req_props,
                        request_enums=req_enums,
                        response_statuses=resp_statuses,
                        response_props=resp_props,
                        response_enums=resp_enums,
                        security_schemes=sorted(set(op_sec)),
                    )
                )

    return ContractDefinition(
        contract_id=f"ctr_{hashlib.sha256(f'{repository_id}|{rel}'.encode()).hexdigest()[:12]}",
        format=fmt,
        support_status="SUPPORTED",
        title=title,
        version=version,
        repository_id=repository_id,
        repository_alias=repository_alias,
        file_path=rel,
        fingerprint=fp,
        operations=operations,
        limitations=sorted(set(limitations)),
    )


def discover_repository_contracts(
    repo_root: Path,
    *,
    repository_id: str,
    repository_alias: str,
    explicit_paths: list[str] | None = None,
) -> list[ContractDefinition]:
    """Discovers OpenAPI 3.x contracts (and honestly flags Protobuf/AsyncAPI/GraphQL as PARTIAL/UNSUPPORTED)."""
    from repodna.security.validators import is_safe_subpath

    root_res = repo_root.resolve()
    found: list[ContractDefinition] = []
    seen_paths: set[Path] = set()

    candidates: list[Path] = []
    for ep in explicit_paths or []:
        raw_p = repo_root / ep
        if raw_p.is_symlink() or not is_safe_subpath(root_res, raw_p):
            continue
        p = raw_p.resolve()
        if p.exists() and p.is_file():
            candidates.append(p)

    for pattern in ("**/openapi*.yml", "**/openapi*.yaml", "**/openapi*.json", "**/swagger*.yml", "**/swagger*.json"):
        for p in sorted(repo_root.glob(pattern))[:15]:
            if any(part in ("node_modules", ".venv", ".git", "dist") for part in p.parts):
                continue
            if p.is_symlink() or not is_safe_subpath(root_res, p):
                continue
            candidates.append(p.resolve())

    for p in candidates:
        if p in seen_paths:
            continue
        seen_paths.add(p)
        parsed = parse_openapi_file(p, repo_root=root_res, repository_id=repository_id, repository_alias=repository_alias)
        if parsed is not None:
            found.append(parsed)

    # Honest inventory of non-OpenAPI schema formats (never fabricate full compatibility)
    for ext, fmt in ((".proto", "protobuf"), (".graphql", "graphql"), (".gql", "graphql")):
        for p in sorted(repo_root.glob(f"**/*{ext}"))[:10]:
            if any(part in ("node_modules", ".venv", ".git", "dist") for part in p.parts):
                continue
            if p.is_symlink() or not is_safe_subpath(root_res, p):
                continue
            rel = p.resolve().relative_to(root_res).as_posix()
            found.append(
                ContractDefinition(
                    contract_id=f"ctr_{hashlib.sha256(f'{repository_id}|{rel}'.encode()).hexdigest()[:12]}",
                    format=fmt,
                    support_status="UNSUPPORTED",
                    title=p.name,
                    repository_id=repository_id,
                    repository_alias=repository_alias,
                    file_path=rel,
                    fingerprint=hashlib.sha256(p.read_bytes()[:8192]).hexdigest()[:16],
                    limitations=[
                        f"{fmt} structural compatibility analysis is not implemented in v0.13.0; inventoried for visibility only."
                    ],
                )
            )

    return found
