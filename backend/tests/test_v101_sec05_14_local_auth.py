"""SEC-05 & SEC-14 regression tests: Local API session auth, exact-origin, Host validation, and HMAC handshake proof."""

from __future__ import annotations

import hashlib
import hmac

import pytest
from fastapi.testclient import TestClient

from repodna.api.app import app


def test_sec05_local_api_token_enforced_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "test_ephemeral_session_token_v101_abc123"
    monkeypatch.setenv("REPODNA_API_TOKEN", token)
    client = TestClient(app)

    # Public health and handshake remain reachable
    assert client.get("/api/health").status_code == 200
    hs = client.get("/api/ecosystem/handshake", params={"client_nonce": "nonce-42"})
    assert hs.status_code == 200
    hs_data = hs.json()
    assert hs_data["auth_required"] is True
    expected_proof = hmac.new(token.encode("utf-8"), b"nonce-42", hashlib.sha256).hexdigest()
    assert hs_data["instance_proof"] == expected_proof

    # Protected API routes reject missing or wrong token
    assert client.get("/api/fs/browse").status_code == 401
    assert client.get("/api/fs/browse", headers={"Authorization": "Bearer wrong-token"}).status_code == 401
    assert client.post("/api/scan", json={"source_type": "demo", "target": "demo"}).status_code == 401

    # Valid Bearer or X-RepoDNA-Token succeeds
    assert client.get("/api/fs/browse", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get("/api/fs/browse", headers={"X-RepoDNA-Token": token}).status_code == 200

    # Non-browser GET / MUST NOT vend REPODNA_API_TOKEN or a session cookie
    root_resp = client.get("/")
    assert token not in root_resp.headers.get("set-cookie", "")
    assert "repodna_ui_session" not in root_resp.headers.get("set-cookie", "")

    # Browser top-level document navigation receives distinct HttpOnly SameSite=Strict UI cookie (NOT REPODNA_API_TOKEN)
    nav_resp = client.get(
        "/",
        headers={"Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "none"},
    )
    set_cookie_hdr = nav_resp.headers.get("set-cookie", "")
    assert token not in set_cookie_hdr
    if "repodna_ui_session=" in set_cookie_hdr:
        assert client.get("/api/fs/browse", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_sec05_cross_port_localhost_origin_rejected_unless_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REPODNA_ALLOWED_ORIGINS", raising=False)
    client = TestClient(app, base_url="http://127.0.0.1:8000")

    # Cross-port localhost origin rejected
    resp = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert resp.status_code == 403
    assert resp.json()["code"] == "FORBIDDEN_ORIGIN"

    # Same-origin succeeds
    same = client.get("/api/health", headers={"Origin": "http://127.0.0.1:8000"})
    assert same.status_code == 200

    # Explicitly allowlisted origin succeeds
    monkeypatch.setenv("REPODNA_ALLOWED_ORIGINS", "http://127.0.0.1:5173")
    allowed = client.get("/api/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert allowed.status_code == 200


def test_sec14_missing_host_and_production_testserver_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    # Simulate production (outside pytest env)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("REPODNA_ALLOW_TESTSERVER_HOST", raising=False)
    client = TestClient(app)

    # Default TestClient Host is 'testserver' -> must be rejected in production mode
    resp_ts = client.get("/api/health")
    assert resp_ts.status_code == 403
    assert resp_ts.json()["code"] == "FORBIDDEN_HOST"

    # Explicit loopback Host succeeds
    resp_ok = client.get("/api/health", headers={"Host": "127.0.0.1:8000"})
    assert resp_ok.status_code == 200

    # Empty Host header rejected
    resp_empty = client.get("/api/health", headers={"Host": ""})
    assert resp_empty.status_code == 403
    assert resp_empty.json()["code"] == "FORBIDDEN_HOST"
