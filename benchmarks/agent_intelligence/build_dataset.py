"""Builds and verifies the 104-task multilingual Agent Intelligence evaluation dataset.

Ground truth is authored independently from repository structure and verified directly
against disk files at each repository's immutable Git SHA — NEVER generated from the
retrieval engine under evaluation.

Split:
- dev_tasks.jsonl: 52 development / tuning tasks
- held_out_tasks.jsonl: 52 strictly held-out evaluation tasks
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
EXT_DIR = ROOT / "benchmarks" / "fixtures" / "external"
OUT_DIR = Path(__file__).resolve().parent


def _git_sha(repo_dir: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "UNKNOWN"


def _repo_root(repo_name: str) -> Path:
    if repo_name == "repodna":
        return ROOT
    return EXT_DIR / repo_name


def build_tasks() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    shas = {
        name: _git_sha(_repo_root(name))
        for name in (
            "repodna",
            "requests",
            "flask",
            "zod",
            "express",
            "chi",
            "ripgrep",
            "dapper",
            "gson",
            "jq",
            "fmt",
        )
    }

    raw_tasks: list[dict[str, Any]] = [
        # --- REPODNA (Python / TypeScript — 24 tasks: EN, TR, architecture, quality, impact, tests, negative, stale) ---
        {
            "task_id": "agt_001", "split": "dev", "repository": "repodna", "language": "Python", "category": "exact_symbol", "difficulty": "easy",
            "task": "Locate PersistentPerformanceCache implementation for SQLite WAL caching",
            "required_files": ["backend/repodna/performance/cache.py"], "required_symbols": ["PersistentPerformanceCache"],
            "distractors": ["backend/repodna/cli/main.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_002", "split": "held_out", "repository": "repodna", "language": "Python", "category": "exact_symbol", "difficulty": "easy",
            "task": "Find classify_sqlite_error to check corruption vs operational error separation",
            "required_files": ["backend/repodna/performance/cache.py"], "required_symbols": ["classify_sqlite_error"],
            "distractors": ["backend/repodna/schemas/models.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_003", "split": "dev", "repository": "repodna", "language": "Python", "category": "bug_investigation", "difficulty": "medium",
            "task": "Investigate why EvidenceLedger check_staleness reports LINE_SHIFT when lines move",
            "required_files": ["backend/repodna/brain/evidence.py"], "required_symbols": ["EvidenceLedger", "check_staleness"],
            "distractors": ["backend/repodna/context/models.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_004", "split": "held_out", "repository": "repodna", "language": "Python", "category": "bug_investigation", "difficulty": "medium",
            "task": "Debug SmartRetrievalEngine search scoring and misleading comment handling",
            "required_files": ["backend/repodna/brain/retrieval.py"], "required_symbols": ["SmartRetrievalEngine"],
            "distractors": ["backend/repodna/brain/tracer.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_005", "split": "dev", "repository": "repodna", "language": "Python", "category": "architecture_constraint", "difficulty": "medium",
            "task": "Find where architecture contract rules are evaluated against dependency graphs",
            "required_files": ["backend/repodna/contract/evaluator.py"], "required_symbols": ["ContractEvaluator"],
            "distractors": ["backend/repodna/passport/generator.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_006", "split": "held_out", "repository": "repodna", "language": "Python", "category": "architecture_constraint", "difficulty": "medium",
            "task": "Locate PRArchitectureGuardian verdict evaluation for circular dependency regressions",
            "required_files": ["backend/repodna/guardian/engine.py"], "required_symbols": ["PRArchitectureGuardian"],
            "distractors": ["backend/repodna/reports/exporter.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_007", "split": "dev", "repository": "repodna", "language": "Python", "category": "quality_finding", "difficulty": "medium",
            "task": "Inspect Winnowing duplicate clone detection engine in quality module",
            "required_files": ["backend/repodna/quality/duplicates.py"], "required_symbols": [],
            "distractors": ["backend/repodna/quality/sarif.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_008", "split": "held_out", "repository": "repodna", "language": "Python", "category": "quality_finding", "difficulty": "medium",
            "task": "Find cyclomatic complexity calculation for language-aware AST nodes",
            "required_files": ["backend/repodna/quality/complexity.py"], "required_symbols": [],
            "distractors": ["backend/repodna/quality/debt.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_009", "split": "dev", "repository": "repodna", "language": "Python", "category": "test_relationship", "difficulty": "medium",
            "task": "Find static test-to-production file mapping implementation",
            "required_files": ["backend/repodna/quality/test_mapping.py"], "required_symbols": [],
            "distractors": ["backend/repodna/quality/unused.py"], "expected_limitations": ["Static mapping only, not runtime coverage."],
        },
        {
            "task_id": "agt_010", "split": "held_out", "repository": "repodna", "language": "Python", "category": "test_relationship", "difficulty": "medium",
            "task": "Find conservative unused code candidate detector in quality package",
            "required_files": ["backend/repodna/quality/unused.py"], "required_symbols": [],
            "distractors": ["backend/repodna/quality/rules.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_011", "split": "dev", "repository": "repodna", "language": "Python", "category": "turkish_task", "difficulty": "medium",
            "task": "Önbellek tahliye ve SQLite bozulma sınıflandırma kodunu bul",
            "required_files": ["backend/repodna/performance/cache.py"], "required_symbols": ["classify_sqlite_error"],
            "distractors": ["backend/repodna/cli/main.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_012", "split": "held_out", "repository": "repodna", "language": "Python", "category": "turkish_task", "difficulty": "medium",
            "task": "Güvenlik doğrulama ve gizli anahtar tarama kurallarını incele",
            "required_files": ["backend/repodna/security/validators.py"], "required_symbols": ["SecurityValidationError"],
            "distractors": ["backend/repodna/mcp/server.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_013", "split": "dev", "repository": "repodna", "language": "Python", "category": "turkish_task", "difficulty": "medium",
            "task": "Döngüsel bağımlılık kırıcı kenar önerilerini üreten refactoring danışmanını bul",
            "required_files": ["backend/repodna/advisor/engine.py"], "required_symbols": ["RefactoringAdvisorEngine"],
            "distractors": ["backend/repodna/diff/engine.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_014", "split": "held_out", "repository": "repodna", "language": "Python", "category": "turkish_task", "difficulty": "medium",
            "task": "Antigravity ve Codex ajan kurulum yöneticisini ve MCP yapılandırmasını incele",
            "required_files": ["backend/repodna/cli/installer.py"], "required_symbols": ["AgentInstaller"],
            "distractors": ["backend/repodna/cli/main.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_015", "split": "dev", "repository": "repodna", "language": "Python", "category": "cross_module_feature", "difficulty": "hard",
            "task": "Trace live architecture session coordinator and SSE event formatting",
            "required_files": ["backend/repodna/live/coordinator.py", "backend/repodna/live/events.py"], "required_symbols": [],
            "distractors": ["backend/repodna/history/timeline.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_016", "split": "held_out", "repository": "repodna", "language": "Python", "category": "cross_module_feature", "difficulty": "hard",
            "task": "Inspect historical snapshot engine and evolution diff computation",
            "required_files": ["backend/repodna/history/engine.py", "backend/repodna/history/diff.py"], "required_symbols": ["HistoricalSnapshotEngine", "EvolutionDiffEngine"],
            "distractors": ["backend/repodna/live/session.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_017", "split": "dev", "repository": "repodna", "language": "Python", "category": "multi_file_dependency", "difficulty": "hard",
            "task": "Trace how RepoDNAMCPServer exposes tools and validates allowed workspace roots",
            "required_files": ["backend/repodna/mcp/server.py"], "required_symbols": ["RepoDNAMCPServer"],
            "distractors": ["backend/repodna/api/app.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_018", "split": "held_out", "repository": "repodna", "language": "Python", "category": "multi_file_dependency", "difficulty": "hard",
            "task": "Find Tree-sitter parser engine initialization and language capability registry",
            "required_files": ["backend/repodna/parsers/treesitter_parser.py", "backend/repodna/parsers/capabilities.py"], "required_symbols": [],
            "distractors": ["backend/repodna/graph/engine.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_019", "split": "dev", "repository": "repodna", "language": "Python", "category": "change_impact", "difficulty": "medium",
            "task": "Assess change impact of modifying SymbolIndexer in backend/repodna/brain/indexer.py",
            "required_files": ["backend/repodna/brain/indexer.py"], "required_symbols": ["SymbolIndexer"],
            "distractors": ["backend/repodna/passport/models.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_020", "split": "held_out", "repository": "repodna", "language": "Python", "category": "change_impact", "difficulty": "medium",
            "task": "Inspect blast radius of editing validate_and_resolve_evidence_path in security validators",
            "required_files": ["backend/repodna/security/validators.py"], "required_symbols": ["validate_and_resolve_evidence_path"],
            "distractors": ["backend/repodna/reports/exporter.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_021", "split": "dev", "repository": "repodna", "language": "Python", "category": "ambiguous_symbol", "difficulty": "hard",
            "task": "Locate SymbolTracer AmbiguousSymbolError handling when multiple symbols share a name",
            "required_files": ["backend/repodna/brain/tracer.py"], "required_symbols": ["SymbolTracer", "AmbiguousSymbolError"],
            "distractors": ["backend/repodna/brain/models.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_022", "split": "held_out", "repository": "repodna", "language": "Python", "category": "stale_evidence", "difficulty": "medium",
            "task": "Verify how extract_evidence_snippet computes canonical content_hash for staleness checks",
            "required_files": ["backend/repodna/brain/evidence.py"], "required_symbols": ["extract_evidence_snippet"],
            "distractors": ["backend/repodna/history/evidence.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_023", "split": "dev", "repository": "repodna", "language": "Python", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix Kubernetes Helm chart ingress autoscaler webhook in RepoDNA",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["backend/repodna/api/app.py"], "expected_limitations": ["Outside repository scope"],
        },
        {
            "task_id": "agt_024", "split": "held_out", "repository": "repodna", "language": "Python", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Debug Stripe cryptocurrency blockchain smart contract minting gas fee",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["backend/repodna/core/analyzer.py"], "expected_limitations": ["Outside repository scope"],
        },

        # --- REQUESTS (Python — 8 tasks) ---
        {
            "task_id": "agt_025", "split": "dev", "repository": "requests", "language": "Python", "category": "exact_symbol", "difficulty": "easy",
            "task": "Find HTTPBasicAuth and HTTPDigestAuth authentication classes",
            "required_files": ["src/requests/auth.py"], "required_symbols": ["HTTPBasicAuth"],
            "distractors": ["src/requests/certs.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_026", "split": "held_out", "repository": "requests", "language": "Python", "category": "exact_symbol", "difficulty": "easy",
            "task": "Locate HTTPAdapter connection pool mounting and retry handling",
            "required_files": ["src/requests/adapters.py"], "required_symbols": ["HTTPAdapter"],
            "distractors": ["src/requests/api.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_027", "split": "dev", "repository": "requests", "language": "Python", "category": "bug_investigation", "difficulty": "medium",
            "task": "Investigate RequestsCookieJar cookie domain matching bug",
            "required_files": ["src/requests/cookies.py"], "required_symbols": ["RequestsCookieJar"],
            "distractors": ["src/requests/compat.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_028", "split": "held_out", "repository": "requests", "language": "Python", "category": "bug_investigation", "difficulty": "medium",
            "task": "Find RequestException and ConnectionError exception hierarchy",
            "required_files": ["src/requests/exceptions.py"], "required_symbols": ["RequestException"],
            "distractors": ["src/requests/api.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_029", "split": "dev", "repository": "requests", "language": "Python", "category": "turkish_task", "difficulty": "medium",
            "task": "Kimlik doğrulama ve HTTPBasicAuth hatasını bul",
            "required_files": ["src/requests/auth.py"], "required_symbols": ["HTTPBasicAuth"],
            "distractors": ["src/requests/certs.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_030", "split": "held_out", "repository": "requests", "language": "Python", "category": "cross_module_feature", "difficulty": "medium",
            "task": "Locate high-level HTTP request helper functions get post put delete in api.py",
            "required_files": ["src/requests/api.py"], "required_symbols": [],
            "distractors": ["src/requests/certs.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_031", "split": "dev", "repository": "requests", "language": "Python", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix GraphQL websocket subscription resolver in requests",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["src/requests/api.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_032", "split": "held_out", "repository": "requests", "language": "Python", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Debug Vulkan GPU shader pipeline compilation error",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["src/requests/adapters.py"], "expected_limitations": [],
        },

        # --- FLASK (Python — 8 tasks) ---
        {
            "task_id": "agt_033", "split": "dev", "repository": "flask", "language": "Python", "category": "exact_symbol", "difficulty": "easy",
            "task": "Locate Flask application class and route registration in src/flask/app.py",
            "required_files": ["src/flask/app.py"], "required_symbols": ["Flask"],
            "distractors": ["src/flask/cli.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_034", "split": "held_out", "repository": "flask", "language": "Python", "category": "exact_symbol", "difficulty": "easy",
            "task": "Find Blueprint registration and URL prefix handling",
            "required_files": ["src/flask/blueprints.py"], "required_symbols": ["Blueprint"],
            "distractors": ["src/flask/globals.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_035", "split": "dev", "repository": "flask", "language": "Python", "category": "bug_investigation", "difficulty": "medium",
            "task": "Investigate AppContext and RequestContext push/pop lifecycle in ctx.py",
            "required_files": ["src/flask/ctx.py"], "required_symbols": ["AppContext", "RequestContext"],
            "distractors": ["src/flask/config.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_036", "split": "held_out", "repository": "flask", "language": "Python", "category": "bug_investigation", "difficulty": "medium",
            "task": "Inspect Config loading from_object and from_prefixed_env in config.py",
            "required_files": ["src/flask/config.py"], "required_symbols": ["Config"],
            "distractors": ["src/flask/helpers.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_037", "split": "dev", "repository": "flask", "language": "Python", "category": "cross_module_feature", "difficulty": "medium",
            "task": "Find JSONProvider serialization hooks in flask json provider",
            "required_files": ["src/flask/json/provider.py"], "required_symbols": ["JSONProvider"],
            "distractors": ["src/flask/debughelpers.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_038", "split": "held_out", "repository": "flask", "language": "Python", "category": "turkish_task", "difficulty": "medium",
            "task": "Flask CLI komutlarını ve uygulama keşfini incele",
            "required_files": ["src/flask/cli.py"], "required_symbols": [],
            "distractors": ["src/flask/globals.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_039", "split": "dev", "repository": "flask", "language": "Python", "category": "change_impact", "difficulty": "medium",
            "task": "Check impact of modifying helpers.py url_for and send_from_directory",
            "required_files": ["src/flask/helpers.py"], "required_symbols": [],
            "distractors": ["src/flask/cli.py"], "expected_limitations": [],
        },
        {
            "task_id": "agt_040", "split": "held_out", "repository": "flask", "language": "Python", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix gRPC protobuf bidirectional streaming codec in Flask",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["src/flask/app.py"], "expected_limitations": [],
        },

        # --- ZOD (TypeScript — 8 tasks) ---
        {
            "task_id": "agt_041", "split": "dev", "repository": "zod", "language": "TypeScript", "category": "exact_symbol", "difficulty": "easy",
            "task": "Locate ZodError class definition in packages/zod/src/v3/ZodError.ts",
            "required_files": ["packages/zod/src/v3/ZodError.ts"], "required_symbols": ["ZodError"],
            "distractors": ["packages/zod/src/compile.ts"], "expected_limitations": [],
        },
        {
            "task_id": "agt_042", "split": "held_out", "repository": "zod", "language": "TypeScript", "category": "exact_symbol", "difficulty": "easy",
            "task": "Find TypeScript schema compilation entrypoint in packages/zod/src/compile.ts",
            "required_files": ["packages/zod/src/compile.ts"], "required_symbols": [],
            "distractors": ["packages/zod/src/v3/ipv4.ts"], "expected_limitations": [],
        },
        {
            "task_id": "agt_043", "split": "dev", "repository": "zod", "language": "TypeScript", "category": "bug_investigation", "difficulty": "medium",
            "task": "Investigate TypeScript import resolution test in packages/resolution/test-resolution.ts",
            "required_files": ["packages/resolution/test-resolution.ts"], "required_symbols": [],
            "distractors": ["packages/mini/src/index.ts"], "expected_limitations": [],
        },
        {
            "task_id": "agt_044", "split": "held_out", "repository": "zod", "language": "TypeScript", "category": "bug_investigation", "difficulty": "medium",
            "task": "Find v3 discriminatedUnion schema implementation in zod",
            "required_files": ["packages/zod/src/v3/benchmarks/discriminatedUnion.ts"], "required_symbols": [],
            "distractors": ["packages/zod/src/v3/ipv4.ts"], "expected_limitations": [],
        },
        {
            "task_id": "agt_045", "split": "dev", "repository": "zod", "language": "TypeScript", "category": "turkish_task", "difficulty": "medium",
            "task": "TypeScript import çözümleme sorununu packages/resolution içinde araştır",
            "required_files": ["packages/resolution/src/index.ts", "packages/resolution/test-resolution.ts"], "required_symbols": [],
            "distractors": ["packages/zod/src/compile.ts"], "expected_limitations": [],
        },
        {
            "task_id": "agt_046", "split": "held_out", "repository": "zod", "language": "TypeScript", "category": "cross_module_feature", "difficulty": "medium",
            "task": "Locate zod mini package entrypoint in packages/mini/src/index.ts",
            "required_files": ["packages/mini/src/index.ts"], "required_symbols": [],
            "distractors": ["packages/zod/src/v3/ZodError.ts"], "expected_limitations": [],
        },
        {
            "task_id": "agt_047", "split": "dev", "repository": "zod", "language": "TypeScript", "category": "test_relationship", "difficulty": "medium",
            "task": "Find mini package unit tests in packages/mini/src/tests/index.test.ts",
            "required_files": ["packages/mini/src/tests/index.test.ts"], "required_symbols": [],
            "distractors": ["packages/zod/src/compile.ts"], "expected_limitations": [],
        },
        {
            "task_id": "agt_048", "split": "held_out", "repository": "zod", "language": "TypeScript", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix PostgreSQL pgvector cosine similarity index migration in zod",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["packages/zod/src/index.ts"], "expected_limitations": [],
        },

        # --- EXPRESS (JavaScript — 8 tasks) ---
        {
            "task_id": "agt_049", "split": "dev", "repository": "express", "language": "JavaScript", "category": "exact_symbol", "difficulty": "easy",
            "task": "Locate Express application prototype methods in lib/application.js",
            "required_files": ["lib/application.js"], "required_symbols": [],
            "distractors": ["lib/view.js"], "expected_limitations": [],
        },
        {
            "task_id": "agt_050", "split": "held_out", "repository": "express", "language": "JavaScript", "category": "exact_symbol", "difficulty": "easy",
            "task": "Find response header and send helpers in lib/response.js",
            "required_files": ["lib/response.js"], "required_symbols": [],
            "distractors": ["lib/request.js"], "expected_limitations": [],
        },
        {
            "task_id": "agt_051", "split": "dev", "repository": "express", "language": "JavaScript", "category": "bug_investigation", "difficulty": "medium",
            "task": "Investigate request hostname and proxy parsing in lib/request.js",
            "required_files": ["lib/request.js"], "required_symbols": [],
            "distractors": ["lib/view.js"], "expected_limitations": [],
        },
        {
            "task_id": "agt_052", "split": "held_out", "repository": "express", "language": "JavaScript", "category": "bug_investigation", "difficulty": "medium",
            "task": "Inspect template view rendering lookup in lib/view.js",
            "required_files": ["lib/view.js"], "required_symbols": [],
            "distractors": ["lib/express.js"], "expected_limitations": [],
        },
        {
            "task_id": "agt_053", "split": "dev", "repository": "express", "language": "JavaScript", "category": "test_relationship", "difficulty": "medium",
            "task": "Find Router unit tests in test/Router.js",
            "required_files": ["test/Router.js"], "required_symbols": [],
            "distractors": ["lib/utils.js"], "expected_limitations": [],
        },
        {
            "task_id": "agt_054", "split": "held_out", "repository": "express", "language": "JavaScript", "category": "cross_module_feature", "difficulty": "medium",
            "task": "Locate createApplication factory function in lib/express.js",
            "required_files": ["lib/express.js"], "required_symbols": ["createApplication"],
            "distractors": ["lib/view.js"], "expected_limitations": [],
        },
        {
            "task_id": "agt_055", "split": "dev", "repository": "express", "language": "JavaScript", "category": "change_impact", "difficulty": "medium",
            "task": "Assess impact of modifying ETag and utility helpers in lib/utils.js",
            "required_files": ["lib/utils.js"], "required_symbols": [],
            "distractors": ["test/Route.js"], "expected_limitations": [],
        },
        {
            "task_id": "agt_056", "split": "held_out", "repository": "express", "language": "JavaScript", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Debug Android Jetpack Compose navigation backstack in express",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["lib/application.js"], "expected_limitations": [],
        },

        # --- CHI (Go — 8 tasks) ---
        {
            "task_id": "agt_057", "split": "dev", "repository": "chi", "language": "Go", "category": "exact_symbol", "difficulty": "easy",
            "task": "Find chi NewRouter entrypoint in chi.go",
            "required_files": ["chi.go"], "required_symbols": ["NewRouter"],
            "distractors": ["chain.go"], "expected_limitations": [],
        },
        {
            "task_id": "agt_058", "split": "held_out", "repository": "chi", "language": "Go", "category": "exact_symbol", "difficulty": "easy",
            "task": "Locate BasicAuth middleware implementation in middleware/basic_auth.go",
            "required_files": ["middleware/basic_auth.go"], "required_symbols": ["BasicAuth"],
            "distractors": ["middleware/clean_path.go"], "expected_limitations": [],
        },
        {
            "task_id": "agt_059", "split": "dev", "repository": "chi", "language": "Go", "category": "bug_investigation", "difficulty": "medium",
            "task": "Investigate CleanPath URL normalization middleware",
            "required_files": ["middleware/clean_path.go"], "required_symbols": ["CleanPath"],
            "distractors": ["context.go"], "expected_limitations": [],
        },
        {
            "task_id": "agt_060", "split": "held_out", "repository": "chi", "language": "Go", "category": "bug_investigation", "difficulty": "medium",
            "task": "Inspect RouteContext URL parameter extraction in context.go",
            "required_files": ["context.go"], "required_symbols": ["RouteContext"],
            "distractors": ["chain.go"], "expected_limitations": [],
        },
        {
            "task_id": "agt_061", "split": "dev", "repository": "chi", "language": "Go", "category": "test_relationship", "difficulty": "medium",
            "task": "Find BasicAuth middleware unit tests in middleware/basic_auth_test.go",
            "required_files": ["middleware/basic_auth_test.go"], "required_symbols": [],
            "distractors": ["context_test.go"], "expected_limitations": [],
        },
        {
            "task_id": "agt_062", "split": "held_out", "repository": "chi", "language": "Go", "category": "cross_module_feature", "difficulty": "medium",
            "task": "Locate middleware handler chaining in chain.go",
            "required_files": ["chain.go"], "required_symbols": [],
            "distractors": ["middleware/client_ip.go"], "expected_limitations": [],
        },
        {
            "task_id": "agt_063", "split": "dev", "repository": "chi", "language": "Go", "category": "turkish_task", "difficulty": "medium",
            "task": "Go chi middleware içinde client_ip istemci IP çözümlemesini incele",
            "required_files": ["middleware/client_ip.go"], "required_symbols": [],
            "distractors": ["chi.go"], "expected_limitations": [],
        },
        {
            "task_id": "agt_064", "split": "held_out", "repository": "chi", "language": "Go", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix SwiftUI CoreData persistence crash in chi",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["chi.go"], "expected_limitations": [],
        },

        # --- RIPGREP (Rust — 8 tasks) ---
        {
            "task_id": "agt_065", "split": "dev", "repository": "ripgrep", "language": "Rust", "category": "exact_symbol", "difficulty": "easy",
            "task": "Locate decompression reader implementation in crates/cli/src/decompress.rs",
            "required_files": ["crates/cli/src/decompress.rs"], "required_symbols": [],
            "distractors": ["crates/cli/src/hostname.rs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_066", "split": "held_out", "repository": "ripgrep", "language": "Rust", "category": "exact_symbol", "difficulty": "easy",
            "task": "Find string escaping utilities in crates/cli/src/escape.rs",
            "required_files": ["crates/cli/src/escape.rs"], "required_symbols": [],
            "distractors": ["crates/cli/src/human.rs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_067", "split": "dev", "repository": "ripgrep", "language": "Rust", "category": "bug_investigation", "difficulty": "medium",
            "task": "Investigate human-readable size parsing in crates/cli/src/human.rs",
            "required_files": ["crates/cli/src/human.rs"], "required_symbols": [],
            "distractors": ["crates/cli/src/wtr.rs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_068", "split": "held_out", "repository": "ripgrep", "language": "Rust", "category": "bug_investigation", "difficulty": "medium",
            "task": "Inspect pattern matching helper in crates/cli/src/pattern.rs",
            "required_files": ["crates/cli/src/pattern.rs"], "required_symbols": [],
            "distractors": ["crates/cli/src/process.rs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_069", "split": "dev", "repository": "ripgrep", "language": "Rust", "category": "cross_module_feature", "difficulty": "medium",
            "task": "Find subprocess execution wrapper in crates/cli/src/process.rs",
            "required_files": ["crates/cli/src/process.rs"], "required_symbols": [],
            "distractors": ["build.rs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_070", "split": "held_out", "repository": "ripgrep", "language": "Rust", "category": "cross_module_feature", "difficulty": "medium",
            "task": "Locate bash shell completion generator in crates/core/flags/complete/bash.rs",
            "required_files": ["crates/core/flags/complete/bash.rs"], "required_symbols": [],
            "distractors": ["crates/core/flags/complete/fish.rs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_071", "split": "dev", "repository": "ripgrep", "language": "Rust", "category": "change_impact", "difficulty": "medium",
            "task": "Check impact of editing standard writer abstraction in crates/cli/src/wtr.rs",
            "required_files": ["crates/cli/src/wtr.rs"], "required_symbols": [],
            "distractors": ["crates/cli/src/hostname.rs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_072", "split": "held_out", "repository": "ripgrep", "language": "Rust", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix Laravel Blade template CSRF token middleware in ripgrep",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["build.rs"], "expected_limitations": [],
        },

        # --- DAPPER (C# — 8 tasks) ---
        {
            "task_id": "agt_073", "split": "dev", "repository": "dapper", "language": "C#", "category": "csharp_task", "difficulty": "easy",
            "task": "Locate CommandDefinition struct in Dapper/CommandDefinition.cs",
            "required_files": ["Dapper/CommandDefinition.cs"], "required_symbols": ["CommandDefinition"],
            "distractors": ["Dapper/CommandFlags.cs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_074", "split": "held_out", "repository": "dapper", "language": "C#", "category": "csharp_task", "difficulty": "easy",
            "task": "Find DynamicParameters parameter binding implementation in Dapper/DynamicParameters.cs",
            "required_files": ["Dapper/DynamicParameters.cs"], "required_symbols": ["DynamicParameters"],
            "distractors": ["Dapper/DbString.cs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_075", "split": "dev", "repository": "dapper", "language": "C#", "category": "csharp_task", "difficulty": "medium",
            "task": "Investigate DefaultTypeMap column-to-property mapping in Dapper/DefaultTypeMap.cs",
            "required_files": ["Dapper/DefaultTypeMap.cs"], "required_symbols": ["DefaultTypeMap"],
            "distractors": ["Dapper/CustomPropertyTypeMap.cs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_076", "split": "held_out", "repository": "dapper", "language": "C#", "category": "csharp_task", "difficulty": "medium",
            "task": "Find BulkCopy implementation in Dapper.ProviderTools/BulkCopy.cs",
            "required_files": ["Dapper.ProviderTools/BulkCopy.cs"], "required_symbols": ["BulkCopy"],
            "distractors": ["Dapper.Rainbow/Snapshotter.cs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_077", "split": "dev", "repository": "dapper", "language": "C#", "category": "turkish_task", "difficulty": "medium",
            "task": "C# Dapper içinde DbString ve DataTableHandler sınıflarını bul",
            "required_files": ["Dapper/DbString.cs", "Dapper/DataTableHandler.cs"], "required_symbols": ["DbString", "DataTableHandler"],
            "distractors": ["Dapper/CompiledRegex.cs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_078", "split": "held_out", "repository": "dapper", "language": "C#", "category": "csharp_task", "difficulty": "medium",
            "task": "Inspect Snapshotter diff tracking in Dapper.Rainbow/Snapshotter.cs",
            "required_files": ["Dapper.Rainbow/Snapshotter.cs"], "required_symbols": ["Snapshotter"],
            "distractors": ["Dapper.Rainbow/Database.cs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_079", "split": "dev", "repository": "dapper", "language": "C#", "category": "csharp_task", "difficulty": "medium",
            "task": "Locate DbConnectionExtensions helper methods in Dapper.ProviderTools",
            "required_files": ["Dapper.ProviderTools/DbConnectionExtensions.cs"], "required_symbols": ["DbConnectionExtensions"],
            "distractors": ["Dapper.ProviderTools/DbExceptionExtensions.cs"], "expected_limitations": [],
        },
        {
            "task_id": "agt_080", "split": "held_out", "repository": "dapper", "language": "C#", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix Elixir Phoenix LiveView socket channel heartbeat in Dapper",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["Dapper/CommandDefinition.cs"], "expected_limitations": [],
        },

        # --- GSON (Java — 8 tasks) ---
        {
            "task_id": "agt_081", "split": "dev", "repository": "gson", "language": "Java", "category": "java_task", "difficulty": "easy",
            "task": "Locate GsonBuilder configuration class in gson/src/main/java/com/google/gson/GsonBuilder.java",
            "required_files": ["gson/src/main/java/com/google/gson/GsonBuilder.java"], "required_symbols": ["GsonBuilder"],
            "distractors": ["gson/src/main/java/com/google/gson/JsonArray.java"], "expected_limitations": [],
        },
        {
            "task_id": "agt_082", "split": "held_out", "repository": "gson", "language": "Java", "category": "java_task", "difficulty": "easy",
            "task": "Find FieldNamingPolicy enum strategies in FieldNamingPolicy.java",
            "required_files": ["gson/src/main/java/com/google/gson/FieldNamingPolicy.java"], "required_symbols": ["FieldNamingPolicy"],
            "distractors": ["gson/src/main/java/com/google/gson/FieldAttributes.java"], "expected_limitations": [],
        },
        {
            "task_id": "agt_083", "split": "dev", "repository": "gson", "language": "Java", "category": "java_task", "difficulty": "medium",
            "task": "Investigate RuntimeTypeAdapterFactory polymorphic deserialization in extras",
            "required_files": ["extras/src/main/java/com/google/gson/typeadapters/RuntimeTypeAdapterFactory.java"], "required_symbols": ["RuntimeTypeAdapterFactory"],
            "distractors": ["extras/src/main/java/com/google/gson/typeadapters/UtcDateTypeAdapter.java"], "expected_limitations": [],
        },
        {
            "task_id": "agt_084", "split": "held_out", "repository": "gson", "language": "Java", "category": "java_task", "difficulty": "medium",
            "task": "Inspect ExclusionStrategy interface for skipping Java fields during serialization",
            "required_files": ["gson/src/main/java/com/google/gson/ExclusionStrategy.java"], "required_symbols": ["ExclusionStrategy"],
            "distractors": ["gson/src/main/java/com/google/gson/FormattingStyle.java"], "expected_limitations": [],
        },
        {
            "task_id": "agt_085", "split": "dev", "repository": "gson", "language": "Java", "category": "test_relationship", "difficulty": "medium",
            "task": "Find unit tests for UtcDateTypeAdapter in extras",
            "required_files": ["extras/src/test/java/com/google/gson/typeadapters/UtcDateTypeAdapterTest.java"], "required_symbols": [],
            "distractors": ["extras/src/test/java/com/google/gson/interceptors/InterceptorTest.java"], "expected_limitations": [],
        },
        {
            "task_id": "agt_086", "split": "held_out", "repository": "gson", "language": "Java", "category": "java_task", "difficulty": "medium",
            "task": "Locate InterceptorFactory and JsonPostDeserializer in gson extras",
            "required_files": ["extras/src/main/java/com/google/gson/interceptors/InterceptorFactory.java"], "required_symbols": ["InterceptorFactory"],
            "distractors": ["gson/src/main/java/com/google/gson/Gson.java"], "expected_limitations": [],
        },
        {
            "task_id": "agt_087", "split": "dev", "repository": "gson", "language": "Java", "category": "java_task", "difficulty": "easy",
            "task": "Find FormattingStyle pretty-printing configuration in Gson",
            "required_files": ["gson/src/main/java/com/google/gson/FormattingStyle.java"], "required_symbols": ["FormattingStyle"],
            "distractors": ["gson/src/main/java/com/google/gson/InstanceCreator.java"], "expected_limitations": [],
        },
        {
            "task_id": "agt_088", "split": "held_out", "repository": "gson", "language": "Java", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix Ruby on Rails ActiveRecord migration rollback in gson",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["gson/src/main/java/com/google/gson/Gson.java"], "expected_limitations": [],
        },

        # --- JQ (C — 8 tasks) ---
        {
            "task_id": "agt_089", "split": "dev", "repository": "jq", "language": "C", "category": "c_cpp_task", "difficulty": "easy",
            "task": "Locate bytecode compilation and instruction helpers in src/bytecode.c",
            "required_files": ["src/bytecode.c"], "required_symbols": [],
            "distractors": ["src/iso8601.c"], "expected_limitations": [],
        },
        {
            "task_id": "agt_090", "split": "held_out", "repository": "jq", "language": "C", "category": "c_cpp_task", "difficulty": "easy",
            "task": "Find jq VM execution loop in src/execute.c",
            "required_files": ["src/execute.c"], "required_symbols": [],
            "distractors": ["src/compile.c"], "expected_limitations": [],
        },
        {
            "task_id": "agt_091", "split": "dev", "repository": "jq", "language": "C", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Investigate builtin C function implementations in src/builtin.c",
            "required_files": ["src/builtin.c"], "required_symbols": [],
            "distractors": ["src/inject_errors.c"], "expected_limitations": [],
        },
        {
            "task_id": "agt_092", "split": "held_out", "repository": "jq", "language": "C", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Inspect ISO-8601 date parsing in src/iso8601.c",
            "required_files": ["src/iso8601.c"], "required_symbols": [],
            "distractors": ["src/bytecode.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_093", "split": "dev", "repository": "jq", "language": "C", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Find jq compiler block assembly in src/compile.c",
            "required_files": ["src/compile.c"], "required_symbols": [],
            "distractors": ["src/exec_stack.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_094", "split": "held_out", "repository": "jq", "language": "C", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Locate error injection helper in src/inject_errors.c",
            "required_files": ["src/inject_errors.c"], "required_symbols": [],
            "distractors": ["src/builtin.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_095", "split": "dev", "repository": "jq", "language": "C", "category": "turkish_task", "difficulty": "medium",
            "task": "C dilindeki jq src/exec_stack.h yığın tanımını incele",
            "required_files": ["src/exec_stack.h"], "required_symbols": [],
            "distractors": ["src/compile.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_096", "split": "held_out", "repository": "jq", "language": "C", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Fix Flutter Dart Riverpod state provider memory leak in jq",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["src/execute.c"], "expected_limitations": [],
        },

        # --- FMT (C++ — 8 tasks) ---
        {
            "task_id": "agt_097", "split": "dev", "repository": "fmt", "language": "C++", "category": "c_cpp_task", "difficulty": "easy",
            "task": "Locate core C++ formatting header in include/fmt/format.h",
            "required_files": ["include/fmt/format.h"], "required_symbols": [],
            "distractors": ["include/fmt/color.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_098", "split": "held_out", "repository": "fmt", "language": "C++", "category": "c_cpp_task", "difficulty": "easy",
            "task": "Find chrono duration and time point formatting in include/fmt/chrono.h",
            "required_files": ["include/fmt/chrono.h"], "required_symbols": [],
            "distractors": ["include/fmt/args.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_099", "split": "dev", "repository": "fmt", "language": "C++", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Investigate compile-time format string checks in include/fmt/compile.h",
            "required_files": ["include/fmt/compile.h"], "required_symbols": [],
            "distractors": ["include/fmt/os.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_100", "split": "held_out", "repository": "fmt", "language": "C++", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Inspect ANSI terminal color formatting in include/fmt/color.h",
            "required_files": ["include/fmt/color.h"], "required_symbols": [],
            "distractors": ["include/fmt/ostream.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_101", "split": "dev", "repository": "fmt", "language": "C++", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Find dynamic argument store implementation in include/fmt/args.h",
            "required_files": ["include/fmt/args.h"], "required_symbols": [],
            "distractors": ["include/fmt/base.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_102", "split": "held_out", "repository": "fmt", "language": "C++", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Locate OS file descriptor formatting utilities in include/fmt/os.h",
            "required_files": ["include/fmt/os.h"], "required_symbols": [],
            "distractors": ["include/fmt/enum.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_103", "split": "dev", "repository": "fmt", "language": "C++", "category": "c_cpp_task", "difficulty": "medium",
            "task": "Inspect ostream integration header in include/fmt/ostream.h",
            "required_files": ["include/fmt/ostream.h"], "required_symbols": [],
            "distractors": ["include/fmt/core.h"], "expected_limitations": [],
        },
        {
            "task_id": "agt_104", "split": "held_out", "repository": "fmt", "language": "C++", "category": "negative_unanswerable", "difficulty": "medium",
            "task": "Debug Kubernetes Istio Envoy proxy mTLS certificate rotation in fmt",
            "required_files": [], "required_symbols": [], "expect_abstain": True,
            "distractors": ["include/fmt/format.h"], "expected_limitations": [],
        },
    ]

    dev: list[dict[str, Any]] = []
    held_out: list[dict[str, Any]] = []
    for item in raw_tasks:
        repo_name = item["repository"]
        rroot = _repo_root(repo_name)
        for rf in item["required_files"]:
            assert (rroot / rf).exists(), f"Ground-truth file missing on disk: {repo_name}/{rf}"
        enriched = {
            "task_id": item["task_id"],
            "split": item["split"],
            "repository": repo_name,
            "commit_sha": shas[repo_name],
            "language": item["language"],
            "category": item["category"],
            "difficulty": item["difficulty"],
            "task": item["task"],
            "required_relevant_files": item["required_files"],
            "required_relevant_symbols": item["required_symbols"],
            "irrelevant_distractors": item["distractors"],
            "expect_abstain": bool(item.get("expect_abstain", False)),
            "expected_limitations": item["expected_limitations"],
            "ground_truth_provenance": "independent_disk_verified_v0.11.0",
        }
        if item["split"] == "dev":
            dev.append(enriched)
        else:
            held_out.append(enriched)
    return dev, held_out


def main() -> int:
    dev, held_out = build_tasks()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "dev_tasks.jsonl").write_text(
        "\n".join(json.dumps(t, ensure_ascii=False) for t in dev) + "\n",
        encoding="utf-8",
    )
    (OUT_DIR / "held_out_tasks.jsonl").write_text(
        "\n".join(json.dumps(t, ensure_ascii=False) for t in held_out) + "\n",
        encoding="utf-8",
    )
    print(f"Verified and wrote {len(dev)} dev tasks and {len(held_out)} held-out tasks (total={len(dev) + len(held_out)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
