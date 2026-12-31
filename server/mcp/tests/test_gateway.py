import hashlib
import hmac
import time

import pytest
from starlette.testclient import TestClient

import app as gateway


def test_health_endpoint():
    response = TestClient(gateway.app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_oauth_resource_metadata(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://hallsforge.example")
    monkeypatch.setenv("AUTH0_DOMAIN", "example.us.auth0.com")
    monkeypatch.delenv("AUTH0_ISSUER", raising=False)
    response = TestClient(gateway.app).get("/.well-known/oauth-protected-resource")
    assert response.status_code == 200
    body = response.json()
    assert body["resource"] == "https://hallsforge.example/mcp"
    assert body["authorization_servers"] == ["https://example.us.auth0.com/"]
    assert set(body["scopes_supported"]) == {"generate:read", "generate:write"}


def test_generation_reference_is_bound_to_its_user(monkeypatch):
    monkeypatch.setenv("HALLSFORGE_SIGNING_SECRET", "test-secret-with-enough-entropy")
    user_token = gateway.USER_ID.set("auth0|alice")
    try:
        reference = gateway._make_generation_ref("a" * 32, "auth0|alice")
        assert gateway._read_generation_ref(reference) == "a" * 32
        other_user = gateway.USER_ID.set("auth0|bob")
        try:
            with pytest.raises(ValueError):
                gateway._read_generation_ref(reference)
        finally:
            gateway.USER_ID.reset(other_user)
    finally:
        gateway.USER_ID.reset(user_token)


def test_generation_reference_rejects_tampering(monkeypatch):
    monkeypatch.setenv("HALLSFORGE_SIGNING_SECRET", "test-secret-with-enough-entropy")
    user_token = gateway.USER_ID.set("auth0|alice")
    try:
        reference = gateway._make_generation_ref("b" * 32, "auth0|alice")
        body, signature = reference.split(".", 1)
        tampered = body + "." + ("0" if signature[0] != "0" else "1") + signature[1:]
        with pytest.raises(ValueError):
            gateway._read_generation_ref(tampered)
    finally:
        gateway.USER_ID.reset(user_token)


def test_download_endpoint_rejects_invalid_signature(monkeypatch):
    monkeypatch.setenv("HALLSFORGE_SIGNING_SECRET", "test-secret-with-enough-entropy")
    response = TestClient(gateway.app).get(
        f"/downloads/{'c' * 32}?expires={int(time.time()) + 60}&sig=not-valid"
    )
    assert response.status_code == 403


def test_download_endpoint_returns_glb_with_valid_signature(monkeypatch):
    monkeypatch.setenv("HALLSFORGE_SIGNING_SECRET", "test-secret-with-enough-entropy")
    job_id = "d" * 32
    expires = int(time.time()) + 60
    signature = hmac.new(
        b"test-secret-with-enough-entropy",
        f"{job_id}:{expires}".encode(),
        hashlib.sha256,
    ).hexdigest()

    async def fake_load_glb(_job_id):
        assert _job_id == job_id
        return b"glTF" + b"\x02\x00\x00\x00" + b"\x0c\x00\x00\x00"

    monkeypatch.setattr(gateway, "_load_glb", fake_load_glb)
    response = TestClient(gateway.app).get(
        f"/downloads/{job_id}?expires={expires}&sig={signature}"
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("model/gltf-binary")
    assert response.content.startswith(b"glTF")


def test_mcp_endpoint_challenges_missing_authentication():
    client = TestClient(gateway.app, base_url="http://localhost:10000")
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert response.status_code == 401
    assert "resource_metadata=" in response.headers["www-authenticate"]
