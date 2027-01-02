from __future__ import annotations

from fastapi.testclient import TestClient

from hallsforge import __version__ as ENGINE_VERSION
from server.gateway import app as gateway
from server.gateway import library

client = TestClient(gateway.app)


def test_public_library_lists_all_github_starter_scripts():
    response = client.get("/v1/library/scripts")
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == ENGINE_VERSION
    slugs = {item["slug"] for item in payload["scripts"]}
    assert slugs == {
        "forge-door", "ornate-panel-door", "framed-window",
        "modern-staircase", "studio-table", "spur-gear",
    }
    assert all(item["engine_version"] == ENGINE_VERSION for item in payload["scripts"])


def test_public_library_returns_github_script_source():
    response = client.get("/v1/library/scripts/studio-table")
    assert response.status_code == 200
    item = response.json()["script"]
    assert item["name"] == "Studio Table"
    assert "table = build_asset" in item["script"]


def test_public_library_returns_forge_door_source():
    response = client.get("/v1/library/scripts/forge-door")
    assert response.status_code == 200
    source = response.json()["script"]["script"]
    assert source.startswith("\"\"\"Forge Door")
    assert "SculptLayerStack(detail)" in source
    assert "export_scene_glb(" in source


def test_public_library_hides_unknown_scripts():
    response = client.get("/v1/library/scripts/not-published")
    assert response.status_code == 404


def test_library_has_no_admin_routes():
    assert client.post("/v1/admin/session").status_code == 404
    assert client.get("/v1/admin/library/scripts").status_code == 404
    assert client.post("/v1/admin/library/scripts").status_code == 404


def test_library_does_not_require_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = client.get("/v1/library/scripts")
    assert response.status_code == 200


def test_script_source_rejects_invalid_catalogue_filename(monkeypatch):
    monkeypatch.setattr(library, "_catalogue", lambda: [{
        "slug": "invalid-entry", "file": "../outside.py",
    }])
    response = client.get("/v1/library/scripts/invalid-entry")
    assert response.status_code == 503


def test_script_normalization_preserves_nested_python_indentation():
    source = "                if True:" + chr(10) + "                    print('nested')" + chr(10)
    expected = "if True:" + chr(10) + "    print('nested')" + chr(10)
    assert library._normalize_script(source) == expected


def test_gateway_startup_does_not_seed_or_connect_to_script_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(gateway.app):
        response = client.get("/v1/library/scripts")
    assert response.status_code == 200
