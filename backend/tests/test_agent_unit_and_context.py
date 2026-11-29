"""Unit and differential tests for RepoDNA v0.11.0 Agent Intelligence core engines."""

from __future__ import annotations

from pathlib import Path

from repodna.agent.deltas import build_delta_pack, reconstruct_blocks_from_delta
from repodna.agent.models import (
    ContextDeltaRequest,
    ExactOrEstimated,
    RepositoryMapMode,
    TaskIntent,
)
from repodna.agent.service import AgentIntelligenceService
from repodna.agent.task import parse_agent_task
from repodna.agent.token_budget import TokenCounter


def _create_mini_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "mini_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "src" / "auth.py").write_text(
        '"""Authentication service."""\n'
        "def authenticate_user(username: str, token: str) -> bool:\n"
        "    return bool(username and token)\n",
        encoding="utf-8",
    )
    (repo / "src" / "cache.py").write_text(
        '"""LRU Cache implementation."""\n'
        "class LRUCache:\n"
        "    def evict_oldest(self) -> None:\n"
        "        pass\n",
        encoding="utf-8",
    )
    (repo / "src" / "app.py").write_text(
        "from src.auth import authenticate_user\n"
        "from src.cache import LRUCache\n\n"
        "def handle_request(user: str, token: str) -> bool:\n"
        "    cache = LRUCache()\n"
        "    cache.evict_oldest()\n"
        "    return authenticate_user(user, token)\n",
        encoding="utf-8",
    )
    (repo / "src" / "misleading.py").write_text(
        "# authenticate_user authenticate_user authenticate_user comment trap\n"
        "def unrelated_helper() -> int:\n"
        "    return 42\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_auth.py").write_text(
        "from src.auth import authenticate_user\n\n"
        "def test_authenticate_user():\n"
        "    assert authenticate_user('alice', 'tok')\n",
        encoding="utf-8",
    )
    return repo


def test_task_parsing_english_turkish_and_ambiguous() -> None:
    en_task = parse_agent_task("Fix KeyError in src/auth.py::authenticate_user at src/auth.py:12")
    assert en_task.intent == TaskIntent.BUG_FIX
    assert en_task.classification_method == "deterministic_heuristic"
    assert "src/auth.py" in en_task.explicit_file_paths
    assert "KeyError" in en_task.error_messages
    assert "authenticate_user" in en_task.symbol_names

    tr_task = parse_agent_task("Önbellek tahliye mekanizmasını iyileştir ve döngüsel bağımlılık incele")
    assert tr_task.language_detected == "tr"
    assert "cache" in tr_task.search_terms
    assert "eviction" in tr_task.search_terms

    ambig = parse_agent_task("hello world foo bar")
    assert ambig.intent == TaskIntent.UNKNOWN
    assert ambig.intent_confidence == 0.0

    oversized = parse_agent_task("a" * 12_000)
    assert oversized.truncated_input is True
    assert len(oversized.raw_text) == 8_000


def test_localization_exact_symbol_beats_comment_and_abstains_honestly(tmp_path: Path) -> None:
    repo = _create_mini_repo(tmp_path)
    svc = AgentIntelligenceService.from_target(repo, include_quality=True, use_cache=False)

    loc = svc.localize_task("Investigate authenticate_user login failure")
    assert loc.abstained is False
    assert len(loc.candidates) >= 1
    assert loc.candidates[0].file_id == "src/auth.py"
    assert "authenticate_user" in loc.candidates[0].matched_symbol_names
    assert loc.candidates[0].explanation.exact_symbol_score > 0

    # Negative / unanswerable task must abstain honestly
    neg = svc.localize_task("Fix quantum_flux_capacitor_hyperdrive serialization")
    assert neg.abstained is True
    assert neg.candidates == []
    assert neg.abstention_reason is not None


def test_token_budget_exact_vs_estimated_and_small_budget_honesty(tmp_path: Path) -> None:
    repo = _create_mini_repo(tmp_path)
    svc = AgentIntelligenceService.from_target(repo, include_quality=False, use_cache=False)

    # Neon Argon / generic must NEVER claim exact tokenizer
    cnt_neon = TokenCounter.count("def foo(): return 1", target_model="neon-argon")
    assert cnt_neon.exact_or_estimated == ExactOrEstimated.ESTIMATED
    assert cnt_neon.safety_margin_pct > 0

    # Standard budget pack is compliant
    pack_2048 = svc.build_task_context(
        "Find authenticate_user",
        token_budget=2048,
        target_model="neon-argon",
    )
    assert pack_2048.budget.budget_compliant is True
    assert pack_2048.budget.counted_tokens <= 2048
    assert pack_2048.budget.exact_or_estimated == ExactOrEstimated.ESTIMATED

    # Extremely small budget (64 tokens) must NEVER fabricate compliance if min envelope exceeds budget
    pack_tiny = svc.build_task_context(
        "Find authenticate_user",
        token_budget=64,
        target_model="neon-argon",
    )
    if pack_tiny.budget.counted_tokens > 64:
        assert pack_tiny.budget.budget_compliant is False
        assert pack_tiny.budget.required_minimum_budget > 0


def test_repository_map_modes_and_signatures_only(tmp_path: Path) -> None:
    repo = _create_mini_repo(tmp_path)
    svc = AgentIntelligenceService.from_target(repo, include_quality=True, use_cache=False)

    for mode in (
        RepositoryMapMode.OVERVIEW,
        RepositoryMapMode.TASK_FOCUSED,
        RepositoryMapMode.SYMBOL_FOCUSED,
        RepositoryMapMode.ARCHITECTURE_FOCUSED,
        RepositoryMapMode.TEST_FOCUSED,
    ):
        rmap = svc.compile_repository_map(
            mode=mode,
            task_text="authenticate_user",
            focus_symbol="LRUCache",
            token_budget=2048,
        )
        assert rmap.mode == mode
        assert rmap.budget.budget_compliant is True
        assert len(rmap.coverage_limitations) >= 1


def test_acknowledged_delta_pack_reconstruction_equivalence(tmp_path: Path) -> None:
    repo = _create_mini_repo(tmp_path)
    svc = AgentIntelligenceService.from_target(repo, include_quality=False, use_cache=False)

    full_pack = svc.build_task_context("Find cache eviction LRUCache", token_budget=2048)
    client_cache = {b.block_id: b for b in full_pack.blocks}

    # Client acknowledges all blocks -> delta avoids resending repeated bytes
    delta = build_delta_pack(
        full_pack,
        ContextDeltaRequest(
            known_block_ids=list(client_cache.keys()),
            known_block_hashes={k: v.content_hash for k, v in client_cache.items()},
            previous_snapshot_id=full_pack.freshness.snapshot_id,
        ),
    )
    assert delta.mode == "delta"
    assert delta.repeated_context_bytes_avoided > 0
    assert delta.added_blocks == []
    assert delta.updated_blocks == []

    reconstructed, missing = reconstruct_blocks_from_delta(client_cache, delta)
    assert missing == []
    assert [b.block_id for b in reconstructed] == [b.block_id for b in full_pack.blocks]

    # Client with empty acknowledgment gets safe full_fallback
    fallback = build_delta_pack(full_pack, ContextDeltaRequest(known_block_ids=[]))
    assert fallback.mode == "full_fallback"
    assert len(fallback.added_blocks) == len(full_pack.blocks)
