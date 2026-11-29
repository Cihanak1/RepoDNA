# RepoDNA v0.11.0 — Evaluation Dataset & Methodology

## 1. Dataset Composition (`benchmarks/agent_intelligence/`)

- **Total Tasks:** `104` independently verified tasks across **11 repositories** (`RepoDNA`, `psf/requests`, `pallets/flask`, `colinhacks/zod`, `expressjs/express`, `go-chi/chi`, `BurntSushi/ripgrep`, `DapperLib/Dapper`, `google/gson`, `jqlang/jq`, `fmtlib/fmt`).
- **Splits:**
  - `dev_tasks.jsonl`: `52` development/tuning tasks (`50` positive, `2` negative)
  - `held_out_tasks.jsonl`: `52` strictly held-out evaluation tasks (`41` positive, `11` negative)
- **Languages Covered:** Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, C++, plus bilingual English & Turkish task queries.
- **Categories Covered:** Exact symbol localization, bug investigation, cross-module feature localization, architecture constraint discovery, static test relationship discovery, multi-file dependency tracing, quality finding retrieval, ambiguous symbol tasks, negative/unanswerable tasks, stale evidence tasks, change impact tasks, Turkish-language tasks, C#, Java, and C/C++.

## 2. Ground-Truth Independence & Contamination Guard

- Ground-truth `required_relevant_files` and `required_relevant_symbols` were authored independently from repository structure and verified directly on disk at each repository's immutable Git commit SHA (`build_dataset.py`), **never** generated from the retrieval engine under evaluation.
- Held-out tasks were never used for keyword or weight tuning; the only refinement (`localization.py` excluding the repository's own name from domain anchors) was motivated by the dev split (`0/2` abstention) and evaluated cleanly on the held-out split.

## 3. External Agent A/B Evaluation Status

- **Status:** `NOT VERIFIED — external agent evaluation unavailable`
- Retrieval localization metrics (`File Recall@5`, `Symbol Recall@5`, `MRR`, `nDCG@5`) measure deterministic repository localization and context compilation, **not** end-to-end SWE-bench task resolution.
