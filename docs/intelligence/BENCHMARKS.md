# RepoDNA v0.10.0 — Deep Code Intelligence Benchmarks

Raw measurement artifact: [`benchmarks/results/v010_intelligence_benchmarks.json`](../../benchmarks/results/v010_intelligence_benchmarks.json)  
Benchmark runner: [`benchmarks/run_v010_intelligence_benchmarks.py`](../../benchmarks/run_v010_intelligence_benchmarks.py)

## Hardware & Environment

- **OS**: Windows 11 (`Windows-11-10.0.26300-SP0`)
- **Python**: `3.12.10`
- **CPU Cores**: `16`
- **Peak RSS across all 11 repositories**: `322.78 MB`
- **Zero-Execution Guarantee**: All external repositories were shallow-cloned with `core.symlinks=false` and `core.hooksPath=/dev/null`; no target code, compiler, or build tool was executed.

## 11-Repository Multilingual Benchmark Matrix

| Repository | Primary Language | Git SHA (short) | Files | LOC | Core Scan (ms) | Quality Cold (ms) | Quality Warm (ms) | Warm Speedup | Cache Hit | Symbols | Clone Groups | Findings |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: |
| `RepoDNA` | Python / TS | `9daff45` | 283 | 68,996 | 1,076.45 | 4,639.56 | 27.55 | **168.4x** | Yes | 1,369 | 150* | 652 |
| `psf/requests` | Python | `3c7baaa` | 123 | 14,660 | 581.65 | 811.44 | 13.24 | **61.3x** | Yes | 846 | 69 | 113 |
| `pallets/flask` | Python | `49943b5` | 225 | 25,359 | 872.75 | 1,237.36 | 20.61 | **60.0x** | Yes | 2,120 | 150* | 196 |
| `colinhacks/zod` | TypeScript | `19c40d2` | 641 | 124,857 | 2,585.66 | 8,091.45 | 26.47 | **305.7x** | Yes | 1,932 | 150* | 388 |
| `expressjs/express` | JavaScript | `43fca52` | 194 | 20,640 | 1,167.14 | 1,318.44 | 9.35 | **141.0x** | Yes | 125 | 150* | 156 |
| `go-chi/chi` | Go | `c64ed7d` | 110 | 10,977 | 631.28 | 749.59 | 10.11 | **74.1x** | Yes | 428 | 150* | 193 |
| `BurntSushi/ripgrep` | Rust | `3e85c6c` | 221 | 59,537 | 1,349.11 | 2,331.47 | 9.52 | **244.9x** | Yes | 435 | 150* | 209 |
| `DapperLib/Dapper` | **C#** | `b5e17f9` | 230 | 24,315 | 1,235.38 | 2,469.86 | 21.79 | **113.3x** | Yes | 1,904 | 150* | 308 |
| `google/gson` | **Java** | `2bc8b5e` | 317 | 45,022 | 1,894.85 | 3,911.54 | 35.63 | **109.8x** | Yes | 3,516 | 150* | 282 |
| `jqlang/jq` | **C** | `5c001b1` | 397 | 57,592 | 1,656.48 | 2,006.88 | 19.47 | **103.1x** | Yes | 723 | 150* | 381 |
| `fmtlib/fmt` | **C++** | `eff23ba` | 147 | 61,909 | 1,256.10 | 4,304.25 | 39.92 | **107.8x** | Yes | 4,625 | 150* | 279 |

`*` Indicates `duplicates_incomplete=true` (bounded `_MAX_VERIFIED_GROUPS=150` cap triggered cleanly and disclosed).
