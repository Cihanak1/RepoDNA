# Bounded SSRF-Safe API Contract Intelligence (`contracts.py`)

## Supported Formats

- **OpenAPI 3.0.x & 3.1.x**: Full bounded structural parsing (paths, methods, operation IDs, required/optional parameters, request body properties/enums, response statuses/properties/enums, security schemes).
- **Protobuf / AsyncAPI / GraphQL**: Disclosed honestly as `PARTIAL` / `UNSUPPORTED` where full parser semantics are not present (zero fake regex-only compatibility claims).

## Security Controls

- **Remote `$ref` Blocked by Default**: `http://` and `https://` schema references are never fetched (SSRF prevention) and are disclosed in `limitations`.
- **Local `$ref` Containment**: Local file references cannot escape authorized repository/workspace roots.
- **Cycle & Size Bounds**: Circular `$ref` schemas terminate safely via visited-set cycle detection and max recursion depth; oversized documents are rejected.
