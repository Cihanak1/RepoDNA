"""Backend API contract & integration regression tests for the RepoDNA VS Code extension.

Verifies every HTTP method + /api/... path referenced in extensions/vscode/src/{extension,backend}.ts
against the real FastAPI OpenAPI schema and executes live TestClient round-trips matching the
exact payloads sent by the extension.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from repodna.api.app import app

REPO_ROOT = Path(__file__).resolve().parents[2]
EXT_SRC_DIR = REPO_ROOT / "extensions" / "vscode" / "src"

# Matches template literal URLs like `${url}/api/scan` or `${backendManager.url}/api/analyses/${encodeURIComponent(st.analysisId)}/agent/context`
URL_CALL_RE = re.compile(
    r"`\$\{[^}]+\}(/api/[^`\"']+)`",
)


def _normalize_ts_api_path(raw_path: str) -> str:
    """Strip query strings and normalize dynamic TS interpolations to OpenAPI param placeholders."""
    path_only = raw_path.split("?", 1)[0]
    # Replace `${...}` segments with `{param}` wildcard marker
    return re.sub(r"\$\{[^}]+\}", "{param}", path_only)


def _normalize_openapi_path(openapi_path: str) -> str:
    """Normalize FastAPI OpenAPI `{analysis_id}` / `{session_id}` params to `{param}`."""
    return re.sub(r"\{[^}]+\}", "{param}", openapi_path)


def _extract_extension_api_calls() -> list[tuple[str, str, str]]:
    """Extract (file, method, normalized_path) for every /api/ call in extension.ts & backend.ts."""
    calls: list[tuple[str, str, str]] = []
    for filename in ("extension.ts", "backend.ts"):
        text = (EXT_SRC_DIR / filename).read_text(encoding="utf-8")
        for match in URL_CALL_RE.finditer(text):
            raw_path = match.group(1)
            norm_path = _normalize_ts_api_path(raw_path)
            # Inspect the following 180 chars of the fetch call to determine explicit HTTP method
            window = text[match.end() : match.end() + 180]
            m = re.search(r"method:\s*['\"](GET|POST|PUT|DELETE|PATCH)['\"]", window)
            method = m.group(1).upper() if m else "GET"
            calls.append((filename, method, norm_path))
    return calls


def _openapi_method_paths() -> set[tuple[str, str]]:
    schema = app.openapi()
    pairs: set[tuple[str, str]] = set()
    for path, methods in schema.get("paths", {}).items():
        norm = _normalize_openapi_path(path)
        for method in methods:
            if method.lower() in {"get", "post", "put", "delete", "patch"}:
                pairs.add((method.upper(), norm))
    return pairs


def test_all_vscode_extension_endpoints_exist_in_fastapi_openapi() -> None:
    openapi_pairs = _openapi_method_paths()
    ext_calls = _extract_extension_api_calls()
    assert len(ext_calls) >= 10, f"Expected >= 10 extension API calls, found {len(ext_calls)}"

    missing: list[tuple[str, str, str]] = []
    for filename, method, norm_path in ext_calls:
        if (method, norm_path) not in openapi_pairs:
            missing.append((filename, method, norm_path))

    assert not missing, f"VS Code extension calls unsupported backend endpoints: {missing}"


def test_legacy_broken_analyze_endpoint_is_caught_by_contract_check() -> None:
    """Demonstrates that the original v1.0.1 POST /api/analyze defect is caught."""
    openapi_pairs = _openapi_method_paths()
    assert ("POST", "/api/analyze") not in openapi_pairs
    assert ("POST", "/api/scan") in openapi_pairs

    ext_calls = _extract_extension_api_calls()
    assert all(path != "/api/analyze" for _, _, path in ext_calls)
    assert any(method == "POST" and path == "/api/scan" for _, method, path in ext_calls)


def test_vscode_extension_end_to_end_backend_roundtrip(tmp_path: Path, monkeypatch) -> None:
    """Exercises the real FastAPI endpoints used by all VS Code extension commands."""
    demo_repo = tmp_path / "demo_repo"
    demo_repo.mkdir()
    (demo_repo / "app.py").write_text(
        "def compute(x: int) -> int:\n    return x * 2\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("REPODNA_ALLOWED_ROOTS", str(demo_repo))

    client = TestClient(app, base_url="http://127.0.0.1:8000")

    # 1. Original broken endpoint must return 404
    bad_resp = client.post(
        "/api/analyze",
        json={"source_type": "local", "target": str(demo_repo), "use_cache": True},
    )
    assert bad_resp.status_code == 404

    # 2. Handshake + Doctor
    hs = client.get("/api/ecosystem/handshake?client_protocol=1.0")
    assert hs.status_code == 200
    assert hs.json()["mcp_tool_count"] == 47
    assert client.get("/api/ecosystem/doctor").status_code == 200

    # 3. POST /api/scan (repodna.analyzeWorkspace / repodna.refreshAnalysis)
    scan = client.post(
        "/api/scan",
        json={"source_type": "local", "target": str(demo_repo), "use_cache": True},
    )
    assert scan.status_code == 200
    analysis_id = scan.json().get("analysis_id")
    assert isinstance(analysis_id, str) and len(analysis_id) > 0

    # 4. Dependent endpoints using analysis_id
    assert client.get(f"/api/analyses/{analysis_id}/findings?limit=200").status_code == 200
    assert (
        client.post(
            f"/api/analyses/{analysis_id}/agent/context",
            json={"task": "Inspect compute function", "token_budget": 2048},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/analyses/{analysis_id}/agent/preflight",
            json={"intended_files": ["app.py"]},
        ).status_code
        == 200
    )
    assert client.post(f"/api/analyses/{analysis_id}/agent/postflight", json={}).status_code == 200

    # 5. Live monitoring session lifecycle
    live = client.post("/api/live/sessions", json={"target": str(demo_repo)})
    assert live.status_code in (200, 201)
    sid = live.json()["session_id"]
    assert client.post(f"/api/live/sessions/{sid}/pause").status_code == 200
    assert client.delete(f"/api/live/sessions/{sid}").status_code == 200
