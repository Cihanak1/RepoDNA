# Cross-Repository Change Impact (`impact.py`)

Propagates change impact from a modified repository/contract across the workspace dependency graph:
- **Impact Levels**: `DIRECT_VERIFIED`, `TRANSITIVE_VERIFIED`, `DIRECT_CANDIDATE`, `TRANSITIVE_CANDIDATE`, `UNKNOWN`.
- **Bounded Traversal**: Strictly capped by `max_impact_hops` and `max_impact_nodes` with cycle visited-set tracking (no infinite loops on cyclic graphs).
- **Cross-Repository Impact ≠ Runtime Failure**: Static dependency edges identify candidate affected repositories and symbols for verification; they do not prove runtime breakage.
