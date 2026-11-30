"""SEC-02, SEC-03, SEC-04, SEC-11, SEC-12 regression tests: Contract containment, historical sensitive files, unified secret redaction, and bounded expansion."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from repodna.agent.expansion import ProgressiveContextExpander
from repodna.agent.models import ContextExpansionRequest, ExpansionTargetType
from repodna.brain.indexer import SymbolIndexer
from repodna.context.builder import AgentContextBuilder
from repodna.contract.loader import MAX_CONTRACT_SIZE_BYTES, find_contract_file, load_contract_file
from repodna.core.analyzer import run_repository_analysis
from repodna.history.evidence import HistoricalEvidenceProvider
from repodna.mcp.server import RepoDNAMCPServer
from repodna.schemas.models import ScanRequest, SourceType
from repodna.security.validators import (
    DEFAULT_MAX_EVIDENCE_BYTES,
    SecurityValidationError,
    is_sensitive_relative_path,
    redact_secrets_unified,
)

# Synthetic non-real secret placeholders (safe test fixtures only)
SYNTH_GHP = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
SYNTH_GPAT = "github_pat_" + "11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz0123456789ABCDEF"
SYNTH_SK_PROJ = "sk-proj-" + "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
SYNTH_BEARER = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
SYNTH_DB_URI = "postgres://admin_user:Sup3rS3cretP@ss@db.internal.local:5432/prod"
SYNTH_PEM = (
    "-----BEGIN RSA PRIVATE KEY-----\n"
    "MIIEowIBAAKCAQEAt3stFakeKeyBodyLineOne1234567890ABCDEFGHIJKLMN\n"
    "OPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/==\n"
    "-----END RSA PRIVATE KEY-----"
)


def _init_git_repo(repo: Path) -> str:
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@repodna.local"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "RepoDNA Test"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "initial"], check=True, capture_output=True)
    sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    return sha


def test_sec02_contract_rejects_oversized_binary_and_symlink(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".repodna").mkdir(parents=True)

    # Valid contract happy-path succeeds via load_contract_file(repo_root=...) & MCP repodna_get_contract
    valid_contract = repo / ".repodna" / "architecture.yml"
    valid_contract.write_text("version: 1\nrules: []\n", encoding="utf-8")
    loaded = load_contract_file(valid_contract, repo_root=repo)
    assert loaded.version == 1
    server = RepoDNAMCPServer(allowed_roots=[repo])
    ok_yaml = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "repodna_get_contract", "arguments": {"target": ".", "format": "yaml"}},
        }
    )
    assert ok_yaml is not None and not ok_yaml["result"].get("isError")
    assert "version:" in ok_yaml["result"]["content"][0]["text"]

    # Oversized contract rejected in MCP tool_get_contract(format="yaml")
    big_contract = repo / ".repodna" / "architecture.yml"
    big_contract.write_text("version: 1\n" + ("# pad\n" * (MAX_CONTRACT_SIZE_BYTES // 5)), encoding="utf-8")
    server = RepoDNAMCPServer(allowed_roots=[repo])
    resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "repodna_get_contract", "arguments": {"target": ".", "format": "yaml"}},
        }
    )
    assert resp is not None and resp["result"].get("isError"), "Oversized contract YAML must be rejected"

    # Binary contract rejected
    big_contract.write_bytes(b"\x00\x01\x02\xff\xfeBINARY_CONTRACT")
    with pytest.raises((SecurityValidationError, ValueError)):
        load_contract_file(big_contract, repo_root=repo)

    # Symlink contract rejected by find_contract_file & load_contract_file
    big_contract.unlink()
    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("SECRET_OUTSIDE_CONTENT", encoding="utf-8")
    try:
        os.symlink(outside_secret, big_contract)
        assert find_contract_file(repo) is None
        with pytest.raises(SecurityValidationError):
            load_contract_file(big_contract, repo_root=repo)
    except OSError:
        # On unprivileged Windows, verify containment check directly with an out-of-root path
        with pytest.raises(SecurityValidationError):
            load_contract_file(outside_secret, repo_root=repo)


def test_sec03_historical_evidence_blocks_sensitive_files(tmp_path: Path) -> None:
    repo = tmp_path / "hist_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "config" / ".ssh").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("def ok() -> int:\n    return 42\n", encoding="utf-8")
    (repo / ".env").write_text(f"API_TOKEN={SYNTH_GHP}\n", encoding="utf-8")
    (repo / ".env.production").write_text("DB_PASS=synthetic_prod_secret\n", encoding="utf-8")
    (repo / "config" / ".ssh" / "id_rsa").write_text(SYNTH_PEM + "\n", encoding="utf-8")
    (repo / "credentials.json").write_text('{"client_secret": "synthetic"}\n', encoding="utf-8")
    sha = _init_git_repo(repo)

    provider = HistoricalEvidenceProvider(repo)
    # Normal historical source file succeeds
    assert "return 42" in provider.read_historical_file(sha, "src/app.py")

    # Sensitive files rejected
    for sensitive in (".env", ".env.production", "config/.ssh/id_rsa", "credentials.json", ".ENV"):
        assert is_sensitive_relative_path(sensitive)
        with pytest.raises(SecurityValidationError) as exc:
            provider.read_historical_file(sha, sensitive)
        assert exc.value.code == "SENSITIVE_FILE_BLOCKED"


def test_sec04_and_sec12_unified_redaction_across_brain_history_context_and_mcp(tmp_path: Path) -> None:
    repo = tmp_path / "sec_repo"
    (repo / "src").mkdir(parents=True)
    src_file = repo / "src" / "creds.py"
    src_file.write_text(
        f'def connect() -> str:\n'
        f'    tok1 = "{SYNTH_GHP}"\n'
        f'    tok2 = "{SYNTH_GPAT}"\n'
        f'    tok3 = "{SYNTH_SK_PROJ}"\n'
        f'    hdr = "{SYNTH_BEARER}"\n'
        f'    db = "{SYNTH_DB_URI}"\n'
        f'    return tok1\n\n'
        f'PEM_DATA = """\n{SYNTH_PEM}\n"""\n',
        encoding="utf-8",
    )
    sha = _init_git_repo(repo)

    # 1. Unified redactor covers PEM body + modern tokens + Bearer + DB URI + unquoted assignment
    redacted_pem, pem_cnt = redact_secrets_unified(SYNTH_PEM)
    assert pem_cnt >= 1
    assert "MIIEowIBAAKCAQEAt3stFakeKeyBodyLineOne" not in redacted_pem
    assert "OPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz" not in redacted_pem

    for sample, leak_substr in [
        (SYNTH_GHP, SYNTH_GHP),
        (SYNTH_GPAT, SYNTH_GPAT),
        (SYNTH_SK_PROJ, SYNTH_SK_PROJ),
        (SYNTH_BEARER, "eyJhbGciOiJIUzI1NiJ9"),
        (SYNTH_DB_URI, "Sup3rS3cretP@ss"),
        ("API_SECRET_KEY=unquoted_super_secret_value_12345", "unquoted_super_secret_value_12345"),
    ]:
        out, n = redact_secrets_unified(sample)
        assert n >= 1, f"Failed to redact: {sample}"
        assert leak_substr not in out

    # Legitimate code is NOT over-redacted
    clean_code = "def calculate_total(price: float, tax_rate: float) -> float:\n    return price * (1.0 + tax_rate)\n"
    clean_out, clean_cnt = redact_secrets_unified(clean_code)
    assert clean_cnt == 0 and clean_out == clean_code

    # 2. Brain evidence, MCP repodna_get_evidence, MCP repodna_history_evidence, and legacy Context Builder
    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo)))
    indexer = SymbolIndexer(repo, analysis=analysis)
    indexer.index_all()
    all_ev = indexer.ledger.get_all()
    assert len(all_ev) > 0
    for ev in all_ev:
        assert SYNTH_GHP not in ev.code_snippet
        assert SYNTH_GPAT not in ev.code_snippet
        assert SYNTH_SK_PROJ not in ev.code_snippet
        assert "Sup3rS3cretP@ss" not in ev.code_snippet

    # Legacy context builder
    ctx = AgentContextBuilder.build_context(analysis, query="connect", max_tokens=2000, indexer=indexer)
    ctx_dump = ctx.model_dump_json()
    assert SYNTH_GHP not in ctx_dump
    assert SYNTH_SK_PROJ not in ctx_dump

    # MCP repodna_get_evidence & repodna_history_evidence
    server = RepoDNAMCPServer(allowed_roots=[repo])
    ev_resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "repodna_get_evidence", "arguments": {"target": ".", "file_path": "src/creds.py"}},
        }
    )
    assert ev_resp is not None
    ev_text = ev_resp["result"]["content"][0]["text"]
    assert SYNTH_GHP not in ev_text
    assert SYNTH_SK_PROJ not in ev_text

    hist_resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "repodna_history_evidence",
                "arguments": {"target": ".", "commit_sha": sha, "file_path": "src/creds.py", "line_start": 1, "line_end": 12},
            },
        }
    )
    assert hist_resp is not None
    hist_text = hist_resp["result"]["content"][0]["text"]
    assert SYNTH_GHP not in hist_text
    assert "MIIEowIBAAKCAQEA" not in hist_text


def test_sec11_progressive_expander_rejects_oversized_and_binary_files(tmp_path: Path) -> None:
    repo = tmp_path / "exp_repo"
    (repo / "src").mkdir(parents=True)
    normal = repo / "src" / "ok.py"
    normal.write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo)))
    indexer = SymbolIndexer(repo, analysis=analysis)
    indexer.index_all()

    expander = ProgressiveContextExpander(
        analysis=analysis, indexer=indexer, repo_id="repo_exp", snapshot_id="snap_exp", repo_root=repo
    )
    # Valid FILE expansion happy-path succeeds (proves 3-tuple unpacking works)
    res_ok = expander.expand(
        ContextExpansionRequest(target_type=ExpansionTargetType.FILE, target_id="src/ok.py", token_budget=512)
    )
    assert res_ok.status == "ok", f"Valid FILE expansion failed: {res_ok}"

    # Overwrite ok.py on disk to exceed DEFAULT_MAX_EVIDENCE_BYTES
    normal.write_text("# " + ("A" * (DEFAULT_MAX_EVIDENCE_BYTES + 2048)) + "\n", encoding="utf-8")
    res_big = expander.expand(
        ContextExpansionRequest(target_type=ExpansionTargetType.FILE, target_id="src/ok.py", token_budget=512)
    )
    assert res_big.status == "scope_violation", f"Oversized file should be rejected, got {res_big.status}"

    # Overwrite ok.py on disk with binary null bytes
    normal.write_bytes(b"\x00\x01\x02BINARY_PAYLOAD")
    res_bin = expander.expand(
        ContextExpansionRequest(target_type=ExpansionTargetType.FILE, target_id="src/ok.py", token_budget=512)
    )
    assert res_bin.status == "scope_violation", f"Binary file should be rejected, got {res_bin.status}"
