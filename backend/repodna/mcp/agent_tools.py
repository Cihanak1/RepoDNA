"""Agent Intelligence MCP tool schemas, opt-in tool profiles, and read-only annotations."""

from __future__ import annotations

from typing import Any

# Advisory MCP ToolAnnotations (read-only, non-destructive, idempotent, closed local world)
# Note: Per MCP spec, annotations are advisory hints, NOT a security enforcement boundary.
READ_ONLY_TOOL_ANNOTATIONS: dict[str, Any] = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

VALID_TOOL_PROFILES: frozenset[str] = frozenset(
    {"full", "minimal", "architecture", "code-intelligence"}
)

# Opt-in profiles for reducing tools/list metadata token overhead
PROFILE_ALLOWLISTS: dict[str, frozenset[str] | None] = {
    "full": None,  # Default: preserves all 34 legacy tools + 8 v0.11.0 agent tools = 42 tools
    "minimal": frozenset(
        {
            "repodna_repository_overview",
            "repodna_task_context",
            "repodna_repository_map",
            "repodna_expand_context",
            "repodna_change_preflight",
            "repodna_inspect_patch",
            "repodna_change_postflight",
            "repodna_verify_evidence",
            "repodna_agent_capabilities",
        }
    ),
    "architecture": frozenset(
        {
            "repodna_repository_overview",
            "repodna_architecture_map",
            "repodna_get_passport",
            "repodna_module_dependencies",
            "repodna_module_findings",
            "repodna_get_contract",
            "repodna_check_contract",
            "repodna_pr_guardian",
            "repodna_refactoring_advisor",
            "repodna_architecture_diff",
            "repodna_change_impact",
            "repodna_analysis_coverage",
            "repodna_live_status",
            "repodna_live_context",
            "repodna_repository_map",
            "repodna_change_preflight",
            "repodna_change_postflight",
            "repodna_agent_capabilities",
        }
    ),
    "code-intelligence": frozenset(
        {
            "repodna_repository_overview",
            "repodna_search_code",
            "repodna_find_symbol",
            "repodna_trace_symbol",
            "repodna_get_evidence",
            "repodna_code_quality",
            "repodna_get_quality_findings",
            "repodna_symbol_complexity",
            "repodna_find_duplicates",
            "repodna_unused_candidates",
            "repodna_test_relationships",
            "repodna_symbol_change_impact",
            "repodna_task_context",
            "repodna_repository_map",
            "repodna_expand_context",
            "repodna_inspect_patch",
            "repodna_verify_evidence",
            "repodna_agent_capabilities",
        }
    ),
}


def get_agent_mcp_tool_schemas() -> list[dict[str, Any]]:
    """Returns deterministic JSON schemas for the 8 v0.11.0 AI Agent Intelligence MCP tools."""
    return [
        {
            "name": "repodna_task_context",
            "description": "Compile a token-budgeted, evidence-grounded context pack (or acknowledged delta pack) for a developer task.",
            "annotations": dict(READ_ONLY_TOOL_ANNOTATIONS),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "default": "."},
                    "task": {"type": "string", "description": "Natural-language task description (EN/TR)."},
                    "token_budget": {"type": "integer", "default": 2048, "minimum": 64, "maximum": 65536},
                    "target_model": {"type": "string", "default": "generic"},
                    "tokenizer": {"type": "string", "default": "auto"},
                    "profile": {"type": "string", "default": "balanced"},
                    "offset": {"type": "integer", "default": 0, "minimum": 0},
                    "known_block_ids": {"type": "array", "items": {"type": "string"}},
                    "known_block_hashes": {"type": "object"},
                    "previous_snapshot_id": {"type": "string"},
                    "format": {"type": "string", "enum": ["json", "markdown"], "default": "json"},
                },
                "required": ["target", "task"],
            },
        },
        {
            "name": "repodna_repository_map",
            "description": "Compile a deterministic, token-aware repository map with exported signatures, boundaries, and coverage limits.",
            "annotations": dict(READ_ONLY_TOOL_ANNOTATIONS),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "default": "."},
                    "mode": {
                        "type": "string",
                        "enum": [
                            "overview",
                            "task-focused",
                            "symbol-focused",
                            "architecture-focused",
                            "test-focused",
                            "change-focused",
                        ],
                        "default": "overview",
                    },
                    "task": {"type": "string"},
                    "focus_symbol": {"type": "string"},
                    "token_budget": {"type": "integer", "default": 2048, "minimum": 64, "maximum": 65536},
                    "max_modules": {"type": "integer", "default": 25, "minimum": 1, "maximum": 100},
                },
                "required": ["target"],
            },
        },
        {
            "name": "repodna_expand_context",
            "description": "Progressively expand a bounded file, symbol, evidence, dependency path, finding, test, rule, or live change.",
            "annotations": dict(READ_ONLY_TOOL_ANNOTATIONS),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "default": "."},
                    "target_type": {
                        "type": "string",
                        "enum": [
                            "file",
                            "symbol",
                            "evidence",
                            "dependency_path",
                            "finding",
                            "test_relationship",
                            "architecture_rule",
                            "live_change",
                        ],
                    },
                    "target_id": {"type": "string"},
                    "snapshot_id": {"type": "string"},
                    "cursor": {"type": "string"},
                    "token_budget": {"type": "integer", "default": 1024, "minimum": 64, "maximum": 65536},
                    "max_lines": {"type": "integer", "default": 80, "minimum": 1, "maximum": 200},
                },
                "required": ["target", "target_type", "target_id"],
            },
        },
        {
            "name": "repodna_change_preflight",
            "description": "Read-only pre-edit impact plan separating verified structural impact from explicitly labeled hypothetical risks.",
            "annotations": dict(READ_ONLY_TOOL_ANNOTATIONS),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "default": "."},
                    "intended_files": {"type": "array", "items": {"type": "string"}},
                    "intended_symbols": {"type": "array", "items": {"type": "string"}},
                    "operation_type": {
                        "type": "string",
                        "enum": ["modify", "add", "delete", "rename", "refactor", "dependency_update"],
                        "default": "modify",
                    },
                    "proposed_dependency_edges": {
                        "type": "array",
                        "items": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                    },
                    "expected_behavior": {"type": "string", "default": ""},
                },
                "required": ["target"],
            },
        },
        {
            "name": "repodna_inspect_patch",
            "description": "Bounded read-only unified diff inspection with path validation and fail-closed in-memory projection.",
            "annotations": dict(READ_ONLY_TOOL_ANNOTATIONS),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "default": "."},
                    "patch_text": {"type": "string", "description": "Unified diff text (read-only, never applied to disk)."},
                },
                "required": ["target", "patch_text"],
            },
        },
        {
            "name": "repodna_change_postflight",
            "description": "Static snapshot-backed postflight verification comparing before/after snapshots (does not run repository tests).",
            "annotations": dict(READ_ONLY_TOOL_ANNOTATIONS),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "default": "."},
                    "intended_files": {"type": "array", "items": {"type": "string"}},
                    "stale_evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["target"],
            },
        },
        {
            "name": "repodna_verify_evidence",
            "description": "Verify an evidence ID against current repository snapshot and disk state (VERIFIED/STALE/UNAVAILABLE/PARTIAL/INVALID).",
            "annotations": dict(READ_ONLY_TOOL_ANNOTATIONS),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "default": "."},
                    "evidence_id": {"type": "string"},
                    "expected_snapshot_id": {"type": "string"},
                },
                "required": ["target", "evidence_id"],
            },
        },
        {
            "name": "repodna_agent_capabilities",
            "description": "Discover RepoDNA read-only capabilities, supported languages, tokenizer mode, tool profiles, and resource bounds.",
            "annotations": dict(READ_ONLY_TOOL_ANNOTATIONS),
            "inputSchema": {
                "type": "object",
                "properties": {},
            },
        },
    ]


def filter_tools_by_profile(
    tools: list[dict[str, Any]],
    profile: str,
) -> list[dict[str, Any]]:
    """Filters tools list by profile while preserving deterministic ordering and adding read-only annotations."""
    norm_profile = (profile or "full").strip().lower()
    allowlist = PROFILE_ALLOWLISTS.get(norm_profile)
    filtered: list[dict[str, Any]] = []
    for tool in tools:
        if allowlist is not None and tool.get("name") not in allowlist:
            continue
        item = dict(tool)
        if "annotations" not in item:
            item["annotations"] = dict(READ_ONLY_TOOL_ANNOTATIONS)
        filtered.append(item)
    return filtered
