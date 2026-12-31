from __future__ import annotations

import time

from fastapi.testclient import TestClient

from hallsforge import Mesh, export_glb
from server.app.main import create_app


def fake_worker(script, job_dir, host_job_dir, on_log):
    on_log("HALLSFORGE_STAGE: script_running")
    export_glb(Mesh.cube(), job_dir / "output.glb", name="Test Cube")
    on_log("HALLSFORGE_STAGE: exporting")


def make_client(tmp_path):
    app = create_app(
        api_token="test-token",
        data_dir=tmp_path,
        host_data_dir=tmp_path,
        worker_executor=fake_worker,
    )
    return TestClient(app)


def test_health_is_public(tmp_path):
    with make_client(tmp_path) as client:
        response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_generation_requires_bearer_token(tmp_path):
    with make_client(tmp_path) as client:
        response = client.post("/v1/generations", json={"script": "pass"})
    assert response.status_code == 401


def test_generation_builds_and_downloads_valid_glb(tmp_path):
    with make_client(tmp_path) as client:
        created = client.post(
            "/v1/generations",
            headers={"Authorization": "Bearer test-token"},
            json={"script": "from hallsforge import Mesh\n"},
        )
        assert created.status_code == 202
        job_id = created.json()["id"]

        status = None
        for _ in range(100):
            status = client.get(
                f"/v1/generations/{job_id}",
                headers={"Authorization": "Bearer test-token"},
            )
            if status.json()["status"] in {"completed", "failed"}:
                break
            time.sleep(0.02)

        assert status is not None
        assert status.json()["status"] == "completed", status.json()
        assert status.json()["progress"] == 100
        asset = client.get(
            f"/v1/generations/{job_id}/asset",
            headers={"Authorization": "Bearer test-token"},
        )
        assert asset.status_code == 200
        assert asset.content[:4] == b"glTF"


def test_empty_script_is_rejected(tmp_path):
    with make_client(tmp_path) as client:
        response = client.post(
            "/v1/generations",
            headers={"Authorization": "Bearer test-token"},
            json={"script": ""},
        )
    assert response.status_code == 422


def test_missing_job_is_not_found(tmp_path):
    with make_client(tmp_path) as client:
        response = client.get(
            "/v1/generations/not-a-real-job",
            headers={"Authorization": "Bearer test-token"},
        )
    assert response.status_code == 404
