"""Comprehensive unit, integration, adversarial, and differential tests for
RepoDNA v0.13.0 — Multi-Repository Intelligence.

Zero target code execution. All fixtures are static multi-language repositories.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from repodna.api.app import app
from repodna.cli.main import main as cli_main
from repodna.ecosystem.contracts import CLIExitCode
from repodna.mcp.server import RepoDNAMCPServer
from repodna.workspace.compatibility import compare_contracts
from repodna.workspace.context import compile_workspace_context
from repodna.workspace.contracts import parse_openapi_file
from repodna.workspace.federation import FederatedWorkspaceOrchestrator
from repodna.workspace.identity import check_workspace_freshness, compute_canonical_repository_id
from repodna.workspace.impact import compute_workspace_impact
from repodna.workspace.manifest import load_and_validate_workspace_manifest
from repodna.workspace.models import (
    CompatibilityClassification,
    WorkspaceConsistencyStatus,
    WorkspacePolicyVerdict,
    WorkspaceValidationError,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ACTION_SCRIPT = REPO_ROOT / "integrations" / "github-action" / "run_action.py"


def _load_action_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("repodna_action_v013", ACTION_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _create_fixture_workspace(base: Path) -> tuple[Path, dict[str, Path]]:
    """Creates a realistic 4-repo static workspace:
    - shared-sdk (Python package `acme-sdk` v1.2.0)
    - auth-api (Python FastAPI service depending on `acme-sdk` + OpenAPI 3.0 contract)
    - web-client (TypeScript frontend consuming `/api/v1/login`)
    - billing-svc (C# service with .csproj PackageReference)
    """
    shared = base / "shared-sdk"
    auth = base / "auth-api"
    web = base / "web-client"
    billing = base / "billing-svc"
    for d in (shared, auth, web, billing):
        d.mkdir(parents=True)

    (shared / "pyproject.toml").write_text(
        '[project]\nname = "acme-sdk"\nversion = "1.2.0"\n',
        encoding="utf-8",
    )
    (shared / "sdk.py").write_text("def verify_token(tok: str) -> bool:\n    return bool(tok)\n", encoding="utf-8")

    (auth / "pyproject.toml").write_text(
        '[project]\nname = "auth-api"\nversion = "2.0.0"\ndependencies = ["acme-sdk>=1.0.0"]\n',
        encoding="utf-8",
    )
    (auth / "main.py").write_text(
        'from fastapi import FastAPI\napp = FastAPI()\n\n@app.post("/api/v1/login")\ndef login():\n    return {"ok": True}\n',
        encoding="utf-8",
    )
    (auth / "openapi.yaml").write_text(
        """openapi: "3.0.3"
info:
  title: Auth Service API
  version: "1.0.0"
paths:
  /api/v1/login:
    post:
      operationId: loginUser
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [email, password]
              properties:
                email:
                  type: string
                password:
                  type: string
      responses:
        "200":
          description: OK
          content:
            application/json:
              schema:
                type: object
                properties:
                  token:
                    type: string
                  role:
                    type: string
                    enum: [user, admin]
""",
        encoding="utf-8",
    )

    (web / "package.json").write_text(
        json.dumps({"name": "web-client", "version": "1.0.0", "dependencies": {}}),
        encoding="utf-8",
    )
    (web / "client.ts").write_text(
        'export async function login(email: string) {\n  return fetch("/api/v1/login", { method: "POST" });\n}\n',
        encoding="utf-8",
    )

    (billing / "Billing.csproj").write_text(
        '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><AssemblyName>BillingSvc</AssemblyName><Version>1.0.0</Version></PropertyGroup></Project>\n',
        encoding="utf-8",
    )
    (billing / "Program.cs").write_text("namespace Billing { public class Program { } }\n", encoding="utf-8")

    manifest = base / "repodna-workspace.yml"
    manifest.write_text(
        """schema_version: "1.0"
workspace_id: ws_acme
name: Acme Multi-Repo Fixture
repositories:
  - alias: shared-sdk
    path: ./shared-sdk
    role: library
  - alias: auth-api
    path: ./auth-api
    role: service
    contracts:
      - openapi.yaml
  - alias: web-client
    path: ./web-client
    role: frontend
  - alias: billing-svc
    path: ./billing-svc
    role: service
policies:
  - rule_id: NO_CIRCULAR_REPOS
    kind: no_circular_repo_dependencies
    severity: critical
    title: Prevent circular repository dependencies
  - rule_id: NO_BILLING_TO_WEB
    kind: forbidden_repo_dependency
    severity: warning
    title: Billing must not depend on web-client
    params:
      from_alias: billing-svc
      to_alias: web-client
""",
        encoding="utf-8",
    )
    return manifest, {"shared": shared, "auth": auth, "web": web, "billing": billing}


# ---------------------------------------------------------------------------
# 1. Canonical Identity & Manifest Security
# ---------------------------------------------------------------------------


def test_same_basename_repositories_produce_distinct_ids(tmp_path: Path) -> None:
    a = tmp_path / "team-a" / "service"
    b = tmp_path / "team-b" / "service"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    assert compute_canonical_repository_id(a) != compute_canonical_repository_id(b)


def test_manifest_rejects_duplicate_alias_and_executable_keys(tmp_path: Path) -> None:
    dup = tmp_path / "dup.yml"
    dup.write_text(
        """schema_version: "1.0"
workspace_id: ws_dup
name: Dup
repositories:
  - alias: api
    path: ./a
  - alias: api
    path: ./b
""",
        encoding="utf-8",
    )
    with pytest.raises(WorkspaceValidationError) as exc_info:
        load_and_validate_workspace_manifest(dup)
    assert exc_info.value.code == "DUPLICATE_ALIAS"

    bad_exec = tmp_path / "exec.yml"
    bad_exec.write_text(
        """schema_version: "1.0"
workspace_id: ws_exec
name: Exec
script: "echo pwned"
repositories:
  - alias: api
    path: ./a
""",
        encoding="utf-8",
    )
    with pytest.raises(WorkspaceValidationError) as exc_info2:
        load_and_validate_workspace_manifest(bad_exec)
    assert exc_info2.value.code == "EXECUTABLE_KEY_FORBIDDEN"


# ---------------------------------------------------------------------------
# 2. OpenAPI Security & Variance-Aware Compatibility
# ---------------------------------------------------------------------------


def test_openapi_blocks_remote_ref_ssrf_and_handles_circular_refs(tmp_path: Path) -> None:
    spec_path = tmp_path / "openapi.yaml"
    spec_path.write_text(
        """openapi: "3.0.3"
info:
  title: Security Test API
  version: "1.0.0"
paths:
  /nodes:
    get:
      responses:
        "200":
          description: ok
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/Node"
  /remote:
    get:
      responses:
        "200":
          description: remote
          content:
            application/json:
              schema:
                $ref: "https://evil.example.com/ssrf.json"
components:
  schemas:
    Node:
      type: object
      properties:
        id:
          type: string
        child:
          $ref: "#/components/schemas/Node"
""",
        encoding="utf-8",
    )
    contract = parse_openapi_file(
        spec_path, repo_root=tmp_path, repository_id="r1", repository_alias="sec-api"
    )
    assert contract is not None
    assert len(contract.operations) == 2
    # Remote ref must be blocked and disclosed in limitations
    assert any("remote" in lim.lower() or "ref" in lim.lower() for lim in contract.limitations)


def test_contract_compatibility_variance_semantics(tmp_path: Path) -> None:
    before_p = tmp_path / "before.yaml"
    after_p = tmp_path / "after.yaml"
    before_p.write_text(
        """openapi: "3.0.3"
info: { title: API, version: "1.0.0" }
paths:
  /users:
    post:
      requestBody:
        content:
          application/json:
            schema:
              type: object
              required: [email]
              properties:
                email: { type: string }
      responses:
        "200":
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  id: { type: string }
                  status: { type: string, enum: [active, pending] }
  /legacy:
    get:
      responses:
        "200": { description: ok }
""",
        encoding="utf-8",
    )
    after_p.write_text(
        """openapi: "3.0.3"
info: { title: API, version: "2.0.0" }
paths:
  /users:
    post:
      requestBody:
        content:
          application/json:
            schema:
              type: object
              required: [email, tenant_id]
              properties:
                email: { type: string }
                tenant_id: { type: string }
                nickname: { type: string }
      responses:
        "200":
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  status: { type: string, enum: [active, pending, suspended] }
""",
        encoding="utf-8",
    )
    c_before = parse_openapi_file(before_p, repo_root=tmp_path, repository_id="r1", repository_alias="api")
    c_after = parse_openapi_file(after_p, repo_root=tmp_path, repository_id="r1", repository_alias="api")
    assert c_before is not None and c_after is not None
    findings = compare_contracts(c_before, c_after, affected_consumers=["web-client"])

    by_type = {f.change_type: f.classification for f in findings}
    assert by_type.get("endpoint_removed") == CompatibilityClassification.BREAKING
    assert by_type.get("new_required_request_property") == CompatibilityClassification.BREAKING
    assert by_type.get("optional_request_property_added") == CompatibilityClassification.NON_BREAKING
    assert by_type.get("response_property_removal") == CompatibilityClassification.BREAKING
    assert by_type.get("response_enum_expansion") == CompatibilityClassification.POTENTIALLY_BREAKING


# ---------------------------------------------------------------------------
# 3. Full vs Incremental Differential Equivalence, Impact, Context & Freshness
# ---------------------------------------------------------------------------


def test_federated_workspace_differential_equivalence_impact_and_context(tmp_path: Path) -> None:
    manifest, dirs = _create_fixture_workspace(tmp_path)
    orch = FederatedWorkspaceOrchestrator()

    # Cold run
    full_res = orch.analyze_manifest_file(manifest, use_incremental_cache=False)
    assert full_res.snapshot.available_count == 4
    assert full_res.snapshot.missing_or_failed_count == 0
    assert full_res.policy_report.verdict == WorkspacePolicyVerdict.PASS
    assert len(full_res.contracts) == 1
    assert len(full_res.services) >= 1

    # Warm incremental run (must reuse all 4 repos and match edges/contracts/policies)
    orch_inc = FederatedWorkspaceOrchestrator()
    first_inc = orch_inc.analyze_manifest_file(manifest, use_incremental_cache=True)
    second_inc = orch_inc.analyze_manifest_file(manifest, use_incremental_cache=True)
    assert second_inc.reused_repositories == 4
    assert second_inc.recomputed_repositories == 0
    assert len(second_inc.topology.edges) == len(full_res.topology.edges)
    assert len(second_inc.contracts) == len(full_res.contracts)
    assert second_inc.policy_report.verdict == full_res.policy_report.verdict

    # Freshness check before mutation
    assert check_workspace_freshness(first_inc.snapshot) == WorkspaceConsistencyStatus.VERIFIED_VECTOR

    # Edit single repo -> only 1 repo recomputed, 3 reused
    (dirs["billing"] / "Extra.cs").write_text("namespace Billing { public class Extra {} }\n", encoding="utf-8")
    third_inc = orch_inc.analyze_manifest_file(manifest, use_incremental_cache=True)
    assert third_inc.reused_repositories == 3
    assert third_inc.recomputed_repositories == 1

    # Impact propagation from shared-sdk -> auth-api
    impact = compute_workspace_impact(full_res, changed_alias="shared-sdk")
    direct_aliases = {i.repository_alias for i in impact.direct_impacts}
    assert "auth-api" in direct_aliases

    # Global token-budgeted context compilation
    pack = compile_workspace_context(full_res, task="Inspect auth login endpoint and SDK usage", token_budget=1024)
    assert pack.used_tokens <= pack.token_budget
    assert len(pack.blocks) >= 1
    assert all(b.repository_alias for b in pack.blocks)


def test_missing_repository_produces_honest_incomplete_policy_verdict(tmp_path: Path) -> None:
    (tmp_path / "existing").mkdir()
    (tmp_path / "existing" / "a.py").write_text("x = 1\n", encoding="utf-8")
    m = tmp_path / "ws.yml"
    m.write_text(
        """schema_version: "1.0"
workspace_id: ws_missing
name: Missing Test
repositories:
  - alias: ok-repo
    path: ./existing
  - alias: gone-repo
    path: ./does-not-exist
policies:
  - rule_id: R1
    kind: no_circular_repo_dependencies
    severity: critical
    title: No cycles
""",
        encoding="utf-8",
    )
    res = FederatedWorkspaceOrchestrator().analyze_manifest_file(m, use_incremental_cache=False)
    assert res.snapshot.missing_or_failed_count == 1
    assert res.snapshot.consistency_status == WorkspaceConsistencyStatus.INCOMPLETE
    assert res.policy_report.verdict == WorkspacePolicyVerdict.INCONCLUSIVE


# ---------------------------------------------------------------------------
# 4. REST API, CLI, 47-Tool MCP & GitHub Action Workspace Mode
# ---------------------------------------------------------------------------


def test_workspace_rest_cli_mcp_and_action_integration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest, _ = _create_fixture_workspace(tmp_path)

    # REST API
    client = TestClient(app)
    r_ana = client.post("/api/workspaces/analyze", json={"manifest_path": str(manifest)})
    assert r_ana.status_code == 200
    ws_data = r_ana.json()
    assert ws_data["workspace_id"] == "ws_acme"

    r_fresh = client.get(f"/api/workspaces/{ws_data['workspace_id']}/freshness")
    assert r_fresh.status_code == 200
    assert r_fresh.json()["consistency_status"] == "VERIFIED_VECTOR"

    r_imp = client.post(
        "/api/workspaces/impact",
        json={"manifest_path": str(manifest), "changed_alias": "shared-sdk"},
    )
    assert r_imp.status_code == 200

    r_ctx = client.post(
        "/api/workspaces/context",
        json={"manifest_path": str(manifest), "task": "login", "token_budget": 1024},
    )
    assert r_ctx.status_code == 200
    assert r_ctx.json()["used_tokens"] <= 1024

    # CLI
    assert cli_main(["workspace", "analyze", str(manifest), "--format", "json"]) == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["workspace_id"] == "ws_acme"

    # MCP 47 tools (42 legacy + 5 new read-only workspace tools) via real JSON-RPC tools/list
    srv = RepoDNAMCPServer()
    resp = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert resp is not None and "result" in resp
    tools = resp["result"]["tools"]
    tool_names = {t["name"] for t in tools}
    assert len(tools) == 47
    for expected in (
        "repodna_workspace_overview",
        "repodna_workspace_dependencies",
        "repodna_workspace_contracts",
        "repodna_workspace_impact",
        "repodna_workspace_context",
    ):
        assert expected in tool_names

    # GitHub Action workspace mode
    mod = _load_action_module()
    rc, outputs = mod.run_github_action(
        {
            "REPODNA_INPUT_WORKSPACE_MANIFEST": str(manifest),
            "REPODNA_INPUT_PROFILE": "enforce",
            "REPODNA_INPUT_OUTPUT_PATH": str(tmp_path / "ci_out"),
            "REPODNA_INPUT_CACHE": "false",
        }
    )
    assert rc == int(CLIExitCode.SUCCESS)
    assert outputs["completeness"] == "complete"
    assert Path(outputs["report_path"]).exists()
