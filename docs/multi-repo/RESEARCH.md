# RepoDNA v0.13.0 — Multi-Repository Technical Field Research

## Reference Standards & Architectural Lessons

1. **Backstage Software Catalog**: Separates logical entity identity (`kind:namespace/name`) from source location and repository checkout. RepoDNA adopts explicit `Workspace` / `Repository` / `Service` / `Package` / `Contract` separation without introducing runtime orchestration or database servers.
2. **Sourcegraph SCIP & Package URL (`purl`)**: Cross-repository symbol resolution requires `(ecosystem, package_name, version, repo_id, snapshot_id, symbol_id)`. Symbol name equality across repositories is never sufficient evidence of a dependency edge.
3. **Nx Project Graph & Bazel Query**: Distinguishes explicit project references (`ProjectReference`, workspace globs, `go.mod` `replace`, `Cargo.toml` path deps) from external registry dependencies and caches per-node outputs so untouched repositories are not reparsed.
4. **OpenAPI 3.0 / 3.1 Structural Compatibility & Producer/Consumer Variance**:
   - **Contravariant (Request inputs):** Adding a required request parameter/property, restricting an enum, or narrowing a type is `BREAKING`. Adding an optional request property is `NON_BREAKING`.
   - **Covariant (Response outputs):** Removing a response property, removing a response status code, or changing a response property type incompatibly is `BREAKING`. Expanding a response enum is `POTENTIALLY_BREAKING` for exhaustive clients.
   - **Security Hardening:** Remote `$ref` resolution (`http://`, `https://`) is disabled by default (SSRF prevention); local `$ref` is strictly contained within authorized workspace root; recursive `$ref` cycles are bounded via visited-set cycle detection and max recursion depth.
5. **Ecosystem-Specific Version Semantics**:
   - Python PEP 440 (`packaging.specifiers` / bounded evaluator), npm semver (`^`, `~`, `>=`, ranges), Cargo semver, Go module versions, NuGet/Maven ranges. Unsupported constraint expressions MUST return `CONSTRAINT_UNSUPPORTED` rather than fabricating compatibility.
6. **Static Service Topology (FastAPI, Flask, Express, ASP.NET Core, Spring, Go, Docker Compose, Kubernetes)**:
   - Static decorators/attributes and static YAML manifests provide structural signals only — never runtime network traffic proof. All inferred links carry explicit `VERIFIED` vs `CANDIDATE` vs `UNKNOWN` status and evidence citations.

## Dependency Evaluation

- **Zero new heavyweight third-party runtime dependencies required.** RepoDNA already includes `pydantic`, `pyyaml`, `packaging` (or stdlib), `tree-sitter-*`, `fastapi`, and `sqlite3`. Keeping zero new unvetted dependencies preserves fast cross-platform install, MIT license hygiene, and minimal supply-chain surface.
