from __future__ import annotations

import hashlib
import hmac
import time

from fastapi.testclient import TestClient

from server.gateway.app import app

client = TestClient(app)


def test_imagekit_upload_auth_returns_short_lived_server_signed_credentials(monkeypatch):
    monkeypatch.setenv("IMAGEKIT_PUBLIC_KEY", "public_test_key")
    monkeypatch.setenv("IMAGEKIT_PRIVATE_KEY", "private_test_key")
    monkeypatch.setenv("IMAGEKIT_URL_ENDPOINT", "https://ik.imagekit.io/test_account")
    response = client.get("/v1/textures/upload-auth")
    assert response.status_code == 200
    body = response.json()
    assert body["publicKey"] == "public_test_key"
    assert 0 < body["expire"] - int(time.time()) <= 1800
    expected = hmac.new(
        b"private_test_key",
        (body["token"] + str(body["expire"])).encode(),
        hashlib.sha1,
    ).hexdigest()
    assert body["signature"] == expected
    assert "private_test_key" not in response.text


def test_imagekit_upload_auth_fails_closed_until_render_secrets_are_configured(monkeypatch):
    monkeypatch.delenv("IMAGEKIT_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("IMAGEKIT_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("IMAGEKIT_URL_ENDPOINT", raising=False)
    response = client.get("/v1/textures/upload-auth")
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"].lower()


def test_texture_completion_rejects_unsupported_map_types_before_remote_calls(monkeypatch):
    monkeypatch.setenv("IMAGEKIT_PUBLIC_KEY", "public_test_key")
    monkeypatch.setenv("IMAGEKIT_PRIVATE_KEY", "private_test_key")
    monkeypatch.setenv("IMAGEKIT_URL_ENDPOINT", "https://ik.imagekit.io/test_account")
    response = client.post("/v1/textures/complete", json={
        "id": "a" * 32,
        "name": "Oak",
        "file_name": "texture.png",
        "mime_type": "image/png",
        "size_bytes": 100,
        "width_px": 10,
        "height_px": 10,
        "sha256": "b" * 64,
        "folder_name": "OAK",
        "map_type": "DirectX Normal",
        "enabled_for_use": True,
        "file_id": "imagekit-file-id",
        "url": "https://ik.imagekit.io/test_account/HallsForge/Textures/OAK/" + "a" * 32 + ".png",
    })
    assert response.status_code == 422



def test_texture_completion_rejects_unsafe_folder_names(monkeypatch):
    monkeypatch.setenv("IMAGEKIT_PUBLIC_KEY", "public_test_key")
    monkeypatch.setenv("IMAGEKIT_PRIVATE_KEY", "private_test_key")
    monkeypatch.setenv("IMAGEKIT_URL_ENDPOINT", "https://ik.imagekit.io/test_account")
    response = client.post("/v1/textures/complete", json={
        "id": "c" * 32,
        "name": "Oak",
        "file_name": "texture.png",
        "mime_type": "image/png",
        "size_bytes": 100,
        "width_px": 10,
        "height_px": 10,
        "sha256": "d" * 64,
        "folder_name": "../OAK",
        "map_type": "Albedo/Base Color",
        "enabled_for_use": True,
        "file_id": "imagekit-file-id",
        "url": "https://ik.imagekit.io/test_account/HallsForge/Textures/../OAK/" + "c" * 32 + ".png",
    })
    assert response.status_code == 422
