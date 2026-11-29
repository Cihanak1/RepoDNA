"""Live Architecture Guardian Alert Manager: deduplicated, coverage-aware alert lifecycle."""

from __future__ import annotations

import hashlib
import threading
from datetime import UTC, datetime

from repodna.diff.engine import _canonicalize_cycle
from repodna.live.models import (
    AlertCategory,
    AlertStatus,
    LiveAlert,
    LiveArchitectureDelta,
)
from repodna.schemas.models import AnalysisResult, SeverityLevel

_GRAPH_DEPENDENT_CATEGORIES = frozenset(
    {
        AlertCategory.NEW_CYCLE,
        AlertCategory.CONTRACT_REGRESSION,
        AlertCategory.COUPLING_INCREASE,
    }
)


def _stable_alert_id(category: AlertCategory, subject_key: str) -> str:
    digest = hashlib.sha256(f"{category.value}|{subject_key}".encode()).hexdigest()[:16]
    return f"alert_{digest}"


class LiveAlertManager:
    """
    Tracks deduplicated architectural and operational alerts for a single live session.

    Guarantees:
    - Stable deterministic alert IDs prevent notification floods on repeated file saves.
    - Lifecycle: ACTIVE -> ACKNOWLEDGED / RESOLVED / UNKNOWN.
    - Acknowledging an alert NEVER pretends the architectural issue was resolved
      (`is_underlying_issue_present` stays True until genuinely resolved).
    - Coverage-aware resolution: when AST coverage drops or scan is truncated, active
      graph-dependent alerts are NEVER auto-resolved; missing observations transition
      to `AlertStatus.UNKNOWN` with `resolution_state="unknown_coverage_drop"`.
    """

    def __init__(self, max_alerts: int = 200) -> None:
        self._lock = threading.Lock()
        self._max_alerts = max(20, int(max_alerts))
        self._alerts: dict[str, LiveAlert] = {}
        self._baseline_cycle_keys: set[tuple[str, ...]] = set()
        self._baseline_contract_keys: set[tuple[str, str, str]] = set()
        self._baseline_initialized = False

    def initialize_baseline(
        self,
        analysis: AnalysisResult,
        contract_keys: set[tuple[str, str, str]] | None = None,
    ) -> None:
        """Record pre-existing cycles/violations at session start so they aren't falsely flagged as newly introduced."""
        with self._lock:
            self._baseline_cycle_keys = {_canonicalize_cycle(c.nodes) for c in analysis.cycles}
            self._baseline_contract_keys = set(contract_keys or set())
            self._baseline_initialized = True

    def evaluate_delta(
        self,
        *,
        delta: LiveArchitectureDelta,
        after: AnalysisResult,
    ) -> tuple[list[LiveAlert], list[LiveAlert]]:
        """
        Update alert states from a verified `LiveArchitectureDelta` and `AnalysisResult`.

        Returns `(newly_created_or_reopened_alerts, newly_resolved_alerts)`.
        """
        now = datetime.now(UTC)
        created_or_reopened: list[LiveAlert] = []
        newly_resolved: list[LiveAlert] = []

        coverage_trustworthy = (
            delta.completeness == "complete"
            and after.health_report.dependency_graph_evaluated
            and not delta.coverage_regressed
        )

        # Build currently observed architectural issue keys from the verified snapshot & delta
        observed_now: dict[str, tuple[AlertCategory, SeverityLevel, str, str, list[str], list[str], str]] = {}

        # 1. Circular dependencies (only newly introduced relative to session baseline or delta)
        current_cycle_map = {_canonicalize_cycle(c.nodes): c for c in after.cycles}
        for ckey, cycle in sorted(current_cycle_map.items()):
            # Alert if this cycle is new in this delta OR already tracked as an active NEW_CYCLE alert
            aid_cand = _stable_alert_id(AlertCategory.NEW_CYCLE, "->".join(ckey))
            is_new_vs_baseline = self._baseline_initialized and ckey not in self._baseline_cycle_keys
            is_new_in_delta = any(_canonicalize_cycle(nc.nodes) == ckey for nc in delta.new_cycles)
            already_tracked = aid_cand in self._alerts and self._alerts[aid_cand].status != AlertStatus.RESOLVED
            if is_new_in_delta or is_new_vs_baseline or already_tracked:
                nodes_clean = list(ckey)
                observed_now[aid_cand] = (
                    AlertCategory.NEW_CYCLE,
                    SeverityLevel.CRITICAL,
                    f"New circular dependency ({cycle.length} hops)",
                    f"Circular dependency detected across {' -> '.join(cycle.nodes)}.",
                    nodes_clean,
                    [f"cycle:{cycle.id}", *(f"module:{n}" for n in nodes_clean[:6])],
                    after.health_report.confidence,
                )

        # 2. Contract regressions
        for cv in delta.new_contract_violations:
            ckey_str = f"{cv.rule_id}|{cv.source_file}|{cv.target_file}"
            aid = _stable_alert_id(AlertCategory.CONTRACT_REGRESSION, ckey_str)
            sev = (
                SeverityLevel.CRITICAL
                if cv.severity.lower() in ("error", "critical")
                else SeverityLevel.WARNING
            )
            observed_now[aid] = (
                AlertCategory.CONTRACT_REGRESSION,
                sev,
                f"Architecture contract regression ({cv.rule_id})",
                cv.message,
                [cv.source_file, cv.target_file],
                [f"contract:{cv.rule_id}", f"edge:{cv.source_file}->{cv.target_file}:{cv.line}"],
                after.health_report.confidence,
            )

        # Retain active contract alerts that were NOT resolved in this delta
        resolved_contract_ids = {
            _stable_alert_id(
                AlertCategory.CONTRACT_REGRESSION,
                f"{rv.rule_id}|{rv.source_file}|{rv.target_file}",
            )
            for rv in delta.resolved_contract_violations
        }

        # 3. Coupling increase / new high-coupling hotspots
        for cd in delta.coupling_deltas:
            if cd.is_new_hotspot or cd.fan_out_delta >= 3 or (cd.fan_out_after >= 8 and cd.fan_out_delta > 0):
                aid = _stable_alert_id(AlertCategory.COUPLING_INCREASE, cd.file_id)
                observed_now[aid] = (
                    AlertCategory.COUPLING_INCREASE,
                    SeverityLevel.WARNING,
                    f"Coupling increase in {cd.file_id}",
                    (
                        f"Module '{cd.file_id}' coupling increased: fan-out {cd.fan_out_before} -> {cd.fan_out_after}, "
                        f"fan-in {cd.fan_in_before} -> {cd.fan_in_after}, instability {cd.instability_before:.2f} -> {cd.instability_after:.2f}."
                    ),
                    [cd.file_id],
                    [f"module:{cd.file_id}"],
                    after.health_report.confidence,
                )

        # 4. Coverage regression
        if delta.coverage_regressed or after.transparency.truncated_by_limits:
            aid = _stable_alert_id(AlertCategory.COVERAGE_REGRESSION, "workspace_ast_coverage")
            reason = (
                after.transparency.truncation_reason
                if after.transparency.truncated_by_limits and after.transparency.truncation_reason
                else (
                    f"AST LOC coverage dropped from {delta.ast_coverage_before_pct:.1f}% "
                    f"to {delta.ast_coverage_after_pct:.1f}%."
                )
            )
            observed_now[aid] = (
                AlertCategory.COVERAGE_REGRESSION,
                SeverityLevel.WARNING,
                "Analysis coverage regression",
                reason,
                [],
                [f"snapshot:{delta.after_snapshot_identity}"],
                "high",
            )

        # 5. Resolver failure (unresolved internal imports spike)
        if after.transparency.unresolved_internal_imports_count > 0:
            files_with_unres = [
                f.id
                for f in after.files
                if any(u.reason != "dynamic_import" for u in f.unresolved_imports)
            ]
            if files_with_unres and (
                delta.has_architectural_changes
                or any(
                    a.category == AlertCategory.RESOLVER_FAILURE and a.status != AlertStatus.RESOLVED
                    for a in self._alerts.values()
                )
            ):
                aid = _stable_alert_id(AlertCategory.RESOLVER_FAILURE, "unresolved_internal_imports")
                observed_now[aid] = (
                    AlertCategory.RESOLVER_FAILURE,
                    SeverityLevel.INFO,
                    f"Unresolved internal imports ({after.transparency.unresolved_internal_imports_count})",
                    (
                        f"{after.transparency.unresolved_internal_imports_count} internal import reference(s) "
                        f"could not be statically resolved across {len(files_with_unres)} file(s)."
                    ),
                    files_with_unres[:10],
                    [f"module:{fid}" for fid in files_with_unres[:5]],
                    "medium",
                )

        with self._lock:
            # Upsert observed alerts (deduplicated by stable alert_id)
            for aid, (cat, sev, title, expl, modules, ev_refs, conf) in observed_now.items():
                existing = self._alerts.get(aid)
                if existing is None:
                    alert = LiveAlert(
                        alert_id=aid,
                        category=cat,
                        severity=sev,
                        confidence=conf,
                        title=title,
                        explanation=expl,
                        affected_modules=modules,
                        before_snapshot_identity=delta.before_snapshot_identity,
                        after_snapshot_identity=delta.after_snapshot_identity,
                        evidence_refs=ev_refs,
                        first_observed_at=now,
                        last_observed_at=now,
                        status=AlertStatus.ACTIVE,
                        resolution_state="unresolved",
                        is_underlying_issue_present=True,
                        occurrence_count=1,
                    )
                    self._alerts[aid] = alert
                    created_or_reopened.append(alert.model_copy())
                else:
                    was_resolved = existing.status == AlertStatus.RESOLVED
                    new_status = AlertStatus.ACTIVE if was_resolved else (
                        AlertStatus.ACKNOWLEDGED
                        if existing.status == AlertStatus.ACKNOWLEDGED
                        else AlertStatus.ACTIVE
                    )
                    updated = existing.model_copy(
                        update={
                            "severity": sev,
                            "confidence": conf,
                            "title": title,
                            "explanation": expl,
                            "affected_modules": modules,
                            "after_snapshot_identity": delta.after_snapshot_identity,
                            "evidence_refs": ev_refs,
                            "last_observed_at": now,
                            "resolved_at": None,
                            "status": new_status,
                            "resolution_state": "unresolved",
                            "is_underlying_issue_present": True,
                            "occurrence_count": existing.occurrence_count + 1,
                        }
                    )
                    self._alerts[aid] = updated
                    if was_resolved:
                        created_or_reopened.append(updated.model_copy())

            # Check resolution of previously active/acknowledged architectural alerts
            for aid, existing in list(self._alerts.items()):
                if existing.status == AlertStatus.RESOLVED:
                    continue
                if existing.category in (AlertCategory.STALE_ANALYSIS, AlertCategory.WATCHER_DEGRADED):
                    # Operational alerts are managed explicitly via set_operational_alert / clear_operational_alert
                    continue
                if aid in observed_now:
                    continue

                if existing.category == AlertCategory.CONTRACT_REGRESSION:
                    if aid not in resolved_contract_ids and coverage_trustworthy:
                        # Still present if not explicitly resolved in contract diff
                        continue

                if existing.category == AlertCategory.COUPLING_INCREASE:
                    # Only resolve if module is no longer a hub AND fan_out < 8
                    af_map = {f.id: f for f in after.files}
                    target_fid = existing.affected_modules[0] if existing.affected_modules else None
                    if target_fid and target_fid in af_map:
                        fnode = af_map[target_fid]
                        if fnode.is_hub or fnode.fan_out >= 8:
                            continue

                if existing.category in _GRAPH_DEPENDENT_CATEGORIES and not coverage_trustworthy:
                    # NEVER mark a graph alert resolved when coverage dropped or scan truncated!
                    self._alerts[aid] = existing.model_copy(
                        update={
                            "status": AlertStatus.UNKNOWN,
                            "resolution_state": "unknown_coverage_drop",
                            "after_snapshot_identity": delta.after_snapshot_identity,
                            "last_observed_at": now,
                        }
                    )
                    continue

                resolved_alert = existing.model_copy(
                    update={
                        "status": AlertStatus.RESOLVED,
                        "resolution_state": "resolved",
                        "is_underlying_issue_present": False,
                        "resolved_at": now,
                        "after_snapshot_identity": delta.after_snapshot_identity,
                        "last_observed_at": now,
                    }
                )
                self._alerts[aid] = resolved_alert
                newly_resolved.append(resolved_alert.model_copy())

            self._enforce_bound_locked()

        return created_or_reopened, newly_resolved

    def set_operational_alert(
        self,
        *,
        category: AlertCategory,
        subject_key: str,
        severity: SeverityLevel,
        title: str,
        explanation: str,
        snapshot_identity: str | None = None,
    ) -> LiveAlert | None:
        """Create or update an operational alert (WATCHER_DEGRADED, STALE_ANALYSIS). Returns alert only if newly created/reopened."""
        aid = _stable_alert_id(category, subject_key)
        now = datetime.now(UTC)
        with self._lock:
            existing = self._alerts.get(aid)
            if existing is None:
                alert = LiveAlert(
                    alert_id=aid,
                    category=category,
                    severity=severity,
                    confidence="high",
                    title=title,
                    explanation=explanation,
                    after_snapshot_identity=snapshot_identity,
                    first_observed_at=now,
                    last_observed_at=now,
                    status=AlertStatus.ACTIVE,
                    resolution_state="unresolved",
                    is_underlying_issue_present=True,
                )
                self._alerts[aid] = alert
                self._enforce_bound_locked()
                return alert.model_copy()

            was_resolved = existing.status == AlertStatus.RESOLVED
            next_status = AlertStatus.ACTIVE if was_resolved else existing.status
            updated = existing.model_copy(
                update={
                    "severity": severity,
                    "title": title,
                    "explanation": explanation,
                    "after_snapshot_identity": snapshot_identity,
                    "last_observed_at": now,
                    "resolved_at": None,
                    "status": next_status,
                    "resolution_state": "unresolved",
                    "is_underlying_issue_present": True,
                    "occurrence_count": existing.occurrence_count + 1,
                }
            )
            self._alerts[aid] = updated
            return updated.model_copy() if was_resolved else None

    def clear_operational_alert(
        self,
        *,
        category: AlertCategory,
        subject_key: str,
        snapshot_identity: str | None = None,
    ) -> LiveAlert | None:
        """Resolve an active operational alert when health recovers."""
        aid = _stable_alert_id(category, subject_key)
        now = datetime.now(UTC)
        with self._lock:
            existing = self._alerts.get(aid)
            if existing is None or existing.status == AlertStatus.RESOLVED:
                return None
            resolved = existing.model_copy(
                update={
                    "status": AlertStatus.RESOLVED,
                    "resolution_state": "resolved",
                    "is_underlying_issue_present": False,
                    "resolved_at": now,
                    "after_snapshot_identity": snapshot_identity,
                    "last_observed_at": now,
                }
            )
            self._alerts[aid] = resolved
            return resolved.model_copy()

    def acknowledge(self, alert_id: str) -> LiveAlert | None:
        """
        Mark an alert as ACKNOWLEDGED by the user.
        Honesty invariant: does NOT change `is_underlying_issue_present` or mark it RESOLVED.
        """
        now = datetime.now(UTC)
        with self._lock:
            existing = self._alerts.get(alert_id)
            if existing is None:
                return None
            if existing.status == AlertStatus.RESOLVED:
                return existing.model_copy()
            updated = existing.model_copy(
                update={
                    "status": AlertStatus.ACKNOWLEDGED,
                    "acknowledged_at": now,
                }
            )
            self._alerts[alert_id] = updated
            return updated.model_copy()

    def list_alerts(self, status: AlertStatus | None = None) -> list[LiveAlert]:
        with self._lock:
            items = list(self._alerts.values())
        if status is not None:
            items = [a for a in items if a.status == status]
        # Sort active/unknown first, then acknowledged, then resolved, newest first
        rank = {
            AlertStatus.ACTIVE: 0,
            AlertStatus.UNKNOWN: 1,
            AlertStatus.ACKNOWLEDGED: 2,
            AlertStatus.RESOLVED: 3,
        }
        items.sort(key=lambda a: (rank.get(a.status, 9), -a.last_observed_at.timestamp()))
        return [a.model_copy() for a in items]

    def active_count(self) -> int:
        with self._lock:
            return sum(
                1 for a in self._alerts.values() if a.status in (AlertStatus.ACTIVE, AlertStatus.UNKNOWN)
            )

    def _enforce_bound_locked(self) -> None:
        if len(self._alerts) <= self._max_alerts:
            return
        # Evict oldest RESOLVED alerts first, never dropping ACTIVE alerts unless full
        resolved_ids = sorted(
            (aid for aid, a in self._alerts.items() if a.status == AlertStatus.RESOLVED),
            key=lambda aid: self._alerts[aid].last_observed_at,
        )
        while len(self._alerts) > self._max_alerts and resolved_ids:
            self._alerts.pop(resolved_ids.pop(0), None)
        while len(self._alerts) > self._max_alerts:
            oldest = min(self._alerts.keys(), key=lambda aid: self._alerts[aid].last_observed_at)
            self._alerts.pop(oldest, None)
