# Token Budgeting & Tokenizer Semantics

## 1. Exact vs. Estimated Tokenization (`repodna/agent/token_budget.py`)

RepoDNA strictly distinguishes **EXACT** vs. **ESTIMATED** token counts:
- **Exact (`exact_or_estimated = "exact"`):** Used **only** when `tiktoken` is locally installed with its BPE vocabulary available offline AND the caller's `target_model` genuinely uses that encoding (`cl100k_base` / `o200k_base` for OpenAI GPT-4 / GPT-4o / o1 / o3 models).
- **Estimated (`exact_or_estimated = "estimated"`):** Used whenever `tiktoken` is unavailable or whenever `target_model` uses a different/unavailable tokenizer (including Neon Argon, Gemini, Claude, or `generic`). Estimated counts apply a conservative **10% safety margin** during packing.
- **Payload vs. Billing Tokens:** `counted_tokens` measures the **serialized context payload only** (`budget_scope = "serialized_payload_only"`). It explicitly excludes MCP JSON-RPC envelopes, `tools/list` schema discovery overhead, and LLM provider billing token usage.

## 2. Budget Levels & Small-Budget Honesty

Supported standard presets: `256`, `512`, `1,024`, `2,048`, `4,096`, `8,192`, `16,384` tokens, plus configurable custom budgets bounded to `[64, 65536]`.

If the minimum valid response envelope exceeds the requested budget (e.g., 64 tokens), RepoDNA NEVER fabricates compliance: it sets `budget_compliant = false` and reports `required_minimum_budget` honestly.
