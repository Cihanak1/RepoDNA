"""Read-only MCP tools for RepoDNA v0.13.0 Multi-Repository Intelligence (5 tools).

Preserves all 42 existing MCP tools unchanged (47 total in `full` profile).
Strictly read-only: never modifies manifests, never adds/removes repositories, never clones remotes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from repodna.workspace.context import compile_workspace_context
from repodna.workspace.federation import get_workspace_orchestrator
from repodna.workspace.impact import compute_workspace_impact
from repodna.workspace.models import ResolutionStatus

WORKSPACE_MCP_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "repodna_workspace_overview",
        "repodna_workspace_dependencies",
        "repodna_workspace_contracts",
        "repodna_workspace_impact",
        "repodna_workspace_context",
    }
)

_READONLY_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}


def get_workspace_tool_schemas() -> list[dict[str, Any]]:
    return [
        {
            "name": "repodna_workspace_overview",
            "description": (
                "Read-only federated overview of a multi-repository RepoDNA workspace manifest "
                "(snapshot vector, consistency status, repository inventory, services, contracts, policy verdict)."
            ),
            "annotations": _READONLY_ANNOTATIONS,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "manifest_path": {"type": "string", "description": "Path to repodna-workspace.yml"},
                    "use_incremental_cache": {"type": "boolean", "default": True},
                },
                "required": ["manifest_path"],
            },
        },
        {
            "name": "repodna_workspace_dependencies",
            "description": (
                "Read-only cross-repository dependency graph, verified/candidate edge filtering, "
                "package version constraint findings, and cross-repository cycles."
            ),
            "annotations": _READONLY_ANNOTATIONS,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "manifest_path": {"type": "string", "description": "Path to repodna-workspace.yml"},
                    "verified_only": {"type": "boolean", "default": False},
                },
                "required": ["manifest_path"],
            },
        },
        {
            "name": "repodna_workspace_contracts",
            "description": (
                "Read-only inventory of static API contracts (OpenAPI 3.0/3.1 and unsupported format notices) "
                "across workspace repositories with zero remote network fetching."
            ),
            "annotations": _READONLY_ANNOTATIONS,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "manifest_path": {"type": "string", "description": "Path to repodna-workspace.yml"},
                },
                "required": ["manifest_path"],
            },
        },
        {
            "name": "repodna_workspace_impact",
            "description": (
                "Read-only bounded cross-repository change impact report for a changed repository alias "
                "(direct/transitive verified and candidate downstream consumers)."
            ),
            "annotations": _READONLY_ANNOTATIONS,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "manifest_path": {"type": "string", "description": "Path to repodna-workspace.yml"},
                    "changed_alias": {"type": "string", "description": "Alias of the changed repository"},
                    "changed_targets": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional changed endpoints/symbols",
                    },
                },
                "required": ["manifest_path", "changed_alias"],
            },
        },
        {
            "name": "repodna_workspace_context",
            "description": (
                "Read-only global token-budgeted multi-repository AI context pack with per-block "
                "repository attribution and honest estimated token disclosure."
            ),
            "annotations": _READONLY_ANNOTATIONS,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "manifest_path": {"type": "string", "description": "Path to repodna-workspace.yml"},
                    "task": {"type": "string", "description": "Natural language task description"},
                    "token_budget": {"type": "integer", "default": 2048},
                },
                "required": ["manifest_path", "task"],
            },
        },
    ]


def dispatch_workspace_tool(
    name: str,
    arguments: dict[str, Any],
    *,
    authorized_roots: list[Path] | None = None,
    require_authorized_roots: bool = True,
) -> dict[str, Any]:
    """Executes one of the 5 read-only workspace MCP tools with strict authorized-root containment."""
    manifest_path_str = str(arguments.get("manifest_path", "")).strip()
    if not manifest_path_str:
        raise ValueError("manifest_path is required.")

    raw_mp = Path(manifest_path_str)
    if not raw_mp.is_absolute() and authorized_roots:
        manifest_path: Path | str = authorized_roots[0] / raw_mp
    else:
        manifest_path = raw_mp

    orch = get_workspace_orchestrator()
    use_cache = bool(arguments.get("use_incremental_cache", True))
    result = orch.analyze_manifest_file(
        manifest_path,
        authorized_roots=authorized_roots,
        require_authorized_roots=require_authorized_roots,
        use_incremental_cache=use_cache,
    )

    if name == "repodna_workspace_overview":
        return {
            "workspace_id": result.workspace_id,
            "workspace_name": result.workspace_name,
            "snapshot": result.snapshot.model_dump(mode="json"),
            "package_count": len(result.packages),
            "service_count": len(result.services),
            "contract_count": len(result.contracts),
            "edge_count": len(result.topology.edges),
            "policy_report": result.policy_report.model_dump(mode="json"),
            "limitations": result.limitations,
        }

    if name == "repodna_workspace_dependencies":
        verified_only = bool(arguments.get("verified_only", False))
        edges = (
            [e for e in result.topology.edges if e.resolution_status == ResolutionStatus.VERIFIED]
            if verified_only
            else result.topology.edges
        )
        return {
            "workspace_id": result.workspace_id,
            "verified_only": verified_only,
            "edges": [e.model_dump(mode="json") for e in edges],
            "verified_cycles": [c.model_dump(mode="json") for c in result.topology.verified_cycles],
            "candidate_cycles": [c.model_dump(mode="json") for c in result.topology.candidate_cycles],
            "version_findings": [v.model_dump(mode="json") for v in result.version_findings],
            "coverage_note": result.topology.coverage_note,
        }

    if name == "repodna_workspace_contracts":
        return {
            "workspace_id": result.workspace_id,
            "contracts": [c.model_dump(mode="json") for c in result.contracts],
        }

    if name == "repodna_workspace_impact":
        changed_alias = str(arguments.get("changed_alias", "")).strip()
        targets = [str(t) for t in arguments.get("changed_targets", []) or []]
        impact = compute_workspace_impact(result, changed_alias=changed_alias, changed_targets=targets)
        return impact.model_dump(mode="json")

    if name == "repodna_workspace_context":
        task = str(arguments.get("task", "")).strip()
        budget = int(arguments.get("token_budget", 2048))
        pack = compile_workspace_context(result, task=task, token_budget=budget)
        return pack.model_dump(mode="json")

    raise ValueError(f"Unknown workspace MCP tool: {name}")
