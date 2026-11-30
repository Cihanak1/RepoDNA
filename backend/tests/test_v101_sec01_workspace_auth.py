"""SEC-01 & COR-01 regression tests: Workspace authorization boundaries & MCP canonical root identity."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from repodna.api.app import app
from repodna.mcp.server import RepoDNAMCPServer
from repodna.mcp.workspace_tools import WORKSPACE_MCP_TOOL_NAMES, dispatch_workspace_tool
from repodna.workspace.federation import get_workspace_orchestrator
from repodna.workspace.manifest import load_and_validate_workspace_manifest
from repodna.workspace.models import WorkspaceValidationError


def _make_mini_repo(root: Path, name: str) -> Path:
    repo = root / name
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "main.py").write_text(f"def run_{name.replace('-', '_')}() -> int:\n    return 1\n", encoding="utf-8")
    return repo


def _write_manifest(manifest_path: Path, repos: list[tuple[str, str]], ws_id: str = "ws_sec01") -> Path:
    lines = [
        'schema_version: "1.0"',
        f'workspace_id: "{ws_id}"',
        'name: "SEC01 Test Workspace"',
        "repositories:",
    ]
    for alias, rpath in repos:
        lines.append(f'  - alias: "{alias}"')
        lines.append(f'    path: "{rpath}"')
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest_path


def test_sec01_empty_authorized_roots_fails_closed(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    _make_mini_repo(ws_dir, "svc_a")
    manifest = _write_manifest(ws_dir / "repodna-workspace.yml", [("svc_a", "./svc_a")])

    with pytest.raises(WorkspaceValidationError) as exc:
        load_and_validate_workspace_manifest(manifest, authorized_roots=[])
    assert exc.value.code == "UNAUTHORIZED_PATH"


def test_sec01_require_authorized_roots_rejects_none(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    _make_mini_repo(ws_dir, "svc_a")
    manifest = _write_manifest(ws_dir / "repodna-workspace.yml", [("svc_a", "./svc_a")])

    with pytest.raises(WorkspaceValidationError) as exc:
        load_and_validate_workspace_manifest(manifest, authorized_roots=None, require_authorized_roots=True)
    assert exc.value.code == "UNAUTHORIZED_PATH"


def test_sec01_mcp_all_five_workspace_tools_enforce_allowed_roots(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()
    _make_mini_repo(allowed, "svc_ok")
    _make_mini_repo(outside, "svc_secret")

    # 1. Manifest outside allowed_roots
    outside_manifest = _write_manifest(outside / "repodna-workspace.yml", [("svc_secret", "./svc_secret")], "ws_out")
    # 2. Manifest inside allowed_roots pointing to member outside allowed_roots
    escape_manifest = _write_manifest(
        allowed / "escape-workspace.yml",
        [("svc_ok", "./svc_ok"), ("svc_secret", "../outside/svc_secret")],
        "ws_esc",
    )
    # 3. Authorized manifest and member
    valid_manifest = _write_manifest(allowed / "repodna-workspace.yml", [("svc_ok", "./svc_ok")], "ws_ok")

    server = RepoDNAMCPServer(allowed_roots=[allowed])

    tool_args_map = {
        "repodna_workspace_overview": lambda m: {"manifest_path": str(m)},
        "repodna_workspace_dependencies": lambda m: {"manifest_path": str(m)},
        "repodna_workspace_contracts": lambda m: {"manifest_path": str(m)},
        "repodna_workspace_impact": lambda m: {"manifest_path": str(m), "changed_alias": "svc_ok"},
        "repodna_workspace_context": lambda m: {"manifest_path": str(m), "task": "check svc", "token_budget": 512},
    }
    assert set(tool_args_map.keys()) == set(WORKSPACE_MCP_TOOL_NAMES)

    for idx, (tool_name, arg_fn) in enumerate(tool_args_map.items(), start=1):
        # Valid succeeds
        ok_resp = server.handle_request(
            {"jsonrpc": "2.0", "id": idx * 10 + 1, "method": "tools/call", "params": {"name": tool_name, "arguments": arg_fn(valid_manifest)}}
        )
        assert ok_resp is not None and not ok_resp["result"].get("isError"), f"{tool_name} failed on authorized workspace: {ok_resp}"

        # Outside manifest rejected
        out_resp = server.handle_request(
            {"jsonrpc": "2.0", "id": idx * 10 + 2, "method": "tools/call", "params": {"name": tool_name, "arguments": arg_fn(outside_manifest)}}
        )
        assert out_resp is not None and out_resp["result"].get("isError"), f"{tool_name} allowed unauthorized manifest!"
        assert "UNAUTHORIZED" in out_resp["result"]["content"][0]["text"].upper()

        # Authorized manifest with unauthorized member rejected
        esc_resp = server.handle_request(
            {"jsonrpc": "2.0", "id": idx * 10 + 3, "method": "tools/call", "params": {"name": tool_name, "arguments": arg_fn(escape_manifest)}}
        )
        assert esc_resp is not None and esc_resp["result"].get("isError"), f"{tool_name} allowed unauthorized member escape!"
        assert "UNAUTHORIZED" in esc_resp["result"]["content"][0]["text"].upper()


def test_sec01_dispatch_workspace_tool_requires_authorized_roots_by_default(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    _make_mini_repo(ws_dir, "svc_a")
    manifest = _write_manifest(ws_dir / "repodna-workspace.yml", [("svc_a", "./svc_a")])

    with pytest.raises(WorkspaceValidationError):
        dispatch_workspace_tool("repodna_workspace_overview", {"manifest_path": str(manifest)})


def test_sec01_rest_workspace_routes_reject_member_escape_and_unauthorized_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws_dir = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws_dir.mkdir()
    outside.mkdir()
    _make_mini_repo(ws_dir, "svc_ok")
    _make_mini_repo(outside, "svc_secret")

    escape_manifest = _write_manifest(
        ws_dir / "escape.yml",
        [("svc_ok", "./svc_ok"), ("svc_secret", "../outside/svc_secret")],
        "ws_rest_esc",
    )
    valid_manifest = _write_manifest(ws_dir / "valid.yml", [("svc_ok", "./svc_ok")], "ws_rest_ok")

    client = TestClient(app)

    # Even without env var, manifest-dir containment blocks ../outside escape on all 3 POST routes
    for route, payload in [
        ("/api/workspaces/analyze", {"manifest_path": str(escape_manifest)}),
        ("/api/workspaces/impact", {"manifest_path": str(escape_manifest), "changed_alias": "svc_ok"}),
        ("/api/workspaces/context", {"manifest_path": str(escape_manifest), "task": "check", "token_budget": 512}),
    ]:
        resp = client.post(route, json=payload)
        assert resp.status_code in (400, 403), f"{route} allowed escape: {resp.status_code} {resp.text}"

    # Valid manifest succeeds
    ok = client.post("/api/workspaces/analyze", json={"manifest_path": str(valid_manifest)})
    assert ok.status_code == 200

    # If REPODNA_WORKSPACE_ALLOWED_ROOTS changes to exclude ws_dir, cached freshness must also be inaccessible
    monkeypatch.setenv("REPODNA_WORKSPACE_ALLOWED_ROOTS", str(outside))
    stale_fresh = client.get("/api/workspaces/ws_rest_ok/freshness")
    assert stale_fresh.status_code in (403, 404)


def test_sec01_symlink_member_escape_rejected(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws_dir.mkdir()
    outside.mkdir()
    secret_repo = _make_mini_repo(outside, "secret_repo")
    link_path = ws_dir / "linked_repo"
    try:
        os.symlink(secret_repo, link_path, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host")

    manifest = _write_manifest(ws_dir / "repodna-workspace.yml", [("linked", "./linked_repo")], "ws_sym")
    with pytest.raises(WorkspaceValidationError) as exc:
        get_workspace_orchestrator().analyze_manifest_file(manifest, authorized_roots=[ws_dir])
    assert exc.value.code == "UNAUTHORIZED_PATH"


def test_sec01_ntfs_junction_and_same_basename_isolation(tmp_path: Path) -> None:
    import subprocess
    import sys

    allowed = tmp_path / "root"
    evil_sibling = tmp_path / "root-evil"
    allowed.mkdir()
    evil_sibling.mkdir()
    _make_mini_repo(allowed, "app")
    secret_repo = _make_mini_repo(evil_sibling, "app")

    # Prefix attack: /root-evil must NOT match authorized root /root
    evil_manifest = _write_manifest(evil_sibling / "repodna-workspace.yml", [("app", "./app")], "ws_prefix")
    with pytest.raises(WorkspaceValidationError) as exc:
        load_and_validate_workspace_manifest(evil_manifest, authorized_roots=[allowed])
    assert exc.value.code == "UNAUTHORIZED_PATH"

    # Windows NTFS junction escape (works without elevation on Windows)
    if sys.platform == "win32":
        junction_path = allowed / "junc_escape"
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junction_path), str(secret_repo)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and junction_path.exists():
            try:
                j_manifest = _write_manifest(allowed / "junc.yml", [("junc", "./junc_escape")], "ws_junc")
                with pytest.raises(WorkspaceValidationError) as jexc:
                    get_workspace_orchestrator().analyze_manifest_file(j_manifest, authorized_roots=[allowed])
                assert jexc.value.code == "UNAUTHORIZED_PATH"
            finally:
                subprocess.run(["cmd", "/c", "rmdir", str(junction_path)], capture_output=True, check=False)


def test_cor01_mcp_agent_service_uses_canonical_resolved_root_not_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_a = _make_mini_repo(tmp_path, "repo_a")
    repo_b = _make_mini_repo(tmp_path, "repo_b")
    monkeypatch.chdir(repo_b)

    server = RepoDNAMCPServer(allowed_roots=[repo_a])
    svc = server._get_agent_service(target=".")
    assert svc.repo_root is not None
    assert svc.repo_root.resolve() == repo_a.resolve()
    assert svc.indexer.root_path.resolve() == repo_a.resolve()
