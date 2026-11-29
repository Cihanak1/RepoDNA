"""Real-filesystem integration, adversarial concurrency, security, SSE, CLI, and cross-process MCP tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from repodna.api.app import app
from repodna.core.analyzer import run_repository_analysis
from repodna.live import (
    AlertCategory,
    AlertStatus,
    FilesystemEvent,
    FreshnessLevel,
    LiveEventType,
    LiveResourceLimits,
    LiveSession,
    LiveSessionCreateRequest,
    LiveSessionManager,
    LiveSessionState,
    LiveStatePersistence,
    NormalizedEventKind,
    ReconciliationEngine,
    WatcherBackend,
    get_live_session_manager,
)
from repodna.mcp.server import RepoDNAMCPServer
from repodna.performance.cache import PersistentPerformanceCache
from repodna.schemas.models import AnalysisResult, ScanLimits, ScanRequest, SourceType


def _create_python_repo(base: Path, name: str = "sample_live_repo") -> Path:
    repo = base / name
    pkg = repo / "app"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "a.py").write_text("from app.b import helper\n\ndef entry() -> int:\n    return helper()\n", encoding="utf-8")
    (pkg / "b.py").write_text("def helper() -> int:\n    return 42\n", encoding="utf-8")
    (pkg / "c.py").write_text("def util() -> int:\n    return 7\n", encoding="utf-8")
    return repo


def _git(repo: Path, *args: str) -> None:
    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = "RepoDNA Test"
    env["GIT_AUTHOR_EMAIL"] = "test@repodna.local"
    env["GIT_COMMITTER_NAME"] = "RepoDNA Test"
    env["GIT_COMMITTER_EMAIL"] = "test@repodna.local"
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )


def test_real_native_observer_detects_atomic_save_cycle_and_releases_windows_handles(
    tmp_path: Path,
) -> None:
    repo = _create_python_repo(tmp_path, "native_watch_repo")
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")
    persistence = LiveStatePersistence(state_dir=tmp_path / "state")

    threads_before = threading.active_count()
    session = LiveSession(
        root_path=repo,
        live_limits=LiveResourceLimits(debounce_ms=100, max_batch_wait_ms=400, reconcile_interval_seconds=60.0),
        force_polling=False,
        cache=cache,
        persistence=persistence,
    )
    try:
        info = session.start(wait_initial_seconds=10.0)
        assert info.watcher_backend == WatcherBackend.NATIVE_WATCHFILES
        assert session.wait_until_idle(timeout=10.0)

        snap1, fresh1, sid1 = session.get_latest_snapshot()
        assert snap1 is not None and fresh1 == FreshnessLevel.VERIFIED_CURRENT
        assert len(snap1.cycles) == 0

        # Real VS Code / Antigravity style atomic save (write temp -> os.replace) introducing a cycle b.py -> a.py
        tmp_atomic = repo / "app" / "b.py.tmp.999"
        tmp_atomic.write_text(
            "from app.a import entry\n\ndef helper() -> int:\n    return 1 if entry else 0\n",
            encoding="utf-8",
        )
        os.replace(tmp_atomic, repo / "app" / "b.py")

        # Wait for real native watcher to detect, debounce, analyze, and publish cycle alert
        deadline = time.monotonic() + 12.0
        converged_cycle = False
        while time.monotonic() < deadline:
            snap2, fresh2, sid2 = session.get_latest_snapshot()
            if snap2 is not None and sid2 != sid1 and fresh2 == FreshnessLevel.VERIFIED_CURRENT and len(snap2.cycles) == 1:
                converged_cycle = True
                break
            time.sleep(0.05)

        assert converged_cycle, "Native watchfiles observer failed to converge on atomic-save cycle"
        alerts = session.get_alerts()
        assert any(a.category == AlertCategory.NEW_CYCLE and a.status == AlertStatus.ACTIVE for a in alerts)

        # Break the cycle with normal save -> alert resolves
        (repo / "app" / "b.py").write_text("def helper() -> int:\n    return 99\n", encoding="utf-8")
        deadline2 = time.monotonic() + 12.0
        converged_fix = False
        while time.monotonic() < deadline2:
            snap3, fresh3, _ = session.get_latest_snapshot()
            if snap3 is not None and fresh3 == FreshnessLevel.VERIFIED_CURRENT and len(snap3.cycles) == 0:
                converged_fix = True
                break
            time.sleep(0.05)
        assert converged_fix
        assert any(a.category == AlertCategory.NEW_CYCLE and a.status == AlertStatus.RESOLVED for a in session.get_alerts())
    finally:
        session.stop(timeout=4.0)

    # Windows directory handle release & thread cleanup verification
    renamed_repo = tmp_path / "native_watch_repo_renamed"
    repo.rename(renamed_repo)
    shutil.rmtree(renamed_repo)
    assert not renamed_repo.exists()
    time.sleep(0.1)
    assert threading.active_count() <= threads_before + 1


def test_polling_fallback_observer_detects_edits_and_converges(tmp_path: Path) -> None:
    repo = _create_python_repo(tmp_path, "polling_repo")
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")
    session = LiveSession(
        root_path=repo,
        live_limits=LiveResourceLimits(debounce_ms=80, max_batch_wait_ms=300, poll_interval_ms=120),
        force_polling=True,
        cache=cache,
        persist_history=False,
    )
    try:
        info = session.start(wait_initial_seconds=10.0)
        assert info.watcher_backend == WatcherBackend.POLLING_FALLBACK
        assert session.wait_until_idle(timeout=10.0)
        snap1, _, sid1 = session.get_latest_snapshot()
        assert snap1 is not None

        (repo / "app" / "d.py").write_text("from app.c import util\n\ndef extra() -> int:\n    return util()\n", encoding="utf-8")
        deadline = time.monotonic() + 10.0
        found_d = False
        while time.monotonic() < deadline:
            snap2, fresh2, sid2 = session.get_latest_snapshot()
            if snap2 is not None and sid2 != sid1 and fresh2 == FreshnessLevel.VERIFIED_CURRENT:
                if any(f.id == "app/d.py" for f in snap2.files):
                    found_d = True
                    break
            time.sleep(0.05)
        assert found_d
    finally:
        session.stop(timeout=4.0)


def test_same_mtime_and_same_size_edit_detected_by_reconciliation(tmp_path: Path) -> None:
    repo = _create_python_repo(tmp_path, "same_stat_repo")
    target = repo / "app" / "b.py"
    original_text = "def helper() -> int:\n    return 42\n"
    target.write_text(original_text, encoding="utf-8")
    st_orig = target.stat()

    reconciler = ReconciliationEngine(root_path=repo, limits=ScanLimits())
    r1 = reconciler.reconcile(previous_snapshot_identity=None)
    assert r1.workspace_accessible and r1.snapshot_identity is not None

    # Rewrite with EXACT same byte length and restore EXACT same mtime_ns/atime_ns
    mutated_text = "def helper() -> int:\n    return 99\n"
    assert len(mutated_text.encode("utf-8")) == len(original_text.encode("utf-8"))
    target.write_text(mutated_text, encoding="utf-8")
    os.utime(target, ns=(st_orig.st_atime_ns, st_orig.st_mtime_ns))

    r2 = reconciler.reconcile(previous_snapshot_identity=r1.snapshot_identity)
    assert r2.changed_since_previous is True
    assert r2.snapshot_identity != r1.snapshot_identity


def test_git_branch_switch_detached_head_and_worktree_freshness(tmp_path: Path) -> None:
    repo = _create_python_repo(tmp_path, "git_live_repo")
    _git(repo, "init", "-b", "main")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")

    reconciler = ReconciliationEngine(root_path=repo, limits=ScanLimits())
    r_main = reconciler.reconcile(previous_snapshot_identity=None)
    assert r_main.snapshot_identity is not None

    # Branch switch to feature branch pointing at same commit still changes git_state_fp
    _git(repo, "checkout", "-b", "feat-x")
    r_feat = reconciler.reconcile(previous_snapshot_identity=r_main.snapshot_identity)
    assert r_feat.changed_since_previous is True

    # Detached HEAD changes git_state_fp
    _git(repo, "checkout", "--detach", "HEAD")
    r_detach = reconciler.reconcile(previous_snapshot_identity=r_feat.snapshot_identity)
    assert r_detach.changed_since_previous is True

    # Git worktree support (external `.git` pointer file)
    wt_dir = tmp_path / "git_live_worktree"
    _git(repo, "worktree", "add", "-b", "wt-branch", str(wt_dir), "main")
    wt_reconciler = ReconciliationEngine(root_path=wt_dir, limits=ScanLimits())
    r_wt = wt_reconciler.reconcile(previous_snapshot_identity=None)
    assert r_wt.workspace_accessible and r_wt.snapshot_identity is not None


def test_adversarial_superseded_analysis_rejected_and_converges_to_latest_b(tmp_path: Path) -> None:
    """
    Critical concurrency race:
    1. Analysis A starts on snapshot A.
    2. While A is running, filesystem mutates to B and event arrives.
    3. Analysis A finishes -> MUST NOT be published as VERIFIED_CURRENT! Must emit analysis_superseded!
    4. Analysis B runs and publishes B as VERIFIED_CURRENT matching clean full analysis!
    """
    repo = _create_python_repo(tmp_path, "superseded_race_repo")
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")

    call_count = 0
    analysis_a_entered = threading.Event()
    allow_analysis_a_finish = threading.Event()

    def gated_runner(*args: Any, **kwargs: Any) -> AnalysisResult:
        nonlocal call_count
        call_count += 1
        current_call = call_count
        res = run_repository_analysis(*args, **kwargs)
        if current_call == 2:
            # This is Analysis A (triggered by first edit) — pause mid-flight until edit B arrives!
            analysis_a_entered.set()
            allow_analysis_a_finish.wait(timeout=5.0)
        return res

    session = LiveSession(
        root_path=repo,
        live_limits=LiveResourceLimits(debounce_ms=60, max_batch_wait_ms=200),
        cache=cache,
        persist_history=False,
        analysis_runner=gated_runner,
        start_observer=False,
    )
    sub_id, q = session.event_bus.subscribe_sync()
    try:
        session.start(wait_initial_seconds=10.0)
        assert session.wait_until_idle(timeout=10.0)

        # Mutation A: add module m_a.py
        (repo / "app" / "m_a.py").write_text("def a() -> int:\n    return 1\n", encoding="utf-8")
        session.inject_event(FilesystemEvent(kind=NormalizedEventKind.CREATED, rel_path="app/m_a.py"))

        assert analysis_a_entered.wait(timeout=5.0), "Analysis A did not start"

        # While A is in flight, mutate filesystem to B (add m_b.py) and inject event!
        (repo / "app" / "m_b.py").write_text("from app.m_a import a\n\ndef b() -> int:\n    return a()\n", encoding="utf-8")
        session.inject_event(FilesystemEvent(kind=NormalizedEventKind.CREATED, rel_path="app/m_b.py"))

        # Let Analysis A complete now — it MUST be superseded!
        allow_analysis_a_finish.set()

        assert session.wait_until_idle(timeout=10.0)
        final_snap, final_fresh, _ = session.get_latest_snapshot()
        assert final_snap is not None
        assert final_fresh == FreshnessLevel.VERIFIED_CURRENT

        info = session.get_info()
        assert info.diagnostics.total_analyses_superseded >= 1
        assert info.published_change_generation == info.latest_observed_change_generation

        # Collect events and verify analysis_superseded occurred
        events = []
        while not q.empty():
            ev = q.get_nowait()
            if ev is not None:
                events.append(ev)
        assert any(e.event_type == LiveEventType.ANALYSIS_SUPERSEDED for e in events)

        # Verify final snapshot matches clean full --no-cache analysis on B
        clean_full = run_repository_analysis(
            ScanRequest(source_type=SourceType.LOCAL, target=str(repo), analysis_mode="full", use_cache=False)
        )
        assert sorted(f.id for f in final_snap.files) == sorted(f.id for f in clean_full.files)
        assert sorted((e.source, e.target) for e in final_snap.edges) == sorted(
            (e.source, e.target) for e in clean_full.edges
        )
    finally:
        session.event_bus.unsubscribe_sync(sub_id)
        session.stop(timeout=4.0)


def test_adversarial_pause_resume_stop_race_and_overflow_recovery(tmp_path: Path) -> None:
    repo = _create_python_repo(tmp_path, "pause_overflow_repo")
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")

    session = LiveSession(
        root_path=repo,
        live_limits=LiveResourceLimits(debounce_ms=60, max_batch_wait_ms=200, max_pending_events=16),
        cache=cache,
        persist_history=False,
        start_observer=False,
    )
    try:
        session.start(wait_initial_seconds=10.0)
        assert session.wait_until_idle(timeout=10.0)

        # 1. Pause -> edit while paused -> freshness must stay STALE -> Resume -> converges!
        p_info = session.pause()
        assert p_info.state == LiveSessionState.PAUSED
        assert p_info.freshness == FreshnessLevel.STALE

        (repo / "app" / "paused_edit.py").write_text("def while_paused() -> int:\n    return 5\n", encoding="utf-8")
        # Injecting event while paused must not run analysis
        session.inject_event(FilesystemEvent(kind=NormalizedEventKind.CREATED, rel_path="app/paused_edit.py"))
        assert session.get_info().state == LiveSessionState.PAUSED

        session.resume()
        assert session.wait_until_idle(timeout=10.0)
        snap_after_resume, fresh_after_resume, _ = session.get_latest_snapshot()
        assert snap_after_resume is not None
        assert fresh_after_resume == FreshnessLevel.VERIFIED_CURRENT
        assert any(f.id == "app/paused_edit.py" for f in snap_after_resume.files)

        # 2. Queue overflow recovery -> triggers reconciliation & recovers to VERIFIED_CURRENT
        (repo / "app" / "after_overflow.py").write_text("x = 123\n", encoding="utf-8")
        for i in range(25):
            session.inject_event(FilesystemEvent(kind=NormalizedEventKind.MODIFIED, rel_path=f"app/noise_{i}.py"))
        assert session.wait_until_idle(timeout=10.0)
        ovf_info = session.get_info()
        assert ovf_info.diagnostics.overflow_count >= 1
        assert ovf_info.freshness == FreshnessLevel.VERIFIED_CURRENT
        snap_ovf, _, _ = session.get_latest_snapshot()
        assert snap_ovf is not None and any(f.id == "app/after_overflow.py" for f in snap_ovf.files)

        # 3. Concurrent stop requests are idempotent
        t1 = threading.Thread(target=session.stop)
        t2 = threading.Thread(target=session.stop)
        t1.start()
        t2.start()
        t1.join(timeout=5.0)
        t2.join(timeout=5.0)
        assert session.get_info().state == LiveSessionState.STOPPED
    finally:
        session.stop(timeout=4.0)


def test_watched_directory_disappearance_reports_degraded_honestly(tmp_path: Path) -> None:
    repo = _create_python_repo(tmp_path, "vanish_repo")
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")
    session = LiveSession(
        root_path=repo,
        live_limits=LiveResourceLimits(debounce_ms=60, max_batch_wait_ms=200),
        cache=cache,
        persist_history=False,
        start_observer=False,
    )
    try:
        session.start(wait_initial_seconds=10.0)
        assert session.wait_until_idle(timeout=10.0)

        shutil.rmtree(repo)
        session.request_reconcile(reason="check_vanished")
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            info = session.get_info()
            if info.state == LiveSessionState.DEGRADED and info.freshness == FreshnessLevel.DEGRADED:
                break
            time.sleep(0.05)

        final_info = session.get_info()
        assert final_info.state == LiveSessionState.DEGRADED
        assert final_info.freshness == FreshnessLevel.DEGRADED
        assert any(a.category == AlertCategory.WATCHER_DEGRADED for a in session.get_alerts())
    finally:
        session.stop(timeout=4.0)


def test_workspace_isolation_and_api_loopback_security_and_sse_resync(tmp_path: Path) -> None:
    repo1 = _create_python_repo(tmp_path, "iso_repo_1")
    repo2 = _create_python_repo(tmp_path, "iso_repo_2")

    with TestClient(app) as client:
        # 1. DNS rebinding Host rejection
        bad_host = client.get("/api/health", headers={"Host": "evil.attacker.com"})
        assert bad_host.status_code == 403
        assert bad_host.json()["code"] == "FORBIDDEN_HOST"

        # 2. Cross-origin CSRF Origin rejection
        bad_origin = client.post(
            "/api/live/sessions",
            json={"target": str(repo1)},
            headers={"Origin": "https://evil.example"},
        )
        assert bad_origin.status_code == 403
        assert bad_origin.json()["code"] == "FORBIDDEN_ORIGIN"

        # 3. Remote URL live watch rejected
        remote_resp = client.post(
            "/api/live/sessions",
            json={"target": "https://github.com/Cihanak1/RepoDNA"},
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        assert remote_resp.status_code == 400
        assert remote_resp.json()["detail"]["code"] == "REMOTE_WATCH_UNSUPPORTED"

        # 4. Create two isolated sessions for distinct workspaces
        r1 = client.post(
            "/api/live/sessions",
            json={"target": str(repo1), "force_polling": True, "live_limits": {"debounce_ms": 80}},
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        r2 = client.post(
            "/api/live/sessions",
            json={"target": str(repo2), "force_polling": True, "live_limits": {"debounce_ms": 80}},
            headers={"Origin": "http://localhost:5173"},
        )
        assert r1.status_code == 201 and r2.status_code == 201
        sid1 = r1.json()["session_id"]
        sid2 = r2.json()["session_id"]
        assert sid1 != sid2
        assert r1.json()["workspace_identity"] != r2.json()["workspace_identity"]

        # Concurrent duplicate create returns same session_id
        r1_dup = client.post("/api/live/sessions", json={"target": str(repo1)})
        assert r1_dup.status_code == 201
        assert r1_dup.json()["session_id"] == sid1

        # Wait until session 1 settles
        mgr = get_live_session_manager()
        s1_obj = mgr.get_session(sid1)
        assert s1_obj is not None
        assert s1_obj.wait_until_idle(timeout=10.0)

        snap_resp = client.get(f"/api/live/sessions/{sid1}/snapshot")
        assert snap_resp.status_code == 200
        assert snap_resp.json()["freshness"] == "VERIFIED_CURRENT"

        # Pause, resume, reconcile, history, alerts endpoints
        assert client.post(f"/api/live/sessions/{sid1}/pause").json()["state"] == "PAUSED"
        assert client.post(f"/api/live/sessions/{sid1}/resume").json()["state"] in ("WATCHING", "ANALYZING", "DEBOUNCING")
        assert client.post(f"/api/live/sessions/{sid1}/reconcile").status_code == 200
        assert client.get(f"/api/live/sessions/{sid1}/history").status_code == 200
        assert client.get(f"/api/live/sessions/{sid1}/alerts").status_code == 200

        # SSE replay gap -> stream_reset emitted cleanly with text/event-stream
        with client.stream(
            "GET",
            f"/api/live/sessions/{sid1}/events?last_event_id=999:1&heartbeat_seconds=1",
        ) as sse_resp:
            assert sse_resp.status_code == 200
            assert "text/event-stream" in sse_resp.headers["content-type"]
            lines = []
            for line in sse_resp.iter_lines():
                lines.append(line)
                if line.startswith("event: stream_reset"):
                    break
            assert any("event: stream_reset" in ln for ln in lines)

        # Clean stop of both sessions
        assert client.delete(f"/api/live/sessions/{sid1}").json()["state"] == "STOPPED"
        assert client.delete(f"/api/live/sessions/{sid2}").json()["state"] == "STOPPED"


def test_cross_process_mcp_live_tools_and_cli_watch_jsonl(
    tmp_path: Path, monkeypatch: Any
) -> None:
    cache_dir = tmp_path / "shared_cache"
    monkeypatch.setenv("REPODNA_CACHE_DIR", str(cache_dir))

    repo = _create_python_repo(tmp_path, "mcp_live_repo")
    unwatched_repo = _create_python_repo(tmp_path, "unwatched_repo")

    # 1. MCP on unwatched workspace MUST honestly report session_available=False and NOT start a watcher
    mcp = RepoDNAMCPServer(allowed_roots=[tmp_path])
    st_unwatched = json.loads(mcp.tool_live_status(target=str(unwatched_repo), format="json"))
    assert st_unwatched["session_available"] is False
    assert st_unwatched["is_verified_current"] is False

    # 2. Start a real live session persisted into shared SQLite WAL (simulating separate FastAPI/CLI process)
    persistence = LiveStatePersistence(state_dir=cache_dir)
    mgr = LiveSessionManager(max_concurrent_sessions=2, persistence=persistence)
    sess = mgr.create_session(
        LiveSessionCreateRequest(
            target=str(repo),
            force_polling=True,
            live_limits=LiveResourceLimits(debounce_ms=80, poll_interval_ms=120),
        ),
        wait_initial_seconds=10.0,
    )
    try:
        assert sess.wait_until_idle(timeout=10.0)

        # Fresh MCP instance reads persisted SQLite WAL state (not in-process singleton since mgr is local!)
        st_live = json.loads(mcp.tool_live_status(target=str(repo), format="json"))
        assert st_live["session_available"] is True
        assert st_live["is_verified_current"] is True
        assert st_live["last_verified_snapshot_identity"] is not None

        changes_live = json.loads(mcp.tool_live_changes(target=str(repo), format="json"))
        assert changes_live["total_returned"] >= 1

        alerts_live = json.loads(mcp.tool_live_alerts(target=str(repo), format="json"))
        assert alerts_live["session_available"] is True

        ctx_md = mcp.tool_live_context(target=str(repo), max_tokens=500, format="markdown")
        assert "VERIFIED_CURRENT" in ctx_md
        assert len(ctx_md) <= 2100
    finally:
        sess.stop(timeout=4.0)

    # After session stopped, MCP honestly reports session_available=False
    st_after = json.loads(mcp.tool_live_status(target=str(repo), format="json"))
    assert st_after["session_available"] is False

    # 3. CLI `repodna watch --format jsonl --duration 1.5` subprocess check (stdout strictly valid JSONL)
    env = os.environ.copy()
    env["REPODNA_CACHE_DIR"] = str(cache_dir)
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "repodna.cli.main",
            "watch",
            str(repo),
            "--format",
            "jsonl",
            "--polling",
            "--debounce-ms",
            "80",
            "--duration",
            "1.5",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, f"CLI watch failed: {proc.stderr}"
    stdout_lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(stdout_lines) >= 2
    for ln in stdout_lines:
        parsed = json.loads(ln)
        assert parsed["schema_version"] == "1.0"
        assert "event_type" in parsed
        assert "sequence" in parsed
    assert "[repodna watch]" in proc.stderr


def test_adversarial_stop_during_inflight_analysis_and_manual_job_isolation(tmp_path: Path) -> None:
    """
    Verify two critical concurrency invariants:
    1. Stopping a live session while its analysis is in flight rejects post-stop publication and exits cleanly.
    2. Stopping a live session NEVER cancels or interferes with a concurrent manual `/api/jobs` scan on the same repo.
    """
    repo = _create_python_repo(tmp_path, "stop_race_repo")
    cache = PersistentPerformanceCache(cache_dir=tmp_path / "cache")

    entered = threading.Event()
    allow_exit = threading.Event()
    calls = 0

    def slow_runner(*args: Any, **kwargs: Any) -> AnalysisResult:
        nonlocal calls
        calls += 1
        res = run_repository_analysis(*args, **kwargs)
        if calls == 2:
            entered.set()
            allow_exit.wait(timeout=3.0)
        return res

    session = LiveSession(
        root_path=repo,
        live_limits=LiveResourceLimits(debounce_ms=50, max_batch_wait_ms=200),
        cache=cache,
        persist_history=False,
        analysis_runner=slow_runner,
        start_observer=False,
    )
    session.start(wait_initial_seconds=10.0)
    assert session.wait_until_idle(timeout=10.0)
    _, _, sid_initial = session.get_latest_snapshot()

    # Trigger second analysis and race stop() against completion
    (repo / "app" / "race.py").write_text("x = 1\n", encoding="utf-8")
    session.inject_event(FilesystemEvent(kind=NormalizedEventKind.CREATED, rel_path="app/race.py"))
    assert entered.wait(timeout=5.0)

    stop_thread = threading.Thread(target=session.stop)
    stop_thread.start()
    time.sleep(0.05)
    allow_exit.set()
    stop_thread.join(timeout=5.0)

    info_after = session.get_info()
    assert info_after.state == LiveSessionState.STOPPED
    # Post-stop result MUST NOT have overwritten initial snapshot identity!
    assert info_after.last_verified_snapshot_identity == sid_initial

    # Now verify manual /api/jobs scan completes unaffected even when a live session on same repo is stopped
    with TestClient(app) as client:
        live_r = client.post(
            "/api/live/sessions",
            json={"target": str(repo), "force_polling": True, "live_limits": {"debounce_ms": 80}},
        )
        assert live_r.status_code == 201
        live_sid = live_r.json()["session_id"]

        job_r = client.post(
            "/api/jobs",
            json={"source_type": "local", "target": str(repo), "analysis_mode": "auto"},
        )
        assert job_r.status_code == 202
        job_id = job_r.json()["job_id"]

        # Immediately stop live session while manual job may be running
        del_r = client.delete(f"/api/live/sessions/{live_sid}")
        assert del_r.status_code == 200 and del_r.json()["state"] == "STOPPED"

        # Manual job MUST still reach COMPLETED (never cancelled by live stop!)
        deadline = time.monotonic() + 10.0
        final_status = ""
        while time.monotonic() < deadline:
            st_r = client.get(f"/api/jobs/{job_id}")
            final_status = st_r.json()["status"]
            if final_status in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.05)
        assert final_status == "completed"
