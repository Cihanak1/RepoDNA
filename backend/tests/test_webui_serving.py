"""Tests for bundled production Workstation UI serving and path containment (v0.14.0)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from repodna.api.app import app


def test_root_serves_workstation_ui_or_status_and_blocks_asset_traversal() -> None:
    client = TestClient(app)

    # Health endpoint remains unaffected
    health = client.get("/api/health")
    assert health.status_code == 200

    # Root serves built HTML when frontend/dist or repodna/webui exists
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    if "text/html" in root_resp.headers.get("content-type", ""):
        assert '<div id="root">' in root_resp.text

    # Asset path traversal must never succeed
    trav = client.get("/assets/../../pyproject.toml")
    assert trav.status_code in (400, 404)
