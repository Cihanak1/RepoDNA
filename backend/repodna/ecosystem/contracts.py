"""Shared versioned API contracts and standardized CLI exit codes for RepoDNA Ecosystem.

Separates protocol compatibility (`ECOSYSTEM_PROTOCOL_VERSION`) from product release version
(`repodna.__version__`) so VS Code extensions, GitHub Actions, Docker deployments, and CLI
clients can negotiate capabilities safely and fail cleanly on incompatible versions.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import IntEnum
from typing import Any

from pydantic import BaseModel, Field

from repodna import __version__

ECOSYSTEM_PROTOCOL_VERSION = "1.0"
MIN_SUPPORTED_PROTOCOL_VERSION = "1.0"
PLUGIN_SCHEMA_VERSION = "1.0"


class CLIExitCode(IntEnum):
    """Standardized, documented CLI & CI exit codes."""

    SUCCESS = 0
    POLICY_VIOLATION = 1
    INVALID_CONFIG = 2
    INCOMPLETE_ANALYSIS = 3
    INTERNAL_ERROR = 4


class EcosystemHandshakeResponse(BaseModel):
    """Typed identity & capability handshake returned by /api/ecosystem/handshake.

    Used by the VS Code extension and CI clients to verify that a local loopback port is
    genuinely a compatible RepoDNA backend before transmitting any workspace path.
    """

    service: str = "repodna-backend"
    product_version: str = __version__
    protocol_version: str = ECOSYSTEM_PROTOCOL_VERSION
    min_protocol_version: str = MIN_SUPPORTED_PROTOCOL_VERSION
    client_protocol_requested: str | None = None
    compatible: bool = True
    compatibility_message: str = "Compatible"
    read_only: bool = True
    local_first: bool = True
    zero_execution: bool = True
    mcp_tool_count: int = 47
    plugin_schema_version: str = PLUGIN_SCHEMA_VERSION
    capabilities: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DoctorCheckItem(BaseModel):
    """Single non-mutating diagnostic check in EcosystemDoctorReport."""

    name: str
    status: str  # ok | warning | unavailable | error
    detail: str
    remediation: str | None = None


class EcosystemDoctorReport(BaseModel):
    """Comprehensive, read-only, secret-free environment diagnostics report."""

    product_version: str = __version__
    protocol_version: str = ECOSYSTEM_PROTOCOL_VERSION
    python_version: str
    platform: str
    overall_status: str  # healthy | degraded | unhealthy
    checks: list[DoctorCheckItem] = Field(default_factory=list)
    supported_languages: list[str] = Field(default_factory=list)
    plugin_schema_version: str = PLUGIN_SCHEMA_VERSION
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def check_protocol_compatibility(client_protocol: str | None) -> tuple[bool, str]:
    """Validates major-version compatibility between client and backend protocol versions."""
    if not client_protocol:
        return True, f"Backend speaks ecosystem protocol v{ECOSYSTEM_PROTOCOL_VERSION}."
    parts = client_protocol.strip().split(".")
    if len(parts) < 1 or not parts[0].isdigit():
        return False, f"Invalid client protocol version '{client_protocol}'; expected '<major>.<minor>'."
    client_major = int(parts[0])
    server_major = int(ECOSYSTEM_PROTOCOL_VERSION.split(".")[0])
    if client_major != server_major:
        return (
            False,
            f"Incompatible ecosystem protocol: client requested v{client_protocol}, "
            f"backend supports v{ECOSYSTEM_PROTOCOL_VERSION} (min v{MIN_SUPPORTED_PROTOCOL_VERSION}). "
            "Please update RepoDNA or the IDE extension to matching major protocol versions.",
        )
    return True, f"Compatible (client v{client_protocol}, backend v{ECOSYSTEM_PROTOCOL_VERSION})."


def build_ecosystem_handshake(client_protocol: str | None = None) -> EcosystemHandshakeResponse:
    """Builds the canonical EcosystemHandshakeResponse."""
    from repodna.parsers.capabilities import get_full_capability_matrix

    compatible, msg = check_protocol_compatibility(client_protocol)
    langs = sorted(
        {
            str(entry.get("language", ""))
            for entry in get_full_capability_matrix()
            if str(entry.get("support_level", "")).lower() == "full_ast"
            and entry.get("language")
        }
    )
    return EcosystemHandshakeResponse(
        product_version=__version__,
        protocol_version=ECOSYSTEM_PROTOCOL_VERSION,
        min_protocol_version=MIN_SUPPORTED_PROTOCOL_VERSION,
        client_protocol_requested=client_protocol,
        compatible=compatible,
        compatibility_message=msg,
        capabilities={
            "architecture_analysis": True,
            "quality_intelligence": True,
            "live_architecture": True,
            "agent_intelligence": True,
            "declarative_plugins": True,
            "multi_repository_workspace": True,
            "sarif_export": True,
            "mcp_server": True,
            "supported_ast_languages": langs,
        },
    )
