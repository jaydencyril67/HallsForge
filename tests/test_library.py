from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from server.gateway import app as gateway
from server.gateway import library


client = TestClient(gateway.app)


@pytest.fixture(autouse=True)
def library_environment(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_test-service-role")
    monkeypatch.setenv("HALLSFORGE_LIBRARY_ADMIN_TOKEN", "test-library-admin")


def test_public_library_lists_only_published_compatible_scripts(monkeypatch):
    calls = []

    async def fake_request(method, *, params=None, body=None, prefer=None):
        calls.append((method, params, body, prefer))
        return [{
            "slug": "studio-table",
            "name": "Studio Table",
            "category": "Furniture",
            "description": "A table.",
            "engine_version": "0.12.0",
            "version": 1,
        }]

    monkeypatch.setattr(library, "_supabase_request", fake_request)
    response = client.get("/v1/library/scripts")

    assert response.status_code == 200
    assert response.json()["engine_version"] == "0.12.0"
    assert response.json()["scripts"][0]["slug"] == "studio-table"
    assert calls[0][1]["published"] == "eq.true"
    assert calls[0][1]["engine_version"] == "eq.0.12.0"
    assert ",script," not in "," + calls[0][1]["select"] + ","


def test_public_library_returns_published_script_source(monkeypatch):
    async def fake_request(method, *, params=None, body=None, prefer=None):
        assert method == "GET"
        assert params["slug"] == "eq.studio-table"
        return [{"slug": "studio-table", "script": "print('table')", "version": 2}]

    monkeypatch.setattr(library, "_supabase_request", fake_request)
    response = client.get("/v1/library/scripts/studio-table")

    assert response.status_code == 200
    assert response.json()["script"]["script"] == "print('table')"


def test_public_library_hides_draft_and_missing_scripts(monkeypatch):
    async def fake_request(method, *, params=None, body=None, prefer=None):
        return []

    monkeypatch.setattr(library, "_supabase_request", fake_request)
    response = client.get("/v1/library/scripts/not-published")
    assert response.status_code == 404


def test_admin_create_requires_valid_token_and_persists_to_supabase(monkeypatch):
    saved = {}

    async def fake_request(method, *, params=None, body=None, prefer=None):
        saved.update({"method": method, "body": body, "prefer": prefer})
        return [{"slug": "new-door", "name": "New Door", "version": 1}]

    monkeypatch.setattr(library, "_supabase_request", fake_request)
    payload = {
        "slug": "new-door",
        "name": "New Door",
        "category": "Architecture",
        "description": "A test door.",
        "script": "print('door')",
        "published": True,
    }

    denied = client.post("/v1/admin/library/scripts", json=payload)
    assert denied.status_code == 401

    accepted = client.post(
        "/v1/admin/library/scripts",
        json=payload,
        headers={"Authorization": "Bearer test-library-admin"},
    )
    assert accepted.status_code == 201
    assert saved["method"] == "POST"
    assert saved["body"]["script"] == "print('door')"
    assert saved["prefer"] == "return=representation"


def test_admin_update_and_delete_use_slug_and_return_database_rows(monkeypatch):
    calls = []

    async def fake_request(method, *, params=None, body=None, prefer=None):
        calls.append((method, params, body, prefer))
        if method == "PATCH":
            return [{"slug": "studio-table", "version": 3, "script": "print('updated')"}]
        return [{"slug": "studio-table"}]

    monkeypatch.setattr(library, "_supabase_request", fake_request)
    headers = {"Authorization": "Bearer test-library-admin"}

    updated = client.put(
        "/v1/admin/library/scripts/studio-table",
        json={"script": "print('updated')", "published": True},
        headers=headers,
    )
    deleted = client.delete("/v1/admin/library/scripts/studio-table", headers=headers)

    assert updated.status_code == 200
    assert updated.json()["script"]["version"] == 3
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "slug": "studio-table"}
    assert calls[0][0] == "PATCH"
    assert calls[0][1]["slug"] == "eq.studio-table"
    assert calls[1][0] == "DELETE"


def test_admin_rejects_scripts_over_48_kb_by_utf8_bytes():
    payload = {
        "slug": "unicode-script",
        "name": "Unicode Script",
        "category": "Tests",
        "script": "é" * 24577,
    }
    response = client.post(
        "/v1/admin/library/scripts",
        json=payload,
        headers={"Authorization": "Bearer test-library-admin"},
    )
    assert response.status_code == 413


def test_database_credentials_are_never_in_public_library_response(monkeypatch):
    async def fake_request(method, *, params=None, body=None, prefer=None):
        return [{"slug": "demo", "name": "Demo"}]

    monkeypatch.setattr(library, "_supabase_request", fake_request)
    response = client.get("/v1/library/scripts")
    assert response.status_code == 200
    assert "test-service-role" not in response.text
