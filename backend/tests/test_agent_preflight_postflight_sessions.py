"""Tests for preflight, read-only patch inspection, postflight, evidence, sessions, and telemetry."""

from __future__ import annotations

from pathlib import Path

from repodna.agent.models import (
    ChangeIntent,
    ContextExpansionRequest,
    EvidenceValidationStatus,
    ExpansionTargetType,
    PostflightVerdict,
)
from repodna.agent.service import AgentIntelligenceService
from repodna.agent.sessions import AgentSessionStore
from repodna.agent.telemetry import AgentTelemetryCollector


def _make_cycle_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "cycle_repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(
        "from pkg.b import helper_b\n\n"
        "def func_a() -> int:\n"
        "    return helper_b()\n",
        encoding="utf-8",
    )
    (repo / "pkg" / "b.py").write_text(
        "def helper_b() -> int:\n"
        "    return 1\n",
        encoding="utf-8",
    )
    return repo


def test_preflight_hypothetical_cycle_does_not_mutate_actual_graph(tmp_path: Path) -> None:
    repo = _make_cycle_repo(tmp_path)
    svc = AgentIntelligenceService.from_target(repo, include_quality=False, use_cache=False)
    assert len(svc.analysis.cycles) == 0

    plan = svc.evaluate_preflight(
        ChangeIntent(
            intended_files=["pkg/b.py"],
            proposed_dependency_edges=[("pkg/b.py", "pkg/a.py")],
        )
    )
    assert "pkg/a.py" in plan.directly_affected_modules
    hyp_cycles = [r for r in plan.hypothetical_risks if r.category == "hypothetical_circular_dependency"]
    assert len(hyp_cycles) == 1
    assert hyp_cycles[0].is_hypothetical is True
    # Actual graph remains untouched
    assert len(svc.analysis.cycles) == 0


def test_patch_inspection_read_only_projection_and_security(tmp_path: Path) -> None:
    repo = _make_cycle_repo(tmp_path)
    svc = AgentIntelligenceService.from_target(repo, include_quality=False, use_cache=False)
    orig_b = (repo / "pkg" / "b.py").read_text(encoding="utf-8")

    valid_diff = (
        "diff --git a/pkg/b.py b/pkg/b.py\n"
        "--- a/pkg/b.py\n"
        "+++ b/pkg/b.py\n"
        "@@ -1,2 +1,3 @@\n"
        " def helper_b() -> int:\n"
        "-    return 1\n"
        "+    return 2\n"
        "+def new_helper() -> int: return 3\n"
    )
    rep = svc.inspect_patch(valid_diff)
    assert rep.read_only_guarantee is True
    assert rep.hypothetical_snapshot_id != svc.snapshot_id
    assert rep.total_files == 1
    assert rep.file_changes[0].projection_applied is True
    assert "new_helper" in rep.file_changes[0].added_symbols
    # Disk file MUST remain completely unchanged
    assert (repo / "pkg" / "b.py").read_text(encoding="utf-8") == orig_b

    # Path traversal & binary patches are rejected / flagged
    evil_diff = (
        "--- a/../../etc/passwd\n"
        "+++ b/../../etc/passwd\n"
        "@@ -1,1 +1,1 @@\n"
        "-root\n"
        "+pwn\n"
    )
    evil_rep = svc.inspect_patch(evil_diff)
    assert len(evil_rep.rejected_paths) >= 1
    assert evil_rep.total_files == 0

    # Fail-closed when hunk context mismatches (no fuzzy patch)
    fuzzy_diff = (
        "--- a/pkg/b.py\n"
        "+++ b/pkg/b.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def WRONG_LINE():\n"
        "-    return 999\n"
        "+    return 2\n"
    )
    fuzzy_rep = svc.inspect_patch(fuzzy_diff)
    assert fuzzy_rep.file_changes[0].projection_applied is False
    assert fuzzy_rep.file_changes[0].projection_error is not None


def test_postflight_inconclusive_pass_and_fail_on_new_cycle(tmp_path: Path) -> None:
    repo = _make_cycle_repo(tmp_path)
    before_svc = AgentIntelligenceService.from_target(repo, include_quality=False, use_cache=False)

    # Missing before snapshot -> honest INCONCLUSIVE
    inc = before_svc.evaluate_postflight()
    assert inc.verdict == PostflightVerdict.INCONCLUSIVE

    # Introduce an actual circular dependency in working tree
    (repo / "pkg" / "b.py").write_text(
        "from pkg.a import func_a\n\n"
        "def helper_b() -> int:\n"
        "    return 1 if func_a else 0\n",
        encoding="utf-8",
    )
    after_svc = AgentIntelligenceService.from_target(repo, include_quality=False, use_cache=False)
    fail_res = after_svc.evaluate_postflight(
        before_analysis=before_svc.analysis,
        before_snapshot_id=before_svc.snapshot_id,
        before_indexer=before_svc.indexer,
        change_intent=ChangeIntent(intended_files=["pkg/b.py"]),
    )
    assert fail_res.verdict == PostflightVerdict.FAIL
    assert len(fail_res.new_cycles) >= 1
    assert "does NOT execute repository tests" in fail_res.verdict_scope_disclaimer


def test_evidence_verification_staleness_and_secret_redaction(tmp_path: Path) -> None:
    repo = tmp_path / "sec_repo"
    repo.mkdir()
    (repo / "config.py").write_text(
        "def load_key():\n"
        "    token = 'ghp_abcdefghijklmnopqrstuvwxyz1234567890'\n"
        "    return token\n",
        encoding="utf-8",
    )
    svc = AgentIntelligenceService.from_target(repo, include_quality=False, use_cache=False)
    syms = svc.indexer.find_by_file("config.py")
    assert syms and syms[0].evidence_id
    ev_id = syms[0].evidence_id

    ver = svc.verify_evidence(ev_id)
    assert ver.status == EvidenceValidationStatus.VERIFIED
    assert ver.evidence is not None
    assert "ghp_abcdefghijklmnopqrstuvwxyz1234567890" not in ver.evidence.snippet
    assert ver.evidence.redacted is True
    assert ver.evidence.redacted_snippet_hash is not None

    # Mutate file on disk -> evidence becomes STALE
    (repo / "config.py").write_text("def load_key():\n    return 'safe'\n", encoding="utf-8")
    stale_ver = svc.verify_evidence(ev_id)
    assert stale_ver.status == EvidenceValidationStatus.STALE

    # Expansion of stale evidence explicitly reports stale
    exp = svc.expand_context(
        ContextExpansionRequest(
            target_type=ExpansionTargetType.EVIDENCE,
            target_id=ev_id,
        )
    )
    assert exp.status == "stale"


def test_bounded_agent_session_isolation_eviction_and_corruption_healing(tmp_path: Path) -> None:
    db_path = tmp_path / "sessions.sqlite3"
    store = AgentSessionStore(db_path=db_path, max_sessions=2)

    s1 = store.new_session("repo_A", "RepoA", "snap_1")
    s2 = store.new_session("repo_B", "RepoB", "snap_2")
    assert s1.live_watcher_attached is False

    # Workspace isolation: repo_B cannot read repo_A session
    assert store.get(s1.session_id, expected_repo_id="repo_B") is None
    assert store.get(s1.session_id, expected_repo_id="repo_A") is not None

    # Eviction when max_sessions exceeded
    s3 = store.new_session("repo_A", "RepoA", "snap_3")
    assert store.stats()["session_count"] <= 2
    assert store.get(s3.session_id, expected_repo_id="repo_A") is not None
    _ = s2

    # Corrupt DB self-healing (remove WAL sidecars to simulate real corrupt DB file)
    for suffix in ("-wal", "-shm"):
        sc = Path(str(db_path) + suffix)
        if sc.exists():
            sc.unlink()
    db_path.write_bytes(b"NOT A VALID SQLITE DATABASE FILE!!!")
    healed_store = AgentSessionStore(db_path=db_path, max_sessions=5)
    assert healed_store.stats()["session_count"] == 0


def test_local_telemetry_privacy_and_opt_out(tmp_path: Path) -> None:
    repo = _make_cycle_repo(tmp_path)
    collector = AgentTelemetryCollector(enabled=True)
    svc = AgentIntelligenceService.from_target(repo, include_quality=False, use_cache=False, telemetry=collector)
    svc.build_task_context("SECRET_PROMPT_MARKER_99999 find helper_b")
    summary = collector.summary()
    assert summary.total_invocations >= 1
    assert summary.external_analytics_enabled is False
    assert "SECRET_PROMPT_MARKER_99999" not in summary.model_dump_json()

    # Opt-out disables recording
    collector.clear()
    collector.set_enabled(False)
    svc.build_task_context("another task")
    assert collector.summary().total_invocations == 0
