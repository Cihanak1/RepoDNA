"""Regression tests for RepoDNA v1.0.2 MCP Registry & Distribution Compatibility."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

from repodna import __version__
from repodna.cli.main import build_arg_parser
from repodna.mcp.agent_tools import VALID_TOOL_PROFILES
from repodna.mcp.server import RepoDNAMCPServer

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_MCP_NAME = "io.github.cihanak1/repodna"
EXPECTED_OWNERSHIP_MARKER = f"<!-- mcp-name: {EXPECTED_MCP_NAME} -->"


def _load_pyproject() -> dict:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _load_server_json() -> dict:
    return json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))


def test_pypi_ownership_marker_present_in_readme() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert EXPECTED_OWNERSHIP_MARKER in readme
    # Verify marker stands cleanly on its own line (boundary requirement)
    lines = [line.strip() for line in readme.splitlines()]
    assert EXPECTED_OWNERSHIP_MARKER in lines


def test_cli_script_aliases_preserved_and_added() -> None:
    pyproject = _load_pyproject()
    scripts = pyproject["project"]["scripts"]
    assert scripts["repodna"] == "repodna.cli.main:main"
    assert scripts["repodna-engine"] == "repodna.cli.main:main"


def test_python_distribution_version_consistency() -> None:
    pyproject = _load_pyproject()
    server_json = _load_server_json()
    pkg_version = pyproject["project"]["version"]

    assert __version__ == pkg_version
    assert server_json["version"] == pkg_version
    assert server_json["packages"][0]["version"] == pkg_version

    # VS Code extension stays independently versioned at 1.0.1 for this Python-only patch
    vscode_pkg = json.loads(
        (REPO_ROOT / "extensions" / "vscode" / "package.json").read_text(encoding="utf-8")
    )
    assert vscode_pkg["version"] == "1.0.1"


def test_server_json_mcp_registry_metadata_and_launch_config() -> None:
    server_json = _load_server_json()

    assert server_json["$schema"] == "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json"
    assert server_json["name"] == EXPECTED_MCP_NAME
    assert server_json["title"] == "RepoDNA"
    assert 1 <= len(server_json["description"]) <= 100
    assert server_json["websiteUrl"] == "https://cihanak1.github.io/RepoDNA/"
    assert server_json["repository"]["url"] == "https://github.com/Cihanak1/RepoDNA"
    assert server_json["repository"]["source"] == "github"
    assert server_json["repository"]["id"] == "1449650115"

    # Ensure plain URLs (no Markdown link formatting)
    for url in (server_json["websiteUrl"], server_json["repository"]["url"]):
        assert url.startswith("https://")
        assert "](" not in url

    packages = server_json["packages"]
    assert len(packages) == 1
    pkg = packages[0]
    assert pkg["registryType"] == "pypi"
    assert pkg["registryBaseUrl"] == "https://pypi.org"
    assert pkg["identifier"] == "repodna-engine"
    assert pkg["runtimeHint"] == "uvx"
    assert pkg["transport"] == {"type": "stdio"}
    # Direct uvx launch without --from workaround
    assert "runtimeArguments" not in pkg

    pkg_args = pkg["packageArguments"]
    assert pkg_args[0]["type"] == "positional"
    assert pkg_args[0]["value"] == "mcp"
    assert pkg_args[0]["isRequired"] is True

    allowed_root_arg = next(a for a in pkg_args if a.get("name") == "--allowed-root")
    assert allowed_root_arg["type"] == "named"
    assert allowed_root_arg["isRequired"] is False
    assert allowed_root_arg["isRepeated"] is True

    # Verify CLI parser actually supports `mcp --allowed-root`
    parser = build_arg_parser()
    parsed = parser.parse_args(["mcp", "--allowed-root", str(REPO_ROOT)])
    assert parsed.command == "mcp"
    assert parsed.allowed_roots == [str(REPO_ROOT)]

    env_vars = {e["name"]: e for e in pkg["environmentVariables"]}
    assert "REPODNA_ALLOWED_ROOTS" in env_vars
    assert env_vars["REPODNA_ALLOWED_ROOTS"]["isRequired"] is False
    assert env_vars["REPODNA_ALLOWED_ROOTS"]["isSecret"] is False

    assert "REPODNA_MCP_TOOL_PROFILE" in env_vars
    assert env_vars["REPODNA_MCP_TOOL_PROFILE"]["default"] == "full"
    assert set(env_vars["REPODNA_MCP_TOOL_PROFILE"]["choices"]) == set(VALID_TOOL_PROFILES)


def test_mcp_server_full_profile_47_tools_and_fail_closed_roots(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed"
    outside_dir = tmp_path / "outside"
    allowed_dir.mkdir()
    outside_dir.mkdir()

    server = RepoDNAMCPServer(allowed_roots=[allowed_dir], tool_profile="full")
    tools = server.get_tools_list()
    assert len(tools) == 47

    # Fail-closed check: target outside authorized root must be rejected
    result = server.call_tool(
        "repodna_repository_overview",
        {"target": str(outside_dir)},
    )
    assert result.get("isError") is True
