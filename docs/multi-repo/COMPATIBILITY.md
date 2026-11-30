# Variance-Aware Structural Compatibility (`compatibility.py`)

Compares before/after OpenAPI contracts with producer/consumer variance semantics:
- **Contravariant (Requests)**: New required parameter/property, restricted request enum, or incompatible type → `BREAKING`. Optional request property addition → `NON_BREAKING`.
- **Covariant (Responses)**: Removed endpoint/method, removed response status, removed response property → `BREAKING`. Response enum expansion → `POTENTIALLY_BREAKING` (risk for exhaustive clients).

> **Structural Compatibility ≠ Runtime Compatibility**: `BREAKING` indicates a structural contract violation under supported rules, not guaranteed production runtime failure. Unsupported schema constructs produce `UNKNOWN`.
