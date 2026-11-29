# RepoDNA v0.11.0 — Retrieval, Token Efficiency & Latency Benchmarks

Raw machine-readable results: [`benchmarks/results/v011_agent_intelligence_benchmarks.json`](../../benchmarks/results/v011_agent_intelligence_benchmarks.json)

**Tokenizer:** `heuristic_code_v1` (`v0.11.0`, `exact_or_estimated = estimated`, `safety_margin_pct = 10.0%`). Payload token counts measure serialized context payloads only and exclude LLM provider billing token usage and per-call MCP envelope overhead.

## 1. Held-Out Split Results (`52` tasks: `41` positive, `11` negative across `11` repos)

| Baseline | File Recall@5 | Precision@5 | MRR | nDCG@5 | Abstention Accuracy |
| :--- | ---: | ---: | ---: | ---: | ---: |
| A. Naive File-Order | `0.00%` | `0.00%` | `0.0000` | `0.0000` | `0.00%` (0/11) |
| B. Realistic Lexical | `81.71%` | `17.07%` | `0.6593` | `0.6993` | `0.00%` (0/11) |
| C. v0.10.0 Context Builder | `89.02%` | `18.66%` | `0.8211` | `0.8343` | `9.09%` (1/11) |
| **D. v0.11.0 Agent Intelligence** | **`92.68%`** | **`19.51%`** | **`0.8280`** | **`0.8545`** | **`54.55%` (6/11)** |

- **v0.11.0 Symbol Recall@5 (Held-Out):** **`95.24%`**
- **v0.11.0 Evidence Coverage:** **`95.12%`** | **False Verified Evidence Rate:** **`0.00%`**

## 2. Dev Split Results (`52` tasks: `50` positive, `2` negative)

| Baseline | File Recall@5 | Precision@5 | MRR | nDCG@5 | Abstention Accuracy |
| :--- | ---: | ---: | ---: | ---: | ---: |
| A. Naive File-Order | `0.00%` | `0.00%` | `0.0000` | `0.0000` | `0.00%` (0/2) |
| B. Realistic Lexical | `81.00%` | `16.40%` | `0.6473` | `0.6873` | `0.00%` (0/2) |
| C. v0.10.0 Context Builder | `86.00%` | `20.20%` | `0.7507` | `0.7785` | `0.00%` (0/2) |
| **D. v0.11.0 Agent Intelligence** | **`87.00%`** | **`17.87%`** | **`0.8400`** | **`0.8456`** | **`50.00%` (1/2)** |

## 3. Token Budget Compliance & Delta Savings

| Requested Budget | Compliance Rate | Avg Counted Payload Tokens | Avg Completeness |
| ---: | ---: | ---: | ---: |
| `512` | `100.0%` | `350.4` | `0.008` |
| `1,024` | `100.0%` | `846.9` | `0.077` |
| `2,048` | `100.0%` | `1,925.9` | `0.265` |
| `4,096` | `100.0%` | `4,051.2` | `0.704` |
| `8,192` | `100.0%` | `5,373.1` | `1.000` |

- **v0.10.0 vs. v0.11.0 Payload Size (Held-Out, 2,048 budget):** `2,100.3` → **`1,677.7` tokens** (`-20.1%`, while increasing File Recall@5 from `89.02%` to `92.68%`).
- **Acknowledged Delta Pack Savings (Held-Out unchanged follow-up):** `2,079.0` → **`93.3` tokens** (`-95.5%` repeated payload tokens avoided; excludes MCP protocol framing).
- **MCP Tool Discovery Overhead:** `full` profile (42 tools) = `25,817` bytes vs. opt-in `minimal` profile (9 tools) = `5,928` bytes (`-77.0%`).

## 4. Latency & Memory

- **Held-Out Retrieval Latency:** P50 = **`54.99 ms`**, P95 = **`149.38 ms`**
- **Held-Out Context Compilation Latency:** P50 = **`65.33 ms`**, P95 = **`152.27 ms`**
- **Peak RSS (all 11 repositories simultaneously indexed in memory):** **`573.86 MB`**
- **External Agent A/B Evaluation:** `NOT VERIFIED — external agent evaluation unavailable`
