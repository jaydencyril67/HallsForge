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



def test_texture_completion_verifies_and_catalogues_the_selected_folder(monkeypatch):
    from server.gateway import imagekit_textures

    texture_id = "e" * 32
    file_name = texture_id + ".png"
    image_url = "https://ik.imagekit.io/test_account/HallsForge/Textures/OAK/" + file_name
    captured = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "url": image_url,
                "size": 100,
                "name": file_name,
                "filePath": "/HallsForge/Textures/OAK/" + file_name,
            }

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def get(self, url):
            assert url.endswith("/files/imagekit-file-id/details")
            return FakeResponse()

    async def fake_catalogue():
        return {"schema_version": 1, "provider": "imagekit", "textures": []}, None

    async def fake_save(catalogue, sha):
        captured["catalogue"] = catalogue

    monkeypatch.setenv("IMAGEKIT_PUBLIC_KEY", "public_test_key")
    monkeypatch.setenv("IMAGEKIT_PRIVATE_KEY", "private_test_key")
    monkeypatch.setenv("IMAGEKIT_URL_ENDPOINT", "https://ik.imagekit.io/test_account")
    monkeypatch.setattr(imagekit_textures.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(imagekit_textures, "_github_catalogue", fake_catalogue)
    monkeypatch.setattr(imagekit_textures, "_save_catalogue", fake_save)

    response = client.post("/v1/textures/complete", json={
        "id": texture_id,
        "name": "Oak Albedo",
        "file_name": "texture.png",
        "mime_type": "image/png",
        "size_bytes": 100,
        "width_px": 10,
        "height_px": 10,
        "sha256": "f" * 64,
        "folder_name": "OAK",
        "map_type": "Albedo/Base Color",
        "enabled_for_use": True,
        "file_id": "imagekit-file-id",
        "url": image_url,
    })

    assert response.status_code == 200
    record = captured["catalogue"]["textures"][0]
    assert record["folder_name"] == "OAK"
    assert record["map_group"] == "OAK"


def test_texture_delete_removes_owned_imagekit_file_and_catalogue_record(monkeypatch):
    from server.gateway import imagekit_textures

    texture_id = "1" * 32
    file_id = "owned-imagekit-file"
    file_name = texture_id + ".png"
    file_path = "/HallsForge/Textures/OAK/" + file_name
    captured = {"deleted": False}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"name": file_name, "filePath": file_path}

    class FakeDeleteResponse:
        status_code = 204

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def get(self, url):
            assert url.endswith("/files/" + file_id + "/details")
            return FakeResponse()

        async def delete(self, url):
            assert url.endswith("/files/" + file_id)
            captured["deleted"] = True
            return FakeDeleteResponse()

    async def fake_catalogue():
        return {
            "schema_version": 1,
            "provider": "imagekit",
            "textures": [{
                "id": texture_id,
                "folder_name": "OAK",
                "file_id": file_id,
            }],
        }, "catalogue-sha"

    async def fake_save(catalogue, sha):
        captured["catalogue"] = catalogue

    monkeypatch.setenv("IMAGEKIT_PUBLIC_KEY", "public_test_key")
    monkeypatch.setenv("IMAGEKIT_PRIVATE_KEY", "private_test_key")
    monkeypatch.setenv("IMAGEKIT_URL_ENDPOINT", "https://ik.imagekit.io/test_account")
    monkeypatch.setattr(imagekit_textures.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(imagekit_textures, "_github_catalogue", fake_catalogue)
    monkeypatch.setattr(imagekit_textures, "_save_catalogue", fake_save)

    response = client.request("POST", "/v1/textures/delete", json={
        "id": texture_id,
        "folder_name": "OAK",
        "file_id": file_id,
    })

    assert response.status_code == 200
    assert captured["deleted"] is True
    assert captured["catalogue"]["textures"] == []
    assert response.json()["status"] == "deleted"


def test_texture_delete_rejects_file_id_not_owned_by_catalogue(monkeypatch):
    from server.gateway import imagekit_textures

    async def fake_catalogue():
        return {
            "schema_version": 1,
            "provider": "imagekit",
            "textures": [{
                "id": "2" * 32,
                "folder_name": "OAK",
                "file_id": "different-file-id",
            }],
        }, "catalogue-sha"

    monkeypatch.setenv("IMAGEKIT_PUBLIC_KEY", "public_test_key")
    monkeypatch.setenv("IMAGEKIT_PRIVATE_KEY", "private_test_key")
    monkeypatch.setenv("IMAGEKIT_URL_ENDPOINT", "https://ik.imagekit.io/test_account")
    monkeypatch.setattr(imagekit_textures, "_github_catalogue", fake_catalogue)

    response = client.request("POST", "/v1/textures/delete", json={
        "id": "2" * 32,
        "folder_name": "OAK",
        "file_id": "attacker-selected-file",
    })

    assert response.status_code == 409
