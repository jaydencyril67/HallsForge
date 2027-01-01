from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from hallsforge import __version__ as ENGINE_VERSION
from server.gateway import app as gateway
from server.gateway import library

client = TestClient(gateway.app)


@pytest.fixture(autouse=True)
def library_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres:password@db.example.supabase.co:5432/postgres")
    monkeypatch.setenv("HALLSFORGE_ADMIN_1_TOKEN", "test-library-admin")


def test_public_library_lists_only_published_compatible_scripts(monkeypatch):
    calls = []

    async def fake_query(sql, params=(), *, returning=True):
        calls.append((sql, params))
        return [{"slug": "studio-table", "name": "Studio Table", "engine_version": ENGINE_VERSION, "version": 1}]

    monkeypatch.setattr(library, "_query", fake_query)
    response = client.get("/v1/library/scripts")

    assert response.status_code == 200
    assert response.json()["engine_version"] == ENGINE_VERSION
    assert response.json()["scripts"][0]["slug"] == "studio-table"
    assert "published = TRUE" in calls[0][0]
    assert calls[0][1] == (ENGINE_VERSION,)
    assert "script," not in calls[0][0]


def test_public_library_returns_published_script_source(monkeypatch):
    async def fake_query(sql, params=(), *, returning=True):
        assert "WHERE slug=%s AND published=TRUE" in sql
        assert params == ("studio-table", ENGINE_VERSION)
        return [{"slug": "studio-table", "script": "                from hallsforge import build_asset, export_scene_glb\n                table = build_asset(\"table\", width=1.6, depth=0.9)\n                export_scene_glb(table, \"output.glb\")\n", "version": 2}]

    monkeypatch.setattr(library, "_query", fake_query)
    response = client.get("/v1/library/scripts/studio-table")
    assert response.status_code == 200
    script = response.json()["script"]["script"]
    assert script.startswith("from hallsforge import build_asset, export_scene_glb")
    assert "\n                table =" not in script
    assert "table = build_asset(\"table\", width=1.6, depth=0.9)" in script


def test_public_library_hides_missing_scripts(monkeypatch):
    async def fake_query(sql, params=(), *, returning=True):
        return []

    monkeypatch.setattr(library, "_query", fake_query)
    response = client.get("/v1/library/scripts/not-published")
    assert response.status_code == 404


def test_admin_create_requires_valid_token_and_persists_to_database(monkeypatch):
    saved = {}

    async def fake_query(sql, params=(), *, returning=True):
        saved.update({"sql": sql, "params": params})
        return [{"slug": "new-door", "name": "New Door", "version": 1}]

    monkeypatch.setattr(library, "_query", fake_query)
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
        "/v1/admin/library/scripts", json=payload,
        headers={"Authorization": "Bearer test-library-admin"},
    )
    assert accepted.status_code == 201
    assert "INSERT INTO public.hallsforge_library_scripts" in saved["sql"]
    assert "print('door')" in saved["params"]


def test_admin_update_and_delete_use_slug(monkeypatch):
    calls = []

    async def fake_query(sql, params=(), *, returning=True):
        calls.append((sql, params))
        if sql.startswith("UPDATE"):
            return [{"slug": "studio-table", "version": 3, "script": "print('updated')"}]
        return [{"slug": "studio-table"}]

    monkeypatch.setattr(library, "_query", fake_query)
    headers = {"Authorization": "Bearer test-library-admin"}
    updated = client.put(
        "/v1/admin/library/scripts/studio-table",
        json={"script": "print('updated')", "published": True}, headers=headers,
    )
    deleted = client.delete("/v1/admin/library/scripts/studio-table", headers=headers)

    assert updated.status_code == 200
    assert updated.json()["script"]["version"] == 3
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "slug": "studio-table"}
    assert calls[0][1][-1] == "studio-table"
    assert calls[1][1] == ("studio-table",)


def test_admin_rejects_scripts_over_48_kb_by_utf8_bytes():
    payload = {
        "slug": "unicode-script", "name": "Unicode Script",
        "category": "Tests", "script": "é" * 24577,
    }
    response = client.post(
        "/v1/admin/library/scripts", json=payload,
        headers={"Authorization": "Bearer test-library-admin"},
    )
    assert response.status_code == 413


def test_database_url_is_required_and_must_be_postgres(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(Exception) as missing:
        library._database_url()
    assert getattr(missing.value, "status_code", None) == 503

    monkeypatch.setenv("DATABASE_URL", "https://example.supabase.co")
    with pytest.raises(Exception) as invalid:
        library._database_url()
    assert getattr(invalid.value, "status_code", None) == 503



def test_two_admin_identities_can_authenticate_independently(monkeypatch):
    monkeypatch.setenv("HALLSFORGE_ADMIN_1_TOKEN", "first-private-token")
    monkeypatch.setenv("HALLSFORGE_ADMIN_1_NAME", "Owner")
    monkeypatch.setenv("HALLSFORGE_ADMIN_2_TOKEN", "second-private-token")
    monkeypatch.setenv("HALLSFORGE_ADMIN_2_NAME", "Co-publisher")

    first = client.post(
        "/v1/admin/session",
        headers={"Authorization": "Bearer first-private-token"},
    )
    second = client.post(
        "/v1/admin/session",
        headers={"Authorization": "Bearer second-private-token"},
    )
    denied = client.post(
        "/v1/admin/session",
        headers={"Authorization": "Bearer wrong-token"},
    )

    assert first.status_code == 200
    assert first.json()["administrator"] == "Owner"
    assert second.status_code == 200
    assert second.json()["administrator"] == "Co-publisher"
    assert denied.status_code == 401


def test_script_normalization_preserves_nested_python_indentation():
    source = "                if True:" + chr(10) + "                    print('nested')" + chr(10)
    expected = "if True:" + chr(10) + "    print('nested')" + chr(10)
    assert library._normalize_script(source) == expected



def test_default_forge_door_migrates_builtins_and_refreshes_only_untouched_stock_seed(monkeypatch):
    import asyncio

    calls = []

    async def fake_query(sql, params=(), *, returning=True):
        calls.append({"sql": sql, "params": params})
        return [] if sql.lstrip().startswith("UPDATE") else [{"slug": "forge-door"}]

    monkeypatch.setattr(library, "_query", fake_query)
    result = asyncio.run(library.ensure_default_library_scripts())

    assert result == [{"slug": "forge-door"}]
    assert len(calls) == 2
    migration = calls[0]
    assert "SET engine_version=%s" in migration["sql"]
    assert migration["params"] == (
        ENGINE_VERSION, ["0.12.0", "0.13.0", "0.14.0", "0.15.0", "0.16.0", "0.17.0", "0.18.0", "0.19.0"],
        ["ornate-panel-door", "framed-window", "modern-staircase",
         "studio-table", "spur-gear", "forge-door"],
    )

    saved = calls[1]
    assert "ON CONFLICT (slug) DO UPDATE" in saved["sql"]
    assert "public.hallsforge_library_scripts.version = 1" in saved["sql"]
    assert "description = EXCLUDED.description" in saved["sql"]
    assert "public.hallsforge_library_scripts.description IN (%s, %s, %s)" in saved["sql"]
    assert "public.hallsforge_library_scripts.script LIKE %s" in saved["sql"]
    assert "OR public.hallsforge_library_scripts.script LIKE %s" in saved["sql"]
    assert "engine_version IN (EXCLUDED.engine_version, '0.12.0', '0.13.0', '0.14.0', '0.15.0', '0.16.0', '0.17.0', '0.18.0', '0.19.0')" in saved["sql"]
    assert saved["params"][0:3] == ("forge-door", "Forge Door", "Architecture")
    assert saved["params"][5] == ENGINE_VERSION
    assert saved["params"][6:8] == (True, 5)
    assert saved["params"][8:11] == (
        "A hybrid architectural entry door with double-sided panel geometry, curved mouldings, machined hardware, UVs and physical surface detail.",
        "A slim, fully framed architectural double door with two independent panelled leaves, layered casing, sculpted geometric detail, UVs and paired hardware.",
        "A precision-sculpted double-leaf architectural door with deep panel joinery, rounded moulding profiles, detailed hinges, cross-recessed fasteners, latch and shoot-bolt hardware, compression seals, and UV-mapped physical geometry.",
    )
    assert saved["params"][11:14] == (
        "\"\"\"Forge Door — hybrid architectural entry assembly%",
        "\"\"\"Forge Door — slim dual-leaf architectural entrance for HallsForge 0.14.0%",
        "\"\"\"Forge Door — slim dual-leaf architectural entrance for HallsForge 0.15.0%",
    )
    script = saved["params"][4]
    assert script.startswith('"""Forge Door')
    assert "surface_relief(" in script
    assert "surface_grooves(" in script
    assert "SculptLayerStack(detail)" in script
    assert "continuous hinge pin" in script
    assert "compression seal" in script
    assert "sprung latch bolt" in script
    assert "export_scene_glb(" in script
    assert "include_normals=True" in script
    assert "include_tangents=False" in script
    assert "include_custom_attributes=False" in script
    # Keep panel relief at the mobile geometry budget.
    assert "max_vertices=2400" in script


def test_gateway_startup_attempts_default_library_seed(monkeypatch):
    seeded = []

    async def fake_seed():
        seeded.append(True)
        return [{"slug": "forge-door"}]

    monkeypatch.setattr(gateway, "ensure_default_library_scripts", fake_seed)
    with TestClient(gateway.app):
        pass
    assert seeded == [True]
