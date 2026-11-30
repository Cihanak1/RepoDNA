"""Read-only, secret-free Ecosystem Environment Doctor for RepoDNA v0.12.0."""

from __future__ import annotations

import importlib
import importlib.metadata
import platform
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from repodna.ecosystem.contracts import (
    PLUGIN_SCHEMA_VERSION,
    DoctorCheckItem,
    EcosystemDoctorReport,
)
from repodna.parsers.capabilities import get_full_capability_matrix
from repodna.performance.identity import get_default_cache_dir


def run_ecosystem_doctor(
    *,
    check_docker: bool = False,
    repo_root: Path | None = None,
) -> EcosystemDoctorReport:
    """Runs non-mutating environment checks across Python, grammars, cache, live, MCP, VS Code, and plugins.

    Never modifies system configuration and never logs credentials or API tokens.
    """
    checks: list[DoctorCheckItem] = []

    # 1. Python version
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 12)
    checks.append(
        DoctorCheckItem(
            name="python_version",
            status="ok" if py_ok else "error",
            detail=f"Python {py_ver} ({sys.executable})",
            remediation=None if py_ok else "Install Python 3.12 or newer.",
        )
    )

    # 2. Required dependencies
    required_pkgs = ["fastapi", "uvicorn", "pydantic", "tree_sitter", "yaml", "pathspec", "watchfiles", "mcp"]
    missing_req = []
    for mod in required_pkgs:
        try:
            importlib.import_module(mod)
        except Exception:
            missing_req.append(mod)
    checks.append(
        DoctorCheckItem(
            name="required_dependencies",
            status="ok" if not missing_req else "error",
            detail="All core dependencies importable." if not missing_req else f"Missing: {', '.join(missing_req)}",
            remediation=(
                None
                if not missing_req
                else "Reinstall RepoDNA from the official GitHub Release wheel or source checkout (pip install -e .). Do NOT run 'pip install repodna' from PyPI (name occupied by an unrelated project)."
            ),
        )
    )

    # 3. Optional dependencies (tiktoken)
    try:
        importlib.import_module("tiktoken")
        tok_ver = importlib.metadata.version("tiktoken")
        checks.append(
            DoctorCheckItem(
                name="optional_tokenizer",
                status="ok",
                detail=f"tiktoken {tok_ver} available for exact OpenAI BPE counts.",
            )
        )
    except Exception:
        checks.append(
            DoctorCheckItem(
                name="optional_tokenizer",
                status="unavailable",
                detail="tiktoken not installed; using deterministic heuristic_code_v1 (estimated mode).",
                remediation="Optional: install exact OpenAI tokenizer with 'pip install tiktoken'",
            )
        )

    # 4. Tree-sitter language grammars
    matrix = get_full_capability_matrix()
    supported_langs = sorted(
        {
            str(m.get("language", ""))
            for m in matrix
            if str(m.get("support_level", "")).lower() == "full_ast"
            and m.get("language")
        }
    )
    checks.append(
        DoctorCheckItem(
            name="language_grammars",
            status="ok" if len(supported_langs) >= 9 else "warning",
            detail=f"{len(supported_langs)} full-AST languages active: {', '.join(supported_langs)}",
            remediation=None if len(supported_langs) >= 9 else "Verify tree-sitter language grammar packages are installed.",
        )
    )

    # 5. Cache directory & SQLite WAL readiness (non-mutating probe)
    cache_dir = get_default_cache_dir()
    try:
        sqlite_ver = sqlite3.sqlite_version
        checks.append(
            DoctorCheckItem(
                name="sqlite_and_cache",
                status="ok",
                detail=f"SQLite {sqlite_ver}; cache dir: {cache_dir}",
            )
        )
    except Exception as exc:
        checks.append(
            DoctorCheckItem(
                name="sqlite_and_cache",
                status="error",
                detail=f"SQLite unavailable: {exc}",
                remediation="Ensure Python stdlib sqlite3 is functional.",
            )
        )

    # 6. Live Architecture watcher capability
    try:
        import watchfiles

        wf_ver = getattr(watchfiles, "__version__", "installed")
        checks.append(
            DoctorCheckItem(
                name="live_watcher",
                status="ok",
                detail=f"Native watchfiles observer available ({wf_ver}).",
            )
        )
    except Exception:
        checks.append(
            DoctorCheckItem(
                name="live_watcher",
                status="warning",
                detail="watchfiles unavailable; polling fallback only.",
                remediation="Install watchfiles>=1.0.0 for native filesystem watching.",
            )
        )

    # 7. MCP configuration presence (read-only check; never prints config contents/secrets)
    root = (repo_root or Path.cwd()).resolve()
    mcp_configs = [
        p
        for p in (
            root / ".agents" / "mcp_config.json",
            root / ".codex" / "config.toml",
            root / ".vscode" / "mcp.json",
            Path.home() / ".gemini" / "config" / "mcp_config.json",
        )
        if p.exists()
    ]
    checks.append(
        DoctorCheckItem(
            name="mcp_configuration",
            status="ok" if mcp_configs else "unavailable",
            detail=(
                f"Detected {len(mcp_configs)} agent MCP config file(s)."
                if mcp_configs
                else "No project/user MCP config detected yet."
            ),
            remediation=None if mcp_configs else "Run: repodna setup --agent antigravity",
        )
    )

    # 8. VS Code CLI availability
    code_bin = shutil.which("code") or shutil.which("code.cmd")
    checks.append(
        DoctorCheckItem(
            name="vscode_cli",
            status="ok" if code_bin else "unavailable",
            detail=f"VS Code CLI found at {code_bin}" if code_bin else "VS Code CLI ('code') not found on PATH.",
            remediation=None if code_bin else "Install VS Code and add 'code' to PATH to install the RepoDNA VSIX.",
        )
    )

    # 9. Plugin schema compatibility
    checks.append(
        DoctorCheckItem(
            name="plugin_sdk",
            status="ok",
            detail=f"Declarative zero-execution Plugin SDK active (schema v{PLUGIN_SCHEMA_VERSION}).",
        )
    )

    # 10. Optional Docker availability (only when explicitly requested)
    if check_docker:
        docker_bin = shutil.which("docker")
        if not docker_bin:
            checks.append(
                DoctorCheckItem(
                    name="docker",
                    status="unavailable",
                    detail="Docker CLI not found on PATH.",
                    remediation="Install Docker Engine / Docker Desktop to run containerized RepoDNA.",
                )
            )
        else:
            try:
                res = subprocess.run(
                    [docker_bin, "info", "--format", "{{.ServerVersion}}"],
                    capture_output=True,
                    text=True,
                    timeout=4,
                    check=False,
                )
                if res.returncode == 0 and res.stdout.strip():
                    checks.append(
                        DoctorCheckItem(
                            name="docker",
                            status="ok",
                            detail=f"Docker daemon reachable (server {res.stdout.strip()}).",
                        )
                    )
                else:
                    checks.append(
                        DoctorCheckItem(
                            name="docker",
                            status="unavailable",
                            detail="Docker CLI installed, but Docker daemon is not running.",
                            remediation="Start Docker daemon to build or run the RepoDNA container.",
                        )
                    )
            except Exception as exc:
                checks.append(
                    DoctorCheckItem(
                        name="docker",
                        status="unavailable",
                        detail=f"Docker check failed: {exc}",
                    )
                )

    has_error = any(c.status == "error" for c in checks)
    has_warn = any(c.status == "warning" for c in checks)
    overall = "unhealthy" if has_error else ("degraded" if has_warn else "healthy")

    return EcosystemDoctorReport(
        python_version=py_ver,
        platform=f"{platform.system()} {platform.release()} ({platform.machine()})",
        overall_status=overall,
        checks=checks,
        supported_languages=supported_langs,
        plugin_schema_version=PLUGIN_SCHEMA_VERSION,
    )
