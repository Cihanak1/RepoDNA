# RepoDNA v0.10.0 — Duplicate / Clone Detection Engine

Implementation: `backend/repodna/quality/duplicates.py`

## Methodology (`winnowing_exact_verified_v1`)

RepoDNA detects both **Type-1 (Exact)** and **Type-2 (Normalized Identifier/Literal)** structural clones across all supported languages:

1. **AST / Lexical Tokenization**: Comments and trivia are stripped. For Type-2 normalization, user identifiers are mapped to `$ID` and literals to `$LIT` while preserving keywords and structural punctuation.
2. **Winnowing k-gram Fingerprinting**: Sliding `k`-token windows are hashed and winnowed to build a bounded inverted index of candidate locations.
3. **Exact Sequence Verification**: Every candidate pair is verified against the exact normalized token slice before emission, eliminating hash-collision false positives.
4. **Generated-Code & Noise Exclusions**: `*.Designer.cs`, `*.g.cs`, `*.generated.*`, lockfiles, and minified assets are excluded by default so WinForms designer boilerplate or generated protobuf code does not flood clone reports.

## Bounded Resource Guarantees

- Bucket fan-out is capped at `_MAX_BUCKET_SIZE = 40` locations per fingerprint.
- Verified clone groups are capped at `_MAX_VERIFIED_GROUPS = 150`.
- Whenever either bound triggers on a repetitive codebase, `incomplete_coverage=True` is explicitly set and surfaced in JSON/UI/API/MCP outputs.
