# Declarative Plugin SDK (`backend/repodna/plugins/`, `sdk/`)

RepoDNA's Plugin SDK is **100% declarative and zero-execution**. Plugins are pure YAML or JSON rule packs validated against JSON Schema `1.0` (`sdk/declarative-plugin-schema-v1.json`). RepoDNA never imports Python plugin code or runs shell commands.

## Supported Rule Kinds (8)

1. `prohibited_dependency_direction`
2. `forbidden_import`
3. `required_boundary`
4. `naming_convention`
5. `symbol_visibility`
6. `complexity_threshold`
7. `prohibited_ast_construct`
8. `test_relationship`

## Security & Resource Bounds

- **Executable Keys Blocked**: `entrypoint`, `python_module`, `script`, `command`, `exec`, `shell`, `eval`, `python`, `hook` are explicitly rejected (`EXECUTABLE_PLUGIN_DISALLOWED`).
- **ReDoS Protection**: Nested quantifiers, quantified alternations, backreferences, and oversized repetitions are rejected (`UNSAFE_REDOS_REGEX`).
- **Bounds**: Max manifest size `256 KiB`, max YAML nesting depth `16`, max `100` rules per pack, max `200` findings per rule, max `5000 ms` total evaluation budget.
- **Path Containment**: Manifests loaded with `repo_root` cannot escape the repository directory (`PATH_OUTSIDE_REPO`).
- **Deterministic Cache Identity**: `compute_plugins_fingerprint()` hashes active manifests into a SHA-256 digest so editing any rule invalidates cached results.

## CLI Commands

```bash
repodna plugin validate examples/plugins/layered-architecture.yml
repodna plugin inspect examples/plugins/layered-architecture.yml --format json
repodna plugin list .
repodna plugin test examples/plugins/python-maintainability.yml .
repodna plugin schema
```

## Official Example Packs (`examples/plugins/`)

- `layered-architecture.yml`
- `csharp-winforms-quality.yml`
- `python-maintainability.yml`
- `typescript-dependency-rules.yml`
