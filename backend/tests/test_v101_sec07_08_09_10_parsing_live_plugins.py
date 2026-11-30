"""SEC-07, SEC-08, SEC-09, SEC-10 regression tests: Bounded YAML, OpenAPI containment, Live SQLite cross-process recovery, and Plugin ReDoS."""

from __future__ import annotations

import multiprocessing
import time
from pathlib import Path

import pytest

from repodna.live.history import LiveStatePersistence
from repodna.plugins.models import PluginValidationError
from repodna.plugins.validator import validate_safe_regex
from repodna.security.safe_yaml import safe_load_bounded_yaml
from repodna.security.validators import SecurityValidationError
from repodna.workspace.contracts import discover_repository_contracts
from repodna.workspace.manifest import load_and_validate_workspace_manifest
from repodna.workspace.models import WorkspaceValidationError


def _live_init_worker(state_dir_str: str) -> bool:
    store = LiveStatePersistence(state_dir=state_dir_str)
    return not store._disabled


def test_sec07_bounded_yaml_blocks_billion_laughs_aliases(tmp_path: Path) -> None:
    yaml_bomb = (
        "a: &a [\"lol\", \"lol\", \"lol\", \"lol\", \"lol\"]\n"
        "b: &b [*a, *a, *a, *a, *a]\n"
        "c: &c [*b, *b, *b, *b, *b]\n"
        "d: &d [*c, *c, *c, *c, *c]\n"
    )
    t0 = time.perf_counter()
    with pytest.raises(SecurityValidationError) as exc:
        safe_load_bounded_yaml(yaml_bomb)
    elapsed = time.perf_counter() - t0
    assert exc.value.code == "YAML_ALIAS_DISALLOWED"
    assert elapsed < 1.0

    # Workspace manifest rejects alias bomb
    bad_ws = tmp_path / "repodna-workspace.yml"
    bad_ws.write_text(yaml_bomb, encoding="utf-8")
    with pytest.raises(WorkspaceValidationError):
        load_and_validate_workspace_manifest(bad_ws)


def test_sec08_openapi_discovery_rejects_out_of_root_explicit_paths(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    outside = tmp_path / "outside"
    repo.mkdir()
    outside.mkdir()
    (outside / "openapi.yaml").write_text(
        'openapi: "3.0.3"\ninfo:\n  title: Secret API\n  version: "1.0"\npaths:\n  /secret:\n    get:\n      responses:\n        "200":\n          description: ok\n',
        encoding="utf-8",
    )
    found = discover_repository_contracts(
        repo,
        repository_id="repo_1",
        repository_alias="svc",
        explicit_paths=["../outside/openapi.yaml"],
    )
    assert found == [], f"Out-of-root OpenAPI spec should be blocked, got {found}"


def test_sec09_live_sqlite_concurrent_multiprocess_recovery_no_double_quarantine(tmp_path: Path) -> None:
    state_dir = tmp_path / "live_state"
    state_dir.mkdir()
    db_file = state_dir / "repodna_live_state.sqlite3"
    db_file.write_bytes(b"THIS IS NOT A VALID SQLITE DATABASE HEADER" * 64)

    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(processes=2) as pool:
        results = pool.map(_live_init_worker, [str(state_dir), str(state_dir)])

    assert any(results), "At least one worker must succeed in recovering the corrupted DB"
    # Verify DB is now healthy and usable
    store = LiveStatePersistence(state_dir=state_dir)
    assert not store._disabled
    # At most 1 corrupt backup file should exist (no double-quarantine of healthy rebuilt DB!)
    corrupt_backups = [p for p in state_dir.iterdir() if ".corrupt." in p.name and not p.name.endswith(("-wal", "-shm"))]
    assert len(corrupt_backups) <= 1, f"Double quarantine detected: {corrupt_backups}"


@pytest.mark.parametrize(
    "unsafe_pattern",
    [
        r"((a)+)+$",
        r"(a+){1,50}$",
        r"(a|aa){1,50}$",
        r".*.*.*.*.*$",
        r"\w+\w+\w+$",
        r"(?=abc)def",
        r"(foo)\1+",
        r"a{1,100}",
    ],
)
def test_sec10_plugin_redos_structural_guard_rejects_unsafe_patterns(unsafe_pattern: str) -> None:
    with pytest.raises(PluginValidationError) as exc:
        validate_safe_regex(unsafe_pattern)
    assert exc.value.code == "UNSAFE_REDOS_REGEX"


def test_sec10_plugin_redos_guard_preserves_valid_patterns() -> None:
    for safe_pat in (
        r"^repodna\.core\.",
        r"^(?:eval|exec|subprocess\.Popen)$",
        r"auth[_-]?service",
        r"[a-zA-Z0-9_]{1,24}",
    ):
        compiled = validate_safe_regex(safe_pat)
        assert compiled is not None
