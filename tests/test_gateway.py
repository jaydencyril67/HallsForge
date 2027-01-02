from __future__ import annotations

import base64
import io
import struct
import tempfile
import zipfile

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


def _run(job_id, run_id=12345):
    return {
        "id": run_id,
        "display_title": f"HallsForge generation | {job_id}",
        "status": "in_progress",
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


def test_job_submission_dispatches_and_returns_matching_run(monkeypatch):
    job_id = "a" * 32
    script = "x" * (1024 * 1024)
    calls = []
    run_list_calls = 0

    async def fake_github(method, path, **kwargs):
        nonlocal run_list_calls
        calls.append((method, path, kwargs))
        if method == "POST" and path == "/git/blobs":
            return FakeResponse(201, {"sha": "a" * 40})
        if method == "POST":
            assert path.endswith("/actions/workflows/generate-asset.yml/dispatches")
            return FakeResponse(204, {})
        assert path.endswith("/actions/workflows/generate-asset.yml/runs")
        run_list_calls += 1
        if run_list_calls == 1:
            return FakeResponse(200, {"workflow_runs": []})
        return FakeResponse(200, {"workflow_runs": [_run(job_id)]})

    monkeypatch.setattr(gateway, "_github", fake_github)
    response = client.post(
        "/v1/jobs",
        json={"job_id": job_id, "script": script},
        headers={"CF-Connecting-IP": "203.0.113.8"},
    )
    assert response.status_code == 200
    assert response.json() == {"job_id": job_id, "run_id": 12345, "status": "queued"}
    assert calls[0][0] == "GET"
    blob_request = next(kwargs for method, path, kwargs in calls if path == "/git/blobs")
    assert base64.b64decode(blob_request["json"]["content"]) == script.encode("utf-8")
    dispatch = next(kwargs for method, path, kwargs in calls if path.endswith("/dispatches"))
    assert dispatch["json"]["inputs"]["script_blob_sha"] == "a" * 40
    assert "script" not in dispatch["json"]["inputs"]


def test_textured_job_dispatches_only_validated_imagekit_ids(monkeypatch):
    job_id = "c" * 32
    texture_id = "d" * 32
    captured = {}

    async def fake_validate(ids):
        assert ids == [texture_id]

    async def fake_github(method, path, **kwargs):
        if method == "POST" and path == "/git/blobs":
            return FakeResponse(201, {"sha": "b" * 40})
        captured.update(method=method, path=path, kwargs=kwargs)
        return FakeResponse(204, {})

    async def fake_existing(received_job_id):
        return None

    async def fake_find(received_job_id):
        return 76543

    monkeypatch.setattr(gateway, "validate_texture_selection", fake_validate)
    monkeypatch.setattr(gateway, "_github", fake_github)
    monkeypatch.setattr(gateway, "_existing_run", fake_existing)
    monkeypatch.setattr(gateway, "_find_run", fake_find)
    response = client.post(
        "/v1/jobs",
        json={
            "job_id": job_id,
            "script": "print('textured')",
            "texture_mode": "TEXTURED",
            "texture_ids": [texture_id],
        },
        headers={"CF-Connecting-IP": "203.0.113.8"},
    )
    assert response.status_code == 200
    assert response.json()["run_id"] == 76543
    inputs = captured["kwargs"]["json"]["inputs"]
    assert inputs["texture_mode"] == "TEXTURED"
    assert inputs["texture_ids"] == '["' + texture_id + '"]'
    assert inputs["script"] == "print('textured')"
    assert "script_blob_sha" not in inputs


def test_textured_job_requires_at_least_one_imagekit_texture_id():
    response = client.post(
        "/v1/jobs",
        json={
            "job_id": "e" * 32,
            "script": "print('missing textures')",
            "texture_mode": "TEXTURED",
            "texture_ids": [],
        },
        headers={"CF-Connecting-IP": "203.0.113.8"},
    )
    assert response.status_code == 422


def test_retried_job_submission_returns_existing_run_without_dispatch(monkeypatch):
    job_id = "9" * 32
    recent_runs = [_run(job_id, run_id=45678)]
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


def test_eleventh_generation_is_rejected_when_ten_runs_are_active(monkeypatch):
    recent_runs = [_run(f"{index:032x}", run_id=30000 + index) for index in range(10)]

    async def fake_github(method, path, **kwargs):
        if method == "GET":
            return FakeResponse(200, {"workflow_runs": recent_runs})
        assert method == "POST"
        return FakeResponse(204, {})

    async def fake_find(job_id):
        return 98765

    monkeypatch.setattr(gateway, "_github", fake_github)
    monkeypatch.setattr(gateway, "_find_run", fake_find)
    response = client.post(
        "/v1/jobs",
        json={"job_id": "c" * 32, "script": "print('unlimited')"},
    )
    assert response.status_code == 429
    assert "All 10 generation slots are occupied" in response.json()["detail"]


def test_completed_runs_release_generation_capacity(monkeypatch):
    completed_runs = [
        {**_run(f"{index:032x}", run_id=40000 + index), "status": "completed"}
        for index in range(10)
    ]

    async def fake_github(method, path, **kwargs):
        if method == "GET":
            return FakeResponse(200, {"workflow_runs": completed_runs})
        if path == "/git/blobs":
            return FakeResponse(201, {"sha": "e" * 40})
        assert path.endswith("/actions/workflows/generate-asset.yml/dispatches")
        return FakeResponse(204, {})

    async def fake_find(job_id):
        return 87654

    monkeypatch.setattr(gateway, "_github", fake_github)
    monkeypatch.setattr(gateway, "_find_run", fake_find)
    response = client.post(
        "/v1/jobs",
        json={"job_id": "f" * 32, "script": "print('slot released')"},
    )
    assert response.status_code == 200
    assert response.json()["run_id"] == 87654


def test_utf8_byte_limit_is_enforced_after_json_parsing():
    response = client.post(
        "/v1/jobs",
        json={"job_id": "d" * 32, "script": "é" * 600000},
        headers={"CF-Connecting-IP": "203.0.113.10"},
    )
    assert response.status_code == 413
    assert "1 MB" in response.json()["detail"]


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
