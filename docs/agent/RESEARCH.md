# RepoDNA v0.11.0 — Technical Field Research

This document synthesizes industry research, protocol specifications, dependency evaluations, and architectural design decisions for **RepoDNA v0.11.0 — AI Agent Intelligence**.

---

## 1. Repository Mapping & Graph-Based Relevance

### 1.1 Aider Repository Map
- **Mechanism:** Tree-sitter extracts symbol definitions and references per file; files and cross-file references form a directed graph; **Personalized PageRank (PPR)** biases structural importance toward active/seed files; a token-budgeted packing algorithm renders elided symbol signatures rather than full function bodies.
- **Lessons for RepoDNA:**
  - Never dump raw source bodies by default; prioritize public signatures, source ranges, and evidence IDs.
  - Pure global PageRank over-promotes generic architectural hubs (e.g., logging, shared schemas) regardless of task relevance. RepoDNA mitigates this via **task-seeded bounded Personalized PageRank** combined with **hub-damping** so task-unrelated hubs do not dominate results.
  - Verified AST reference edges and candidate heuristic edges must carry distinct weights (`verified > candidate`).

### 1.2 Agentless (OpenAutoCoder) Hierarchical Localization
- **Mechanism:** Coarse-to-fine deterministic pipeline (`File-level -> Class/Function-level -> Edit-location-level`) avoids unfocused multi-turn agent wandering and lowers token usage.
- **Lessons for RepoDNA:**
  - Support **progressive context disclosure**: initial `task_context` returns ranked modules, symbol signatures, and evidence pointers; follow-up `expand_context` fetches bounded detail for specific symbols, files, dependency paths, findings, or evidence IDs.
  - Because top-down filtering alone can miss cross-module dependencies, RepoDNA combines lexical/BM25 + exact symbol/path matching + bounded graph propagation.

### 1.3 SCIP & Tree-sitter
- **SCIP** provides compiler-grade semantic indexes (exact cross-file type/def/ref resolution), whereas **Tree-sitter** provides fast, zero-build, multi-language concrete syntax trees without executing repository build scripts.
- **Boundary:** RepoDNA strictly adheres to **zero-execution local-first static analysis**. Therefore, RepoDNA uses Tree-sitter ASTs + static import/reference resolvers and explicitly discloses coverage levels (`FULL_AST`, `PARTIAL_STATIC`, `UNSUPPORTED`) rather than claiming compiler-grade semantic resolution.

---

## 2. Hybrid Lexical + Structural Search (BM25 + Graph)

- **Identifier-Aware BM25:** Standard whitespace tokenization fails on code (`camelCase`, `PascalCase`, `snake_case`, dotted qualified names, file paths). Splitting identifiers + Unicode normalization (preserving Turkish diacritics and ASCII-folded equivalents) enables accurate BM25 IDF weighting over repository symbols and file paths.
- **Misleading Comment Guard:** Comment and docstring matches must never outrank verified AST symbol definitions or exact file paths.
- **Deterministic Tie-Breaking:** Equal relevance scores break deterministically by `(exact_symbol_match, verified_evidence_count, file_id)` so rankings are reproducible across runs and platforms.
- **Bounded Graph Expansion:** Enforcing strict `max_hops` (default 2, absolute cap 4) and `max_graph_nodes` prevents runaway traversal on large monorepos.

---

## 3. Tokenization & Budget Accounting

### 3.1 Exact vs. Estimated Tokenization
- **`tiktoken` (MIT license):** Fast Rust-backed BPE tokenizer for OpenAI encodings (`cl100k_base`, `o200k_base`).
  - *Caveat 1:* Exact **only** for models that actually use that specific BPE encoding. It is an **estimate** for models with different or unavailable tokenizers (e.g., Neon Argon, Claude, Gemini).
  - *Caveat 2:* On first run without cached vocab files, `tiktoken` attempts to download BPE merge tables over HTTPS. In offline / air-gapped / local-first environments, RepoDNA must never fail or silently hang — it falls back cleanly to a deterministic conservative character/code estimator.
- **Hugging Face `tokenizers` (Apache-2.0):** Requires downloading model-specific `tokenizer.json` files; heavy installation footprint for a zero-config local CLI. Not added as a mandatory dependency.
- **RepoDNA Policy:**
  - Separate `exact_or_estimated` (`exact` only when a verified tokenizer matching the requested encoding is loaded locally without network failure; `estimated` otherwise).
  - Apply a conservative safety margin (`10%` default) for estimated tokenizers.
  - Count tokens on the **final serialized payload**, and explicitly distinguish payload tokens from MCP JSON-RPC envelope and tool discovery schema overhead.
  - If the minimum valid response envelope exceeds the requested budget (e.g., 32 tokens), report `budget_compliant: false` and `required_minimum_budget` honestly — never fabricate compliance.

---

## 4. Model Context Protocol (MCP) & Security

### 4.1 Protocol Version & SDK Audit
- Installed `mcp` Python SDK: **`2.3.0`** (`LATEST_PROTOCOL_VERSION = 2026-07-28`).
- `mcp.types.ToolAnnotations` supports `title`, `read_only_hint`, `destructive_hint`, `idempotent_hint`, `open_world_hint`.
- RepoDNA's stdio fallback supports `2024-11-05` and negotiates protocol version cleanly with clients.
- **Tool Discovery Overhead:** Baseline 34 tools serialize to **16,540 bytes** (~4,135 heuristic tokens) on `tools/list`. Adding opt-in tool profiles (`minimal`, `architecture`, `code-intelligence`, `full`) lets clients reduce schema overhead while preserving full backward compatibility by default.

### 4.2 Prompt Injection & Agent Trust Boundaries
- **Threat Model:** Repository files (READMEs, comments, strings, fake `SKILL.md`, malicious unified diffs) are **untrusted data**.
- **Defenses:**
  1. Explicit untrusted-data framing in context packs (`untrusted_data_notice` + structural separation of system metadata vs. repository content).
  2. Heuristic prompt-injection sanitization & flagging (explicitly documented as **defense-in-depth, not a complete mitigation**).
  3. Zero execution of repository code, build hooks, git apply, or shell commands.
  4. Secret redaction across all agent outputs, evidence snippets, patch reports, and telemetry, with explicit provenance notation when content is redacted.
  5. Repository-bound, snapshot-bound continuation cursors to prevent cross-repository or stale-snapshot replay.
  6. `ToolAnnotations` (`readOnlyHint: true`, `openWorldHint: false`) set honestly and documented as advisory hints, not security enforcement.

---

## 5. Coding Benchmarks & Evaluation Fairness

- **SWE-bench / OpenAI Evaluation Insights:**
  - Benchmark contamination, flawed unit tests, and non-comparable baselines can distort coding agent scores.
  - **Retrieval localization != end-to-end SWE-bench task resolution.** RepoDNA v0.11.0 measures deterministic retrieval & context-packing metrics (`File Recall@K`, `Symbol Recall@K`, `Precision@K`, `MRR`, `nDCG`, evidence coverage, abstention accuracy, false verified evidence rate, budget compliance, latency) across a **dev/tuning split** and a **strictly held-out evaluation split**.
  - External AI agent A/B evaluation is only reported if real isolated runs are executed; otherwise explicitly reported as `NOT VERIFIED — external agent evaluation unavailable`.

---

## 6. Dependency Evaluation

| Dependency | License | Status | Platform | Decision |
| :--- | :--- | :--- | :--- | :--- |
| Existing core (`fastapi`, `pydantic`, `tree-sitter*`, `mcp`, `PyYAML`, `pathspec`, `watchfiles`) | MIT / Apache-2.0 / BSD | Active | Win/Linux/macOS | Keep unchanged |
| `tiktoken` | MIT | Active | Win/Linux/macOS | **Optional extra** (`repodna[tokenizer]`); offline-safe fallback if unavailable or uncached |
| `sqlite3` (stdlib) | PSF | Built-in | Win/Linux/macOS | Reuse existing WAL + cross-process lock protocol for optional bounded agent sessions |
| `difflib` / custom bounded unified-diff parser | PSF / MIT | Built-in | Win/Linux/macOS | Pure Python read-only parser; zero external `git apply` execution |
| External LLM SDKs (`openai`, `anthropic`, `google-genai`) | Various | — | — | **Not required**; RepoDNA remains 100% deterministic and local-first without LLM API keys |
