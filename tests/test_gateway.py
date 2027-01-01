from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient

from server.gateway import app as gateway


client = TestClient(gateway.app)


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def gateway_environment(monkeypatch):
    monkeypatch.setenv("HALLSFORGE_GITHUB_TOKEN", "test-server-token")
    gateway._submit_history.clear()


def test_gateway_health_never_exposes_server_credential(monkeypatch):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "engine_version": "0.11.0",
        "github_configured": True,
    }
    assert "test-server-token" not in response.text


def test_job_submission_dispatches_and_returns_matching_run(monkeypatch):
    job_id = "a" * 32
    calls = []

    async def fake_github(method, path, **kwargs):
        calls.append((method, path))
        if method == "POST":
            return FakeResponse(204, {})
        assert path.endswith("/actions/workflows/generate-asset.yml/runs")
        return FakeResponse(200, {
            "workflow_runs": [{
                "id": 12345,
                "display_title": "HallsForge generation | " + job_id,
            }]
        })

    monkeypatch.setattr(gateway, "_github", fake_github)
    response = client.post("/v1/jobs", json={"job_id": job_id, "script": "print('hello')"})
    assert response.status_code == 200
    assert response.json() == {"job_id": job_id, "run_id": 12345, "status": "queued"}
    assert calls[0][0] == "POST"


def test_utf8_byte_limit_is_enforced_after_json_parsing():
    job_id = "b" * 32
    response = client.post("/v1/jobs", json={"job_id": job_id, "script": "é" * 25000})
    assert response.status_code == 413
    assert "48 KB" in response.json()["detail"]


@pytest.mark.parametrize("route", ["/v1/jobs/12345", "/v1/jobs/12345/error"])
def test_job_reads_reject_invalid_capability_id(route):
    response = client.get(route, params={"job_id": "not-a-job-id"})
    assert response.status_code == 422


def test_job_status_is_not_disclosed_for_another_job_id(monkeypatch):
    requested = "c" * 32
    other = "d" * 32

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


def test_matching_job_can_read_its_status(monkeypatch):
    job_id = "e" * 32

    async def fake_github(method, path, **kwargs):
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
    assert response.json()["conclusion"] == "success"
