# Static Service Catalog (`services.py`)

Catalogs service candidates purely from static AST/source patterns and YAML metadata:
- FastAPI / Flask route decorators, Express routes, ASP.NET Core attributes, Spring annotations, Go HTTP handlers, OpenAPI specs, Docker Compose, and Kubernetes manifests.

## Explicit Boundaries

- **Static Relationship ≠ Runtime Network Traffic**: RepoDNA never starts services, never runs `docker compose up` or `kubectl`, and never sends network discovery requests.
- Dynamic route construction and runtime service mesh routing are explicitly disclosed as static analysis limitations.
