"""Comprehensive tests for RepoDNA v0.12.0 Developer Ecosystem.

Covers:
- Shared versioned ecosystem API contracts (/api/ecosystem/handshake, /api/ecosystem/doctor)
- Expanded repodna doctor CLI (--format json)
- Declarative Plugin SDK schema validation, ReDoS protection, path traversal, and executable rejection
- Bounded zero-execution plugin rule evaluation & cache fingerprint determinism
- Hardened Composite GitHub Action runner (input validation, GITHUB_OUTPUT injection safety,
  shallow-clone honesty, SARIF 2.1.0 output, advisory/enforce exit codes)
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from repodna.api.app import app
from repodna.cli.main import main as cli_main
from repodna.core.analyzer import run_repository_analysis
from repodna.ecosystem.contracts import ECOSYSTEM_PROTOCOL_VERSION, CLIExitCode
from repodna.plugins.evaluator import evaluate_declarative_plugins
from repodna.plugins.models import (
    MAX_MANIFEST_BYTES,
    DeclarativePluginManifest,
    DeclarativeRule,
    PluginRuleKind,
    PluginValidationError,
)
from repodna.plugins.validator import (
    compute_plugins_fingerprint,
    load_and_validate_plugin_manifest,
)
from repodna.schemas.models import ScanRequest, SourceType

REPO_ROOT = Path(__file__).resolve().parents[2]
ACTION_SCRIPT = REPO_ROOT / "integrations" / "github-action" / "run_action.py"


def _load_action_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("repodna_github_action_runner", ACTION_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# 1. Shared Ecosystem Contracts & Doctor
# ---------------------------------------------------------------------------


def test_ecosystem_handshake_compatible_and_mismatch() -> None:
    client = TestClient(app)

    resp_ok = client.get("/api/ecosystem/handshake", params={"client_protocol": ECOSYSTEM_PROTOCOL_VERSION})
    assert resp_ok.status_code == 200
    data = resp_ok.json()
    assert data["protocol_version"] == ECOSYSTEM_PROTOCOL_VERSION
    assert data["compatible"] is True
    assert data["mcp_tool_count"] == 47
    assert data["read_only"] is True
    assert data["zero_execution"] is True
    assert data["capabilities"]["declarative_plugins"] is True

    resp_mismatch = client.get("/api/ecosystem/handshake", params={"client_protocol": "2.0"})
    assert resp_mismatch.status_code == 200
    mismatch_data = resp_mismatch.json()
    assert mismatch_data["compatible"] is False
    assert "incompatible" in mismatch_data["compatibility_message"].lower()


def test_ecosystem_doctor_api_and_cli_json(capsys: pytest.CaptureFixture[str]) -> None:
    client = TestClient(app)
    resp = client.get("/api/ecosystem/doctor")
    assert resp.status_code == 200
    doc = resp.json()
    assert doc["protocol_version"] == ECOSYSTEM_PROTOCOL_VERSION
    assert doc["plugin_schema_version"] == "1.0"
    assert len(doc["supported_languages"]) >= 5
    assert isinstance(doc["checks"], list) and len(doc["checks"]) >= 3

    exit_code = cli_main(["doctor", "--format", "json"])
    assert exit_code == 0
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["protocol_version"] == ECOSYSTEM_PROTOCOL_VERSION
    assert parsed["plugin_schema_version"] == "1.0"


# ---------------------------------------------------------------------------
# 2. Declarative Plugin SDK Validation & Security
# ---------------------------------------------------------------------------


def test_all_four_example_plugin_packs_validate() -> None:
    examples_dir = REPO_ROOT / "examples" / "plugins"
    packs = sorted(examples_dir.glob("*.yml"))
    assert len(packs) == 4
    for pack in packs:
        manifest = load_and_validate_plugin_manifest(pack, repo_root=REPO_ROOT)
        assert manifest.schema_version == "1.0"
        assert len(manifest.rules) >= 2


def test_plugin_cli_validate_inspect_and_schema(capsys: pytest.CaptureFixture[str]) -> None:
    sample = REPO_ROOT / "examples" / "plugins" / "layered-architecture.yml"
    assert cli_main(["plugin", "validate", str(sample), "--format", "json"]) == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["valid"] is True
    assert val_out["plugin_id"] == "repodna.layered-architecture"

    assert cli_main(["plugin", "inspect", str(sample), "--format", "json"]) == 0
    insp_out = json.loads(capsys.readouterr().out)
    assert insp_out["plugin_id"] == "repodna.layered-architecture"

    assert cli_main(["plugin", "schema"]) == 0
    schema_out = json.loads(capsys.readouterr().out)
    assert "properties" in schema_out


def test_plugin_rejects_redos_regex_patterns(tmp_path: Path) -> None:
    pack = tmp_path / "bad_regex.yml"
    pack.write_text(
        """schema_version: "1.0"
plugin_id: bad-regex-pack
name: Bad Regex
plugin_version: 1.0.0
description: ReDoS test pack
rules:
  - rule_id: RULE_REDOS_1
    kind: forbidden_import
    title: Bad regex rule
    severity: warning
    params:
      import_pattern: "(a+)+$"
""",
        encoding="utf-8",
    )
    with pytest.raises(PluginValidationError) as exc_info:
        load_and_validate_plugin_manifest(pack, repo_root=tmp_path)
    assert exc_info.value.code == "UNSAFE_REDOS_REGEX"


@pytest.mark.parametrize("forbidden_key", ["script", "command", "exec", "eval", "python", "hook"])
def test_plugin_rejects_executable_keys(tmp_path: Path, forbidden_key: str) -> None:
    pack = tmp_path / f"exec_{forbidden_key}.yml"
    pack.write_text(
        f"""schema_version: "1.0"
plugin_id: exec-pack
name: Exec Pack
version: 1.0.0
{forbidden_key}: "echo pwned"
rules:
  - rule_id: RULE_EXEC_1
    kind: forbidden_import
    title: No os
    severity: critical
    params:
      import_pattern: "^os$"
""",
        encoding="utf-8",
    )
    with pytest.raises(PluginValidationError) as exc_info:
        load_and_validate_plugin_manifest(pack, repo_root=tmp_path)
    assert exc_info.value.code == "EXECUTABLE_PLUGIN_DISALLOWED"


def test_plugin_rejects_path_traversal_and_oversized_file(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside.yml"
    outside.write_text("schema_version: '1.0'\n", encoding="utf-8")

    with pytest.raises(PluginValidationError) as exc_info:
        load_and_validate_plugin_manifest(outside, repo_root=repo)
    assert exc_info.value.code == "PATH_OUTSIDE_REPO"

    huge = repo / "huge.yml"
    huge.write_text("a" * (MAX_MANIFEST_BYTES + 100), encoding="utf-8")
    with pytest.raises(PluginValidationError) as exc_info2:
        load_and_validate_plugin_manifest(huge, repo_root=repo)
    assert exc_info2.value.code == "MANIFEST_TOO_LARGE"


def test_plugin_cache_fingerprint_changes_on_rule_edit(tmp_path: Path) -> None:
    p1 = tmp_path / "fp1.yml"
    p1.write_text(
        """schema_version: "1.0"
plugin_id: fp-pack
name: FP
plugin_version: 1.0.0
description: Fingerprint test 1
rules:
  - rule_id: RULE_FP_1
    kind: forbidden_import
    title: No pickle
    severity: critical
    params:
      import_pattern: "pickle"
""",
        encoding="utf-8",
    )
    p2 = tmp_path / "fp2.yml"
    p2.write_text(
        """schema_version: "1.0"
plugin_id: fp-pack
name: FP
plugin_version: 1.0.0
description: Fingerprint test 2
rules:
  - rule_id: RULE_FP_1
    kind: forbidden_import
    title: No pickle
    severity: warning
    params:
      import_pattern: "pickle"
""",
        encoding="utf-8",
    )
    base = load_and_validate_plugin_manifest(p1, repo_root=tmp_path)
    modified = load_and_validate_plugin_manifest(p2, repo_root=tmp_path)
    assert compute_plugins_fingerprint([base]) != compute_plugins_fingerprint([modified])


# ---------------------------------------------------------------------------
# 3. Declarative Plugin Evaluation
# ---------------------------------------------------------------------------


def test_plugin_evaluator_detects_dependency_import_and_naming_violations(tmp_path: Path) -> None:
    (tmp_path / "domain").mkdir()
    (tmp_path / "infra").mkdir()
    (tmp_path / "infra" / "db.py").write_text("def connect():\n    return 1\n", encoding="utf-8")
    (tmp_path / "domain" / "BadService.py").write_text(
        "import pickle\nfrom infra import db\n\ndef run():\n    return db.connect()\n",
        encoding="utf-8",
    )

    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(tmp_path)))
    manifest = DeclarativePluginManifest(
        schema_version="1.0",
        plugin_id="eval-pack",
        plugin_version="1.0.0",
        description="Evaluator integration test pack",
        rules=[
            DeclarativeRule(
                rule_id="NO_DOMAIN_TO_INFRA",
                kind=PluginRuleKind.PROHIBITED_DEPENDENCY_DIRECTION,
                title="Domain cannot depend on infra",
                severity="critical",
                params={"from_prefix": "domain", "to_prefix": "infra"},
            ),
            DeclarativeRule(
                rule_id="NO_PICKLE",
                kind=PluginRuleKind.FORBIDDEN_IMPORT,
                title="Do not import pickle",
                severity="warning",
                params={"import_pattern": r"^pickle$"},
            ),
            DeclarativeRule(
                rule_id="FORBIDDEN_FILENAME_PATTERN",
                kind=PluginRuleKind.PROHIBITED_AST_CONSTRUCT,
                title="Avoid BadService marker",
                severity="info",
                params={"forbidden_pattern": "BadService"},
            ),
        ],
    )

    result = evaluate_declarative_plugins([manifest], analysis)
    rule_ids = {f.rule_id for f in result.findings}
    assert "NO_DOMAIN_TO_INFRA" in rule_ids
    assert "NO_PICKLE" in rule_ids
    assert result.plugins_evaluated == ["eval-pack@1.0.0"]
    assert result.truncated_rules == []
    assert result.errors == []


# ---------------------------------------------------------------------------
# 4. Hardened Composite GitHub Action Runner
# ---------------------------------------------------------------------------


def test_action_git_ref_validation_and_github_output_injection_safety(tmp_path: Path) -> None:
    mod = _load_action_module()

    assert mod.validate_git_ref("main") == "main"
    assert mod.validate_git_ref("origin/main") == "origin/main"
    assert mod.validate_git_ref("v0.12.0") == "v0.12.0"

    for bad_ref in ["main; rm -rf /", "$(whoami)", "--upload-pack=evil", "main\nNEXT=1"]:
        with pytest.raises(ValueError):
            mod.validate_git_ref(bad_ref)

    out_file = tmp_path / "github_output.txt"
    mod.write_github_output({"verdict": "PASS\nevil=1"}, output_file=out_file)
    written = out_file.read_text(encoding="utf-8")
    assert "verdict<<EOF_" in written
    assert "PASS\nevil=1" in written


def test_action_end_to_end_advisory_and_shallow_clone_honesty(tmp_path: Path) -> None:
    mod = _load_action_module()

    repo = tmp_path / "sample_repo"
    repo.mkdir()
    (repo / "app.py").write_text("def greet(name: str) -> str:\n    return f'hello {name}'\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True)

    out_dir = tmp_path / "out_advisory"
    gh_out = tmp_path / "gh_out.txt"

    # 1. Advisory mode without baseline
    rc, outputs = mod.run_github_action(
        {
            "REPODNA_INPUT_REPOSITORY": str(repo),
            "REPODNA_INPUT_PROFILE": "advisory",
            "REPODNA_INPUT_QUALITY": "true",
            "REPODNA_INPUT_ARCHITECTURE": "true",
            "REPODNA_INPUT_OUTPUT_PATH": str(out_dir),
            "REPODNA_INPUT_CACHE": "false",
            "GITHUB_OUTPUT": str(gh_out),
        }
    )
    assert rc == int(CLIExitCode.SUCCESS)
    assert outputs["completeness"] == "complete"
    assert Path(outputs["report_path"]).exists()
    assert Path(outputs["sarif_path"]).exists()
    sarif_obj = json.loads(Path(outputs["sarif_path"]).read_text(encoding="utf-8"))
    assert sarif_obj["version"] == "2.1.0"

    # 2. Shallow clone / missing baseline ref honesty
    rc_shallow, out_shallow = mod.run_github_action(
        {
            "REPODNA_INPUT_REPOSITORY": str(repo),
            "REPODNA_INPUT_PROFILE": "enforce",
            "REPODNA_INPUT_BASELINE_REF": "nonexistent-base-ref-xyz",
            "REPODNA_INPUT_OUTPUT_PATH": str(tmp_path / "out_shallow"),
            "REPODNA_INPUT_CACHE": "false",
            "GITHUB_OUTPUT": str(tmp_path / "gh_out_shallow.txt"),
        }
    )
    assert out_shallow["completeness"] == "incomplete"
    assert out_shallow["verdict"] == "INCONCLUSIVE"
    assert rc_shallow == int(CLIExitCode.INCOMPLETE_ANALYSIS)

    # 3. Invalid baseline ref (injection attempt)
    rc_bad, out_bad = mod.run_github_action(
        {
            "REPODNA_INPUT_REPOSITORY": str(repo),
            "REPODNA_INPUT_BASELINE_REF": "main; echo evil",
            "REPODNA_INPUT_OUTPUT_PATH": str(tmp_path / "out_bad"),
            "REPODNA_INPUT_CACHE": "false",
        }
    )
    assert rc_bad == int(CLIExitCode.INVALID_CONFIG)
    assert out_bad["analysis_status"] == "invalid_baseline_ref"
