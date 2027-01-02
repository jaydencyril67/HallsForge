from __future__ import annotations

import io
import struct
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from hallsforge import __version__ as ENGINE_VERSION
from server.gateway import app as gateway


client = TestClient(gateway.app)


class FakeResponse:
    def __init__(self, status_code, payload, headers=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def gateway_environment(monkeypatch):
    monkeypatch.setenv("HALLSFORGE_GITHUB_TOKEN", "test-server-token")
    monkeypatch.setenv("HALLSFORGE_REPOSITORY", "jaydencyril67/HallsForge")


def _client_key(ip_address="203.0.113.8"):
    return gateway._rate_key_for_ip(ip_address)


def _run(job_id, rate_key, run_id=12345, created_at=None):
    return {
        "id": run_id,
        "display_title": f"HallsForge generation | {job_id} | [client:{rate_key}]",
        "created_at": created_at or datetime.now(timezone.utc).isoformat(),
    }


def test_gateway_health_never_exposes_server_credential():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "engine_version": ENGINE_VERSION,
        "github_configured": True,
    }
    assert "test-server-token" not in response.text


def test_gateway_ping_endpoint_returns_heartbeat():
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.json() == {
        "status": "pong",
        "service": "HallsForge Generation Gateway",
        "engine_version": ENGINE_VERSION,
    }


def test_status_endpoint_is_registered_only_once():
    routes = [
        route for route in gateway.app.routes
        if getattr(route, "path", "") == "/v1/jobs/{run_id}"
        and "GET" in getattr(route, "methods", set())
    ]
    assert len(routes) == 1


def test_rate_key_is_keyed_and_does_not_expose_the_client_ip():
    ip_address = "203.0.113.8"
    rate_key = _client_key(ip_address)
    assert len(rate_key) == 32
    assert rate_key != ip_address
    assert gateway._rate_key_from_run(_run("a" * 32, rate_key)) == rate_key


def _valid_texture_zip():
    import hashlib
    import json
    from zipfile import ZIP_DEFLATED, ZipFile
    from PIL import Image

    image_stream = io.BytesIO()
    Image.new("RGB", (8, 8), (135, 80, 35)).save(image_stream, format="PNG")
    image = image_stream.getvalue()
    texture_id = "a" * 32
    filename = f"textures/{texture_id}/texture.png"
    manifest = {
        "schema_version": 1,
        "textures": [{
            "id": texture_id,
            "name": "Oak base",
            "file_name": filename,
            "mime_type": "image/png",
            "sha256": hashlib.sha256(image).hexdigest(),
            "map_group": "Oak",
            "map_type": "Albedo/Base Color",
            "normal_y": "opengl",
            "enabled": True,
        }],
    }
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(filename, image)
        archive.writestr("manifest.json", json.dumps(manifest))
    return stream.getvalue()


def test_texture_bundle_upload_returns_short_lived_capability(monkeypatch):
    bundle_id = "a" * 32
    payload = _valid_texture_zip()
    stored = {}

    async def fake_store(received_id, token, archive, client_hash):
        stored.update(
            bundle_id=received_id,
            token=token,
            archive=archive,
            client_hash=client_hash,
        )

    monkeypatch.setattr(gateway, "store_texture_bundle", fake_store)
    response = client.post(
        f"/v1/texture-bundles/{bundle_id}",
        content=payload,
        headers={
            "Content-Type": "application/zip",
            "CF-Connecting-IP": "203.0.113.11",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["bundle_id"] == bundle_id
    assert body["expires_in_seconds"] == 6 * 60 * 60
    assert body["stored_bytes"] == len(payload)
    assert len(body["texture_token"]) >= 32
    assert stored["token"] == body["texture_token"]
    assert stored["archive"] == payload
    assert stored["client_hash"] == _client_key("203.0.113.11")


def test_texture_bundle_download_requires_capability_token(monkeypatch):
    bundle_id = "b" * 32
    payload = _valid_texture_zip()
    calls = []

    async def fake_read(received_id, token):
        calls.append((received_id, token))
        return payload if received_id == bundle_id and token == "x" * 43 else None

    monkeypatch.setattr(gateway, "read_texture_bundle", fake_read)
    denied = client.get(f"/v1/texture-bundles/{bundle_id}")
    assert denied.status_code == 401
    missing = client.get(
        f"/v1/texture-bundles/{bundle_id}",
        headers={"Authorization": "Bearer " + "y" * 43},
    )
    assert missing.status_code == 404
    response = client.get(
        f"/v1/texture-bundles/{bundle_id}",
        headers={"Authorization": "Bearer " + "x" * 43},
    )
    assert response.status_code == 200
    assert response.content == payload
    assert response.headers["cache-control"] == "no-store"
    assert calls[-1] == (bundle_id, "x" * 43)


def test_job_submission_dispatches_and_returns_matching_run(monkeypatch):
    job_id = "a" * 32
    rate_key = _client_key()
    calls = []
    run_list_calls = 0

    async def fake_github(method, path, **kwargs):
        nonlocal run_list_calls
        calls.append((method, path, kwargs))
        if method == "POST":
            assert path.endswith("/actions/workflows/generate-asset.yml/dispatches")
            assert kwargs["json"]["inputs"]["rate_key"] == rate_key
            return FakeResponse(204, {})
        assert path.endswith("/actions/workflows/generate-asset.yml/runs")
        run_list_calls += 1
        if run_list_calls == 1:
            return FakeResponse(200, {"workflow_runs": []})
        return FakeResponse(200, {"workflow_runs": [_run(job_id, rate_key)]})

    monkeypatch.setattr(gateway, "_github", fake_github)
    response = client.post(
        "/v1/jobs",
        json={"job_id": job_id, "script": "print('hello')"},
        headers={"CF-Connecting-IP": "203.0.113.8"},
    )
    assert response.status_code == 200
    assert response.json() == {"job_id": job_id, "run_id": 12345, "status": "queued"}
    assert calls[0][0] == "GET"
    assert any(method == "POST" for method, _, _ in calls)


def test_retried_job_submission_returns_existing_run_without_dispatch(monkeypatch):
    job_id = "9" * 32
    recent_runs = [_run(job_id, _client_key(), run_id=45678)]
    calls = []

    async def fake_github(method, path, **kwargs):
        calls.append((method, path))
        assert method == "GET"
        assert path.endswith("/actions/workflows/generate-asset.yml/runs")
        return FakeResponse(200, {"workflow_runs": recent_runs})

    monkeypatch.setattr(gateway, "_github", fake_github)
    response = client.post(
        "/v1/jobs",
        json={"job_id": job_id, "script": "print('retry')"},
        headers={"CF-Connecting-IP": "203.0.113.8"},
    )
    assert response.status_code == 200
    assert response.json() == {"job_id": job_id, "run_id": 45678, "status": "queued"}
    assert len(calls) == 1  # same job ID is recovered; no second dispatch


def test_rate_limit_survives_gateway_restart_using_github_run_history(monkeypatch):
    rate_key = _client_key()
    recent_runs = [
        _run(f"{index:032x}", rate_key, run_id=20000 + index)
        for index in range(gateway.PER_CLIENT_HOURLY_LIMIT)
    ]
    calls = []

    async def fake_github(method, path, **kwargs):
        calls.append((method, path))
        assert method == "GET"
        assert path.endswith("/actions/workflows/generate-asset.yml/runs")
        return FakeResponse(200, {"workflow_runs": recent_runs})

    monkeypatch.setattr(gateway, "_github", fake_github)
    response = client.post(
        "/v1/jobs",
        json={"job_id": "b" * 32, "script": "print('blocked')"},
        headers={"CF-Connecting-IP": "203.0.113.8"},
    )
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0
    assert len(calls) == 1  # no workflow dispatch was made


def test_global_daily_limit_protects_the_gateway_from_distributed_abuse(monkeypatch):
    now = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    recent_runs = [
        _run(f"{index:032x}", f"{index:032x}", run_id=30000 + index, created_at=now)
        for index in range(gateway.GLOBAL_DAILY_LIMIT)
    ]

    async def fake_github(method, path, **kwargs):
        return FakeResponse(200, {"workflow_runs": recent_runs})

    monkeypatch.setattr(gateway, "_github", fake_github)
    response = client.post(
        "/v1/jobs",
        json={"job_id": "c" * 32, "script": "print('blocked')"},
        headers={"CF-Connecting-IP": "203.0.113.9"},
    )
    assert response.status_code == 429
    assert "daily generation capacity" in response.json()["detail"]


def test_utf8_byte_limit_is_enforced_after_json_parsing():
    response = client.post(
        "/v1/jobs",
        json={"job_id": "d" * 32, "script": "é" * 25000},
        headers={"CF-Connecting-IP": "203.0.113.10"},
    )
    assert response.status_code == 413
    assert "48 KB" in response.json()["detail"]


@pytest.mark.parametrize("route", ["/v1/jobs/12345", "/v1/jobs/12345/error"])
def test_job_reads_reject_invalid_capability_id(route):
    response = client.get(route, params={"job_id": "not-a-job-id"})
    assert response.status_code == 422


def test_job_status_is_not_disclosed_for_another_job_id(monkeypatch):
    requested = "e" * 32
    other = "f" * 32

    async def fake_github(method, path, **kwargs):
        assert path == "/actions/runs/12345"
        return FakeResponse(200, {
            "id": 12345,
            "name": "HallsForge Generate 3D Asset",
            "display_title": "HallsForge generation | " + other,
            "status": "completed",
            "conclusion": "success",
        })

    monkeypatch.setattr(gateway, "_github", fake_github)
    response = client.get("/v1/jobs/12345", params={"job_id": requested})
    assert response.status_code == 404


def test_matching_completed_job_returns_progress_fields(monkeypatch):
    job_id = "1" * 32

    async def fake_github(method, path, **kwargs):
        assert method == "GET"
        assert path == "/actions/runs/12345"
        return FakeResponse(200, {
            "id": 12345,
            "display_title": "HallsForge generation | " + job_id,
            "status": "completed",
            "conclusion": "success",
        })

    monkeypatch.setattr(gateway, "_github", fake_github)
    response = client.get("/v1/jobs/12345", params={"job_id": job_id})
    assert response.status_code == 200
    assert response.json() == {
        "status": "completed",
        "conclusion": "success",
        "progress": 100,
        "stage": "Generation success",
    }


def test_asset_download_streams_glb_from_bounded_spool(monkeypatch):
    job_id = "2" * 32
    glb_size = 10 * 1024 * 1024
    glb = struct.pack("<4sII", b"glTF", 2, glb_size) + (b"x" * (glb_size - 12))
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_STORED) as zipped:
        zipped.writestr("output.glb", glb)
    archive_bytes = archive_buffer.getvalue()

    async def fake_github(method, path, **kwargs):
        if path == "/actions/runs/12345":
            return FakeResponse(200, {
                "id": 12345,
                "display_title": "HallsForge generation | " + job_id,
                "status": "completed",
                "conclusion": "success",
            })
        if path == "/actions/runs/12345/artifacts":
            return FakeResponse(200, {"artifacts": [{
                "id": 67890,
                "name": "hallsforge-" + job_id,
                "expired": False,
            }]})
        raise AssertionError(f"Unexpected GitHub call: {method} {path}")

    async def fake_download(path, max_bytes):
        assert path == "/actions/artifacts/67890/zip"
        assert max_bytes == gateway.MAX_ARTIFACT_ARCHIVE_BYTES
        spool = tempfile.SpooledTemporaryFile(
            max_size=gateway.SPOOL_MEMORY_BYTES,
            mode="w+b",
        )
        spool.write(archive_bytes)
        spool.seek(0)
        return spool

    monkeypatch.setattr(gateway, "_github", fake_github)
    monkeypatch.setattr(gateway, "_download_redirect_to_spool", fake_download)
    response = client.get(
        "/v1/jobs/12345/asset",
        params={"job_id": job_id},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "model/gltf-binary"
    assert int(response.headers["content-length"]) == glb_size
    assert response.content == glb
