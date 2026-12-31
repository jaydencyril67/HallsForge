from __future__ import annotations

import asyncio
import hmac
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from hallsforge import validate_glb
from .worker import run_in_docker

MAX_SCRIPT_BYTES = 64 * 1024
MAX_ASSET_BYTES = 50 * 1024 * 1024


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class GenerationRequest(BaseModel):
    script: str = Field(min_length=1, max_length=MAX_SCRIPT_BYTES)


def create_app(
    *,
    api_token: str | None = None,
    data_dir: str | Path | None = None,
    host_data_dir: str | Path | None = None,
    worker_executor: Callable | None = None,
) -> FastAPI:
    app = FastAPI(
        title="HallsForge Generation API",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
    )
    root = Path(data_dir or os.getenv("HALLSFORGE_DATA_DIR", "/srv/hallsforge/data"))
    host_root = Path(
        host_data_dir or os.getenv("HALLSFORGE_DATA_HOST_PATH", str(root))
    )
    root.mkdir(parents=True, exist_ok=True)
    app.state.api_token = api_token if api_token is not None else os.getenv("HALLSFORGE_API_TOKEN", "")
    app.state.data_dir = root
    app.state.host_data_dir = host_root
    app.state.jobs: dict[str, dict] = {}
    app.state.worker_executor = worker_executor or run_in_docker
    app.state.semaphore = asyncio.Semaphore(2)

    async def authenticate(authorization: str | None = Header(default=None)) -> None:
        expected = app.state.api_token
        if not expected:
            raise HTTPException(status_code=503, detail="Generation API is not configured.")
        scheme, _, supplied = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not supplied or not hmac.compare_digest(supplied, expected):
            raise HTTPException(status_code=401, detail="A valid bearer token is required.")

    async def run_job(job_id: str, script: str) -> None:
        job = app.state.jobs[job_id]
        job_dir = app.state.data_dir / "jobs" / job_id
        host_job_dir = app.state.host_data_dir / "jobs" / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        try:
            async with app.state.semaphore:
                job.update(status="running", stage="Starting isolated worker", progress=12, updated_at=utc_now())

                def on_log(line: str) -> None:
                    if line:
                        job["logs"] = (job["logs"] + [line[-1000:]])[-80:]
                        if "HALLSFORGE_STAGE: script_running" in line:
                            job.update(stage="Building geometry", progress=35, updated_at=utc_now())
                        elif "HALLSFORGE_STAGE: exporting" in line:
                            job.update(stage="Exporting GLB", progress=82, updated_at=utc_now())

                await asyncio.to_thread(
                    app.state.worker_executor,
                    script,
                    job_dir,
                    host_job_dir,
                    on_log,
                )
                job.update(stage="Validating GLB", progress=94, updated_at=utc_now())
                output = job_dir / "output.glb"
                if not output.is_file() or output.is_symlink():
                    raise RuntimeError("The script must export a file named output.glb.")
                if output.stat().st_size > MAX_ASSET_BYTES:
                    raise RuntimeError("Generated GLB exceeds the 50 MB asset limit.")
                validate_glb(output)
                asset_name = f"hallsforge-{job_id[:8]}.glb"
                job.update(
                    status="completed",
                    stage="Generation complete",
                    progress=100,
                    asset_name=asset_name,
                    asset_size=output.stat().st_size,
                    updated_at=utc_now(),
                )
            # Keep completed assets in the server data directory for later download.
        except Exception as exc:
            job.update(
                status="failed",
                stage="Generation failed",
                progress=0,
                error=str(exc)[:1200],
                updated_at=utc_now(),
            )

    @app.get("/v1/health")
    async def health() -> dict:
        return {"service": "hallsforge-generation-api", "status": "ok", "api_version": "0.1.0"}

    @app.post("/v1/generations", dependencies=[authenticate], status_code=202)
    async def create_generation(request: GenerationRequest) -> dict:
        if len(request.script.encode("utf-8")) > MAX_SCRIPT_BYTES:
            raise HTTPException(status_code=413, detail="Script exceeds the 64 KB limit.")
        job_id = uuid.uuid4().hex
        job = {
            "id": job_id,
            "status": "queued",
            "stage": "Queued",
            "progress": 2,
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "logs": [],
        }
        app.state.jobs[job_id] = job
        asyncio.create_task(run_job(job_id, request.script))
        return {"id": job_id, "status": job["status"], "status_url": f"/v1/generations/{job_id}"}

    @app.get("/v1/generations/{job_id}", dependencies=[authenticate])
    async def generation_status(job_id: str) -> dict:
        job = app.state.jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Generation was not found.")
        return dict(job)

    @app.get("/v1/generations/{job_id}/asset", dependencies=[authenticate])
    async def generation_asset(job_id: str):
        job = app.state.jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Generation was not found.")
        if job["status"] != "completed":
            raise HTTPException(status_code=409, detail="The asset is not ready yet.")
        asset = app.state.data_dir / "jobs" / job_id / "output.glb"
        if not asset.is_file():
            raise HTTPException(status_code=404, detail="Generated asset is no longer available.")
        return FileResponse(
            asset,
            media_type="model/gltf-binary",
            filename=job["asset_name"],
        )

    return app


app = create_app()
