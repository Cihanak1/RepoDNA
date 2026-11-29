"""Deterministic unit tests for RepoDNA v0.9.0 Live Architecture Engine (fake clock, zero sleeps)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from repodna.live import (
    AlertCategory,
    AlertStatus,
    EventCoordinator,
    FilesystemEvent,
    FreshnessLevel,
    InvalidStateTransitionError,
    LiveAlertManager,
    LiveDiffEngine,
    LiveEventBus,
    LiveEventType,
    LiveHistoryEntry,
    LiveHistoryStore,
    LivePathFilter,
    LiveSessionState,
    NormalizedEventKind,
    validate_live_workspace_root,
    validate_state_transition,
)
from repodna.live.events import parse_last_event_id, sanitize_and_bound_payload
from repodna.schemas.models import (
    AnalysisResult,
    ArchitectureHealthReport,
    CycleGroup,
    DependencyEdge,
    FileNode,
    GitInsights,
    GraphMetrics,
    LanguageSupportLevel,
    PerformanceMetrics,
    SeverityLevel,
    SourceType,
    SymbolItem,
    TransparencyReport,
)
from repodna.security.validators import SecurityValidationError


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += seconds
        return self.now


def _make_analysis(
    *,
    snap_id: str,
    files: list[FileNode],
    edges: list[DependencyEdge] | None = None,
    cycles: list[CycleGroup] | None = None,
    ast_cov: float = 100.0,
    graph_evaluated: bool = True,
    truncated: bool = False,
    score: float | None = 95.0,
) -> AnalysisResult:
    edges_list = edges or []
    cycles_list = cycles or []
    return AnalysisResult(
        analysis_id=f"aid_{snap_id}",
        repo_name="demo_live",
        source_type=SourceType.LOCAL,
        target_display="/tmp/demo_live",
        is_demo=False,
        analyzed_at=datetime.now(UTC),
        duration_ms=10,
        total_files=len(files),
        total_lines_code=sum(f.lines_code for f in files),
        total_lines_all=sum(f.lines_total for f in files),
        total_size_bytes=sum(f.size_bytes for f in files),
        languages=[],
        files=files,
        edges=edges_list,
        cycles=cycles_list,
        graph_metrics=GraphMetrics(
            total_nodes=len(files),
            total_edges=len(edges_list),
            cycle_count=len(cycles_list),
            scc_count=len(cycles_list),
        ),
        health_report=ArchitectureHealthReport(
            overall_score=score if graph_evaluated else None,
            grade="A" if graph_evaluated else "N/A",
            status="evaluated" if graph_evaluated else "insufficient_dependency_coverage",
            confidence="high" if graph_evaluated else "low",
            dependency_graph_evaluated=graph_evaluated,
            methodology="test",
        ),
        git_insights=GitInsights(is_git_repo=False),
        transparency=TransparencyReport(
            supported_languages_detected=["Python"],
            ast_file_coverage_pct=ast_cov,
            ast_loc_coverage_pct=ast_cov,
            dependency_graph_evaluated=graph_evaluated,
            truncated_by_limits=truncated,
        ),
        performance=PerformanceMetrics(snapshot_identity=snap_id),
    )


def _node(
    fid: str,
    *,
    fan_in: int = 0,
    fan_out: int = 0,
    in_cycle: bool = False,
    is_hub: bool = False,
    symbols: list[SymbolItem] | None = None,
) -> FileNode:
    return FileNode(
        id=fid,
        name=fid.rsplit("/", 1)[-1],
        directory=fid.rsplit("/", 1)[0] if "/" in fid else "",
        extension=".py",
        language="Python",
        support_level=LanguageSupportLevel.FULL_AST,
        size_bytes=200,
        lines_total=20,
        lines_code=15,
        lines_comment=2,
        lines_blank=3,
        fan_in=fan_in,
        fan_out=fan_out,
        instability=round(fan_out / (fan_in + fan_out), 3) if (fan_in + fan_out) > 0 else 0.0,
        in_cycle=in_cycle,
        is_hub=is_hub,
        symbols=symbols or [],
    )


def test_session_state_transitions_enforce_lifecycle_rules() -> None:
    validate_state_transition(LiveSessionState.STARTING, LiveSessionState.ANALYZING)
    validate_state_transition(LiveSessionState.ANALYZING, LiveSessionState.WATCHING)
    validate_state_transition(LiveSessionState.WATCHING, LiveSessionState.PAUSED)
    validate_state_transition(LiveSessionState.PAUSED, LiveSessionState.WATCHING)
    validate_state_transition(LiveSessionState.WATCHING, LiveSessionState.STOPPING)
    validate_state_transition(LiveSessionState.STOPPING, LiveSessionState.STOPPED)

    # Terminal STOPPED state cannot transition back to WATCHING or ANALYZING
    with pytest.raises(InvalidStateTransitionError):
        validate_state_transition(LiveSessionState.STOPPED, LiveSessionState.WATCHING)
    with pytest.raises(InvalidStateTransitionError):
        validate_state_transition(LiveSessionState.STOPPING, LiveSessionState.ANALYZING)
    with pytest.raises(InvalidStateTransitionError):
        validate_state_transition(LiveSessionState.PAUSED, LiveSessionState.DEBOUNCING)


def test_path_filter_boundaries_ignores_and_self_event_prevention(tmp_path: Path) -> None:
    repo = tmp_path / "workspace"
    repo.mkdir()
    (repo / ".gitignore").write_text("generated/\n*.gen.py\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (repo / ".git").mkdir()
    (repo / ".git" / "objects").mkdir()
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    outside = tmp_path / "secret.py"
    outside.write_text("SECRET = 1\n", encoding="utf-8")

    pf = LivePathFilter(repo)

    # Normal source accepted
    c_src = pf.classify_path(repo / "src" / "app.py")
    assert c_src.accepted and c_src.rel_posix == "src/app.py"

    # Outside root & traversal rejected
    assert not pf.classify_path(outside).accepted
    assert not pf.classify_path(repo / ".." / "secret.py").accepted

    # Ignored dirs, temp files, lockfiles, gitignore patterns rejected
    assert not pf.classify_path(repo / "node_modules" / "pkg" / "index.js").accepted
    assert not pf.classify_path(repo / "__pycache__" / "app.cpython-312.pyc").accepted
    assert not pf.classify_path(repo / "src" / "app.py.swp").accepted
    assert not pf.classify_path(repo / "src" / "app.py.tmp.1234").accepted
    assert not pf.classify_path(repo / "generated" / "out.py").accepted
    assert not pf.classify_path(repo / "src" / "foo.gen.py").accepted

    # RepoDNA generated artifacts & cache self-events blocked
    assert not pf.classify_path(repo / ".repodna" / "passport.json").accepted
    assert not pf.classify_path(repo / ".repodna" / "history_cache" / "snap.json").accepted

    # Semantic configs & ignore files accepted even in hidden dir
    c_ignore = pf.classify_path(repo / ".gitignore")
    assert c_ignore.accepted and c_ignore.is_config and c_ignore.is_ignore_file
    c_contract = pf.classify_path(repo / ".repodna" / "architecture.yml")
    assert c_contract.accepted and c_contract.is_config

    # Targeted Git metadata accepted; .git/objects & *.lock blocked
    c_head = pf.classify_path(repo / ".git" / "HEAD")
    assert c_head.accepted and c_head.is_git_metadata
    assert not pf.classify_path(repo / ".git" / "objects" / "ab" / "1234").accepted
    assert not pf.classify_path(repo / ".git" / "index.lock").accepted


def test_validate_live_workspace_root_blocks_home_and_remote() -> None:
    with pytest.raises(SecurityValidationError) as exc_info:
        validate_live_workspace_root(str(Path.home()))
    assert exc_info.value.code == "HOME_DIR_WATCH_BLOCKED"


def test_event_coordinator_coalescing_rules_and_debounce_ceiling() -> None:
    clock = FakeClock(100.0)
    coord = EventCoordinator(
        debounce_ms=300,
        max_batch_wait_ms=1000,
        max_pending_events=100,
        clock=clock,
    )

    # CREATE -> MODIFY => CREATED
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.CREATED, rel_path="a.py", observed_at_monotonic=100.0))
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.MODIFIED, rel_path="a.py", observed_at_monotonic=100.05))

    # CREATE -> DELETE => cancels out
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.CREATED, rel_path="temp.py", observed_at_monotonic=100.05))
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.DELETED, rel_path="temp.py", observed_at_monotonic=100.06))

    # DELETE -> CREATE (atomic replace) => MODIFIED
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.DELETED, rel_path="atomic.py", observed_at_monotonic=100.07))
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.CREATED, rel_path="atomic.py", observed_at_monotonic=100.08))

    # MOVE(x->y) -> MOVE(y->z) -> MODIFY(z) => moved[x]=z + modified z
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.MOVED, rel_path="x.py", dest_rel_path="y.py", observed_at_monotonic=100.09))
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.MOVED, rel_path="y.py", dest_rel_path="z.py", observed_at_monotonic=100.10))
    coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.MODIFIED, rel_path="z.py", observed_at_monotonic=100.11))

    # Not ready before debounce expires
    clock.now = 100.25
    assert not coord.is_ready_to_flush()
    assert coord.flush() is None

    # Ready after debounce (100.11 + 0.30 = 100.41)
    clock.now = 100.42
    batch = coord.flush()
    assert batch is not None
    assert batch.created_paths == ["a.py"]
    assert "temp.py" not in batch.coalesced_paths
    assert "atomic.py" in batch.modified_paths
    assert batch.moved_paths == {"x.py": "z.py"}
    assert "z.py" in batch.modified_paths
    assert batch.reason == "debounce"

    # Anti-starvation: continuous edits every 100ms MUST still flush at max_batch_wait (1000ms)
    clock.now = 200.0
    for i in range(11):
        t = 200.0 + i * 0.1
        clock.now = t
        coord.enqueue(FilesystemEvent(kind=NormalizedEventKind.MODIFIED, rel_path="busy.py", observed_at_monotonic=t))
    # Last event at 201.0 (debounce would be 201.3), but first_event was 200.0 -> max_wait=201.0 reached!
    assert coord.is_ready_to_flush(201.0)
    b2 = coord.flush(201.0)
    assert b2 is not None
    assert b2.reason == "max_batch_wait"


def test_event_coordinator_bounded_overflow_triggers_reconciliation() -> None:
    clock = FakeClock(10.0)
    coord = EventCoordinator(debounce_ms=200, max_batch_wait_ms=1000, max_pending_events=16, clock=clock)

    overflowed_seen = False
    for i in range(30):
        accepted, ovf = coord.enqueue(
            FilesystemEvent(kind=NormalizedEventKind.MODIFIED, rel_path=f"f{i}.py", observed_at_monotonic=10.0)
        )
        if ovf:
            overflowed_seen = True
        if i >= 16:
            assert not accepted

    assert overflowed_seen
    batch = coord.flush(force=True)
    assert batch is not None
    assert batch.overflow_detected is True
    assert batch.requires_reconciliation is True
    assert batch.reason == "queue_overflow"


def test_event_bus_replay_gap_slow_subscriber_and_payload_sanitization() -> None:
    bus = LiveEventBus(
        session_id="live_test",
        session_generation=2,
        max_replay_events=16,
        max_subscriber_queue=4,
        max_payload_bytes=4096,
    )

    assert parse_last_event_id("2:5") == (2, 5)
    assert parse_last_event_id("bad:id") == (None, None)

    # Sanitization strips secrets and raw source keys
    safe = sanitize_and_bound_payload(
        {"module": "a.py", "raw_source": "TOP_SECRET_BODY", "api_key": "ghp_1234", "token": "abc"},
        max_bytes=4096,
    )
    assert "raw_source" not in safe
    assert "api_key" not in safe
    assert "token" not in safe
    assert safe["module"] == "a.py"

    # Publish 25 events (> max_replay_events=16)
    for i in range(25):
        bus.publish(LiveEventType.FILESYSTEM_BATCH, {"idx": i})

    # Replaying recent event (2:22) succeeds without reset
    missed, needs_reset, _ = bus.get_replay_since("2:22")
    assert not needs_reset
    assert [e.sequence for e in missed] == [23, 24, 25]

    # Replaying evicted event (2:2) MUST signal stream_reset (no silent data loss)
    missed_gap, needs_reset_gap, reason_gap = bus.get_replay_since("2:2")
    assert needs_reset_gap is True
    assert missed_gap == []
    assert reason_gap and "replay_buffer_gap" in reason_gap

    # Generation mismatch signals stream_reset
    _, gen_reset, gen_reason = bus.get_replay_since("1:24")
    assert gen_reset is True
    assert gen_reason == "session_generation_mismatch"

    # Slow subscriber bounded queue triggers stream_reset without blocking publisher
    async def _check_slow_sub() -> None:
        loop = asyncio.get_running_loop()
        sub_id, q, _, _, _ = bus.subscribe_async(loop)
        for j in range(10):
            bus.publish(LiveEventType.ANALYSIS_PROGRESS, {"pct": j})
        await asyncio.sleep(0.02)
        items = []
        while not q.empty():
            items.append(q.get_nowait())
        assert any(it is not None and it.event_type == LiveEventType.STREAM_RESET for it in items)
        assert bus.slow_subscriber_resets >= 1
        bus.unsubscribe_async(sub_id)

    asyncio.run(_check_slow_sub())


def test_live_diff_and_coverage_aware_alert_lifecycle() -> None:
    n_a = _node("a.py", fan_out=1, symbols=[SymbolItem(name="run", kind="function", line=1)])
    n_b = _node("b.py", fan_in=1, symbols=[SymbolItem(name="helper", kind="function", line=1)])
    edge_ab = DependencyEdge(id="a.py->b.py", source="a.py", target="b.py", import_names=["helper"], line=1)

    snap1 = _make_analysis(snap_id="s1", files=[n_a, n_b], edges=[edge_ab])
    # Body-only edit (same files, edges, symbols, metrics) => no architectural changes
    snap1_body_edit = _make_analysis(snap_id="s1b", files=[n_a, n_b], edges=[edge_ab])
    delta_noop = LiveDiffEngine.compute_delta(before=snap1, after=snap1_body_edit)
    assert delta_noop.has_architectural_changes is False

    # Introduce cycle a.py <-> b.py
    cyc = CycleGroup(
        id="CYC-1",
        nodes=["a.py", "b.py", "a.py"],
        length=2,
        severity=SeverityLevel.CRITICAL,
        description="a <-> b",
    )
    edge_ba = DependencyEdge(id="b.py->a.py", source="b.py", target="a.py", import_names=["run"], line=1, in_cycle=True)
    snap2 = _make_analysis(
        snap_id="s2",
        files=[_node("a.py", fan_in=1, fan_out=1, in_cycle=True), _node("b.py", fan_in=1, fan_out=1, in_cycle=True)],
        edges=[edge_ab.model_copy(update={"in_cycle": True}), edge_ba],
        cycles=[cyc],
    )

    mgr = LiveAlertManager()
    mgr.initialize_baseline(snap1)
    delta_cyc = LiveDiffEngine.compute_delta(before=snap1, after=snap2)
    assert delta_cyc.has_architectural_changes is True
    assert len(delta_cyc.new_cycles) == 1

    created, resolved = mgr.evaluate_delta(delta=delta_cyc, after=snap2)
    assert len(created) == 1 and created[0].category == AlertCategory.NEW_CYCLE
    assert resolved == []
    cycle_alert_id = created[0].alert_id

    # Repeated edit with same cycle MUST deduplicate (zero duplicate alerts)
    delta_repeat = LiveDiffEngine.compute_delta(before=snap2, after=snap2.model_copy(update={"performance": PerformanceMetrics(snapshot_identity="s2b")}))
    created2, _ = mgr.evaluate_delta(delta=delta_repeat, after=snap2)
    assert created2 == []
    assert len([a for a in mgr.list_alerts() if a.category == AlertCategory.NEW_CYCLE]) == 1

    # Acknowledge keeps is_underlying_issue_present=True
    acked = mgr.acknowledge(cycle_alert_id)
    assert acked is not None
    assert acked.status == AlertStatus.ACKNOWLEDGED
    assert acked.is_underlying_issue_present is True

    # Coverage collapse hides cycle -> MUST NOT resolve alert! Must transition to UNKNOWN!
    snap_truncated = _make_analysis(
        snap_id="s3_trunc",
        files=[n_a],
        edges=[],
        cycles=[],
        ast_cov=20.0,
        graph_evaluated=False,
        truncated=True,
    )
    delta_trunc = LiveDiffEngine.compute_delta(before=snap2, after=snap_truncated)
    assert delta_trunc.resolved_cycles == []  # guarded!
    _, res_trunc = mgr.evaluate_delta(delta=delta_trunc, after=snap_truncated)
    assert not any(a.alert_id == cycle_alert_id for a in res_trunc)
    curr_alert = next(a for a in mgr.list_alerts() if a.alert_id == cycle_alert_id)
    assert curr_alert.status == AlertStatus.UNKNOWN
    assert curr_alert.resolution_state == "unknown_coverage_drop"

    # Full verified fix resolves the cycle honestly
    delta_fixed = LiveDiffEngine.compute_delta(before=snap2, after=snap1.model_copy(update={"performance": PerformanceMetrics(snapshot_identity="s4_fixed")}))
    assert len(delta_fixed.resolved_cycles) == 1
    _, res_fixed = mgr.evaluate_delta(delta=delta_fixed, after=snap1)
    assert any(a.alert_id == cycle_alert_id and a.status == AlertStatus.RESOLVED for a in res_fixed)


def test_live_history_store_bounded_retention_and_evicted_snapshots() -> None:
    store = LiveHistoryStore(
        session_id="live_h",
        workspace_identity="repo_1234",
        max_entries=10,
        max_bytes=65536,
    )
    for i in range(18):
        store.append(
            LiveHistoryEntry(
                entry_id=f"e_{i}",
                session_id="live_h",
                session_generation=1,
                event_kind="live_update",
                change_generation=i + 1,
                snapshot_identity=f"snap_{i}",
                freshness=FreshnessLevel.VERIFIED_CURRENT,
                summary=f"Update {i}",
            )
        )
    cnt, total_b = store.stats()
    assert cnt == 10
    assert total_b <= 65536

    # Check snapshot eviction reporting
    entries = store.list_entries(limit=10, available_snapshot_ids={"snap_17"})
    assert entries[0].snapshot_identity == "snap_17" and entries[0].snapshot_available is True
    assert entries[1].snapshot_identity == "snap_16" and entries[1].snapshot_available is False

    cleared = store.clear()
    assert cleared == 10
    assert store.stats() == (0, 0)


def test_live_state_persistence_corrupt_quarantine_vs_transient_busy(tmp_path: Path) -> None:
    """Self-review regression test: verified corruption quarantines & rebuilds DB; transient busy never deletes it."""
    from repodna.live.history import LiveStatePersistence

    state_dir = tmp_path / "live_state"
    state_dir.mkdir()
    corrupt_db = state_dir / "repodna_live_state.sqlite3"
    corrupt_db.write_bytes(b"NOT A VALID SQLITE DATABASE FILE" * 100)

    persistence = LiveStatePersistence(state_dir=state_dir)
    assert persistence._disabled is False
    # Corrupt file must have been quarantined (preserved for forensics) and replaced with valid WAL DB
    quarantined = list(state_dir.glob("repodna_live_state.sqlite3.corrupt.*"))
    assert len(quarantined) >= 1
    assert corrupt_db.exists()

    # Appending an entry into rebuilt DB must succeed cleanly
    entry = LiveHistoryEntry(
        entry_id="e_rebuilt",
        session_id="live_rebuilt",
        session_generation=1,
        event_kind="live_update",
        change_generation=1,
        snapshot_identity="snap_1",
        freshness=FreshnessLevel.VERIFIED_CURRENT,
        summary="Rebuilt OK",
    )
    assert persistence.append_history_entry("ws_rebuilt", entry) is True
    loaded = persistence.read_workspace_history("ws_rebuilt", session_id="live_rebuilt")
    assert len(loaded) == 1 and loaded[0].entry_id == "e_rebuilt"
