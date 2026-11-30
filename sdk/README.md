# RepoDNA Declarative Plugin SDK (v1.0)

RepoDNA v0.12.0 introduces a **zero-execution, declarative rule pack SDK** so engineering teams can author custom architecture, dependency, complexity, naming, visibility, and static test-relationship rules in typed YAML/JSON without ever executing untrusted plugin code.

## Quickstart

```bash
# 1. Validate a rule pack manifest
repodna plugin validate examples/plugins/layered-architecture.yml

# 2. Inspect rules and deterministic cache fingerprint
repodna plugin inspect examples/plugins/python-maintainability.yml

# 3. Test a rule pack against a repository
repodna plugin test examples/plugins/python-maintainability.yml --target .

# 4. Export the official JSON Schema v1.0
repodna plugin schema > declarative-plugin-schema-v1.json
```

## Security Model

- **Zero Execution:** Declarative manifests never import Python modules, run `eval`/`exec`, or invoke shell commands.
- **ReDoS Guard:** Nested quantifiers (`(a+)+`), quantified alternations, backreferences, and overly long regexes (`>160` chars) are rejected at validation time.
- **Bounded Resources:** Max manifest size `256 KB`, max `50` rules/pack, max `200` findings/rule, max `5,000 ms` total evaluation time, and strict repository-root path containment.
- **Cache Fingerprint Invalidation:** `compute_plugins_fingerprint()` ensures any rule edit invalidates cached plugin results deterministically.
