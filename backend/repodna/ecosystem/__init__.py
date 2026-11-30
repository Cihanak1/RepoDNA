"""Shared versioned contracts and ecosystem diagnostics for RepoDNA v0.12.0."""

from __future__ import annotations

from repodna.ecosystem.contracts import (
    ECOSYSTEM_PROTOCOL_VERSION,
    MIN_SUPPORTED_PROTOCOL_VERSION,
    CLIExitCode,
    DoctorCheckItem,
    EcosystemDoctorReport,
    EcosystemHandshakeResponse,
    build_ecosystem_handshake,
    check_protocol_compatibility,
)
from repodna.ecosystem.doctor import run_ecosystem_doctor

__all__ = [
    "CLIExitCode",
    "DoctorCheckItem",
    "ECOSYSTEM_PROTOCOL_VERSION",
    "EcosystemDoctorReport",
    "EcosystemHandshakeResponse",
    "MIN_SUPPORTED_PROTOCOL_VERSION",
    "build_ecosystem_handshake",
    "check_protocol_compatibility",
    "run_ecosystem_doctor",
]
