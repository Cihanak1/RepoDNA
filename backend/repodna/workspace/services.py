"""Static service catalog discovery from AST/source route patterns and static config files.

Guarantees:
- Zero execution: never starts services, never runs docker-compose/kubectl/terraform, never sends HTTP requests.
- Explicitly discloses static limitations (dynamic routing, runtime env interpolation).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from repodna.workspace.models import ContractDefinition, EndpointIdentity, ServiceIdentity

_FASTAPI_ROUTE_RE = re.compile(
    r"@(?:app|router)\.(get|post|put|delete|patch)\(\s*['\"]([^'\"]+)['\"]",
    re.IGNORECASE,
)
_FLASK_ROUTE_RE = re.compile(r"@(?:app|bp)\.route\(\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)
_EXPRESS_ROUTE_RE = re.compile(
    r"\b(?:app|router)\.(get|post|put|delete|patch)\(\s*['\"]([^'\"]+)['\"]",
    re.IGNORECASE,
)
_ASPNET_ROUTE_RE = re.compile(
    r"\[Http(Get|Post|Put|Delete|Patch)\(\s*\"([^\"]+)\"\s*\)\]",
    re.IGNORECASE,
)
_SPRING_ROUTE_RE = re.compile(
    r"@(Get|Post|Put|Delete|Patch)Mapping\(\s*(?:value\s*=\s*)?\"([^\"]+)\"",
    re.IGNORECASE,
)
_HTTP_CONSUMER_PATH_RE = re.compile(
    r"""(?:fetch|axios\.(?:get|post|put|delete|patch)|requests\.(?:get|post|put|delete|patch)|GetAsync|PostAsJsonAsync)\(\s*[`'"]?(?:https?://[^/'"]+)?(/api/[a-zA-Z0-9_/{}:.-]+)""",
    re.IGNORECASE,
)


def _endpoint_id(repo_id: str, method: str, path: str) -> str:
    raw = f"{repo_id}|{method.upper()}|{path}"
    return f"ep_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


def discover_repository_services(
    repo_root: Path,
    *,
    repository_id: str,
    repository_alias: str,
    contracts: list[ContractDefinition] | None = None,
) -> list[ServiceIdentity]:
    """Discovers static service definitions, provided routes, and consumed HTTP path signals."""
    provided: list[EndpointIdentity] = []
    consumed: set[str] = set()
    entry_points: list[str] = []
    config_refs: list[str] = []
    detected_frameworks: set[str] = set()
    detected_languages: set[str] = set()

    source_exts = {".py", ".ts", ".tsx", ".js", ".jsx", ".cs", ".java", ".go"}
    scanned = 0
    for fpath in sorted(repo_root.rglob("*")):
        if scanned >= 400:
            break
        if not fpath.is_file() or fpath.suffix.lower() not in source_exts:
            continue
        rel = fpath.relative_to(repo_root).as_posix()
        if any(part in ("node_modules", ".venv", "venv", ".git", "dist", "build", "bin", "obj") for part in fpath.parts):
            continue
        scanned += 1
        try:
            if fpath.stat().st_size > 262_144:
                continue
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        ext = fpath.suffix.lower()
        if ext == ".py":
            detected_languages.add("python")
            for m in _FASTAPI_ROUTE_RE.finditer(text):
                detected_frameworks.add("fastapi")
                line = text[: m.start()].count("\n") + 1
                provided.append(
                    EndpointIdentity(
                        endpoint_id=_endpoint_id(repository_id, m.group(1), m.group(2)),
                        method=m.group(1).upper(),
                        path=m.group(2),
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        source_file=rel,
                        line=line,
                        source_kind="ast_route",
                        confidence=0.85,
                    )
                )
            for m in _FLASK_ROUTE_RE.finditer(text):
                detected_frameworks.add("flask")
                line = text[: m.start()].count("\n") + 1
                provided.append(
                    EndpointIdentity(
                        endpoint_id=_endpoint_id(repository_id, "GET", m.group(1)),
                        method="GET",
                        path=m.group(1),
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        source_file=rel,
                        line=line,
                        source_kind="ast_route",
                        confidence=0.75,
                    )
                )
        elif ext in (".ts", ".tsx", ".js", ".jsx"):
            detected_languages.add("typescript" if ext.startswith(".ts") else "javascript")
            for m in _EXPRESS_ROUTE_RE.finditer(text):
                detected_frameworks.add("express")
                line = text[: m.start()].count("\n") + 1
                provided.append(
                    EndpointIdentity(
                        endpoint_id=_endpoint_id(repository_id, m.group(1), m.group(2)),
                        method=m.group(1).upper(),
                        path=m.group(2),
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        source_file=rel,
                        line=line,
                        source_kind="ast_route",
                        confidence=0.8,
                    )
                )
        elif ext == ".cs":
            detected_languages.add("csharp")
            for m in _ASPNET_ROUTE_RE.finditer(text):
                detected_frameworks.add("aspnet_core")
                line = text[: m.start()].count("\n") + 1
                route_p = m.group(2)
                if not route_p.startswith("/"):
                    route_p = "/" + route_p
                provided.append(
                    EndpointIdentity(
                        endpoint_id=_endpoint_id(repository_id, m.group(1), route_p),
                        method=m.group(1).upper(),
                        path=route_p,
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        source_file=rel,
                        line=line,
                        source_kind="ast_route",
                        confidence=0.8,
                    )
                )
        elif ext == ".java":
            detected_languages.add("java")
            for m in _SPRING_ROUTE_RE.finditer(text):
                detected_frameworks.add("spring")
                line = text[: m.start()].count("\n") + 1
                provided.append(
                    EndpointIdentity(
                        endpoint_id=_endpoint_id(repository_id, m.group(1), m.group(2)),
                        method=m.group(1).upper(),
                        path=m.group(2),
                        repository_id=repository_id,
                        repository_alias=repository_alias,
                        source_file=rel,
                        line=line,
                        source_kind="ast_route",
                        confidence=0.8,
                    )
                )

        # Static HTTP client path signals (candidate consumer evidence)
        for cm in _HTTP_CONSUMER_PATH_RE.finditer(text):
            consumed.add(cm.group(1))

        if fpath.name.lower() in ("main.py", "app.py", "server.ts", "index.ts", "program.cs", "main.go"):
            entry_points.append(rel)

    # Static Docker Compose service metadata (never executed)
    for compose_name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml"):
        cpath = repo_root / compose_name
        if cpath.exists() and cpath.is_file() and cpath.stat().st_size <= 262_144:
            try:
                from repodna.security.safe_yaml import safe_load_bounded_yaml

                cdata = safe_load_bounded_yaml(
                    cpath.read_text(encoding="utf-8", errors="replace"),
                    max_bytes=262_144,
                    max_aliases=0,
                )
                if isinstance(cdata, dict) and isinstance(cdata.get("services"), dict):
                    for sname in cdata["services"]:
                        config_refs.append(f"{compose_name}:service:{sname}")
            except Exception:
                pass

    # Merge OpenAPI endpoints as provided endpoints
    contract_ids: list[str] = []
    for c in contracts or []:
        if c.repository_id != repository_id:
            continue
        contract_ids.append(c.contract_id)
        for op in c.operations:
            provided.append(
                EndpointIdentity(
                    endpoint_id=_endpoint_id(repository_id, op.method, op.path),
                    method=op.method.upper(),
                    path=op.path,
                    operation_id=op.operation_id,
                    repository_id=repository_id,
                    repository_alias=repository_alias,
                    source_file=c.file_path,
                    source_kind="openapi",
                    confidence=0.95,
                )
            )

    if not provided and not consumed and not contract_ids and not config_refs:
        return []

    svc_id = f"svc_{hashlib.sha256(f'{repository_id}|{repository_alias}'.encode()).hexdigest()[:12]}"
    return [
        ServiceIdentity(
            service_id=svc_id,
            repository_id=repository_id,
            repository_alias=repository_alias,
            name=repository_alias,
            language=",".join(sorted(detected_languages)) or "unknown",
            framework=",".join(sorted(detected_frameworks)) or "static",
            entry_points=sorted(set(entry_points))[:10],
            provided_endpoints=provided[:100],
            consumed_endpoints=sorted(consumed)[:100],
            contract_ids=contract_ids,
            config_references=sorted(set(config_refs))[:25],
            confidence=0.85 if (provided or contract_ids) else 0.55,
            limitations=[
                "Static route/config discovery only; dynamic route construction and runtime network traffic are not observed."
            ],
        )
    ]
