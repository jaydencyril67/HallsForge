"""Restart-safe GitHub Actions gateway for the HallsForge Android client."""
from __future__ import annotations

import asyncio
import base64
from importlib.metadata import version as package_version
import json
import logging
import os
import re
import struct
import tempfile
import zipfile
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

try:
    from .imagekit_textures import router as imagekit_texture_router, validate_texture_selection
except ImportError:
    from imagekit_textures import router as imagekit_texture_router, validate_texture_selection

try:
    from .library import router as library_router
except ImportError:
    from library import router as library_router

GITHUB_API = "https://api.github.com"
REPOSITORY = os.getenv("HALLSFORGE_REPOSITORY", "jaydencyril67/HallsForge")
WORKFLOW = "generate-asset.yml"
MAX_SCRIPT_BYTES = 1024 * 1024
MAX_ACTIVE_GENERATIONS = 10
DIRECT_DISPATCH_SCRIPT_BYTES = 48 * 1024
MAX_GLB_BYTES = 50 * 1024 * 1024
MAX_ARTIFACT_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_LOG_ARCHIVE_BYTES = 25 * 1024 * 1024
SPOOL_MEMORY_BYTES = 8 * 1024 * 1024
API_VERSION = "2026-03-10"
ENGINE_VERSION = package_version("hallsforge")


app = FastAPI(title="HallsForge Generation Gateway", version=ENGINE_VERSION)
app.include_router(library_router)
app.include_router(imagekit_texture_router)

logger = logging.getLogger("hallsforge.gateway")


_submission_lock = asyncio.Lock()


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    script: str = Field(min_length=1, max_length=MAX_SCRIPT_BYTES)
    texture_mode: str = Field(default="TEXTURELESS", max_length=16)
    texture_ids: list[str] = Field(default_factory=list, max_length=128)


def _token() -> str:
    token = os.getenv("HALLSFORGE_GITHUB_TOKEN", "").strip()
    if not token:
        raise HTTPException(503, "Generation gateway is not configured.")
    return token


async def _github(method: str, path: str, **kwargs) -> httpx.Response:
    headers = {
        "Authorization": "Bearer " + _token(),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": "HallsForge-Generation-Gateway",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=15.0)) as client:
            response = await client.request(
                method, GITHUB_API + "/repos/" + REPOSITORY + path,
                headers=headers, **kwargs,
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "GitHub did not respond before the gateway timeout.") from exc
    except httpx.RequestError as exc:
        raise HTTPException(502, "The gateway could not reach GitHub.") from exc

    if response.status_code >= 400:
        try:
            detail = response.json().get("message") or "GitHub Actions request failed."
        except Exception:
            detail = "GitHub Actions request failed."
        raise HTTPException(502, detail)
    return response


async def _workflow_runs() -> list[dict]:
    response = await _github(
        "GET", "/actions/workflows/" + WORKFLOW + "/runs",
        params={"event": "workflow_dispatch", "branch": "main", "per_page": 100},
    )
    payload = response.json()
    return payload.get("workflow_runs", []) if isinstance(payload, dict) else []


async def _existing_run(job_id: str) -> int | None:
    """Recover an existing dispatch for this job ID; do not impose usage quotas."""
    for run in await _workflow_runs():
        title = str(run.get("display_title", "")) + " " + str(run.get("name", ""))
        existing_run_id = int(run.get("id") or 0)
        if job_id in title and existing_run_id > 0:
            return existing_run_id
    return None


async def _find_run(job_id: str) -> int:
    for _ in range(24):
        for run in await _workflow_runs():
            title = str(run.get("display_title", "")) + " " + str(run.get("name", ""))
            if job_id in title and int(run.get("id") or 0):
                return int(run["id"])
        await asyncio.sleep(1.0)
    raise HTTPException(504, "GitHub accepted the job but its workflow run was not discovered.")



@app.get("/health")
async def health():
    return {
        "status": "ok",
        "engine_version": ENGINE_VERSION,
        "github_configured": bool(os.getenv("HALLSFORGE_GITHUB_TOKEN", "").strip()),
    }


@app.get("/ping")
async def ping():
    """Lightweight heartbeat endpoint for external uptime monitors."""
    return {
        "status": "pong",
        "service": "HallsForge Generation Gateway",
        "engine_version": ENGINE_VERSION,
    }


@app.post("/v1/jobs")
async def create_job(payload: JobRequest, request: Request):
    if not payload.script.strip():
        raise HTTPException(422, "The generation script is empty.")
    if len(payload.script.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise HTTPException(413, "The script exceeds the 1 MB limit.")

    texture_mode = payload.texture_mode.strip().upper()
    if texture_mode not in {"TEXTURED", "TEXTURELESS"}:
        raise HTTPException(422, "texture_mode must be TEXTURED or TEXTURELESS.")
    texture_ids = list(dict.fromkeys(payload.texture_ids))
    if texture_mode == "TEXTURED":
        if not texture_ids or len(texture_ids) > 128 or any(not re.fullmatch(r"[0-9a-f]{32}", item) for item in texture_ids):
            raise HTTPException(422, "TEXTURED generation requires 1 to 128 valid ImageKit texture IDs.")
    elif texture_ids:
        raise HTTPException(422, "Texture IDs cannot be supplied in TEXTURELESS mode.")
    if texture_mode == "TEXTURED":
        await validate_texture_selection(texture_ids)

    # Keep capacity check + dispatch atomic within this gateway process. Completed
    # workflows immediately release a slot; queued and in-progress workflows occupy one.
    async with _submission_lock:
        existing_run_id = await _existing_run(payload.job_id)
        if existing_run_id:
            run_id = existing_run_id
        else:
            active = sum(
                1 for run in await _workflow_runs()
                if str(run.get("status", "")).lower() in {
                    "queued", "in_progress", "waiting", "requested", "pending"
                }
            )
            if active >= MAX_ACTIVE_GENERATIONS:
                raise HTTPException(
                    429,
                    "All 10 generation slots are occupied. Wait for one or more generations to finish, then try again.",
                )

            # Keep small scripts on the original dispatch path. Larger sources use
            # a Git blob because workflow_dispatch inputs cannot carry a 1 MB script.
            script_input = {}
            script_bytes = payload.script.encode("utf-8")
            if len(script_bytes) <= DIRECT_DISPATCH_SCRIPT_BYTES:
                script_input["script"] = payload.script
            else:
                blob = await _github(
                    "POST", "/git/blobs",
                    json={
                        "content": base64.b64encode(script_bytes).decode("ascii"),
                        "encoding": "base64",
                    },
                )
                script_blob_sha = str(blob.json().get("sha", ""))
                if not re.fullmatch(r"[0-9a-f]{40}", script_blob_sha):
                    raise HTTPException(502, "GitHub did not return a valid source-script reference.")
                script_input["script_blob_sha"] = script_blob_sha

            await _github(
                "POST", "/actions/workflows/" + WORKFLOW + "/dispatches",
                json={
                    "ref": "main",
                    "inputs": {
                        "job_id": payload.job_id,
                        **script_input,
                        "texture_mode": texture_mode,
                        "texture_ids": json.dumps(texture_ids, separators=(",", ":")),
                    },
                },
            )
            run_id = await _find_run(payload.job_id)

    return {"job_id": payload.job_id, "run_id": run_id, "status": "queued"}


async def _verify_job_run(run_id: int, job_id: str) -> dict:
    if run_id <= 0 or not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise HTTPException(422, "Invalid generation job ID.")
    run = (await _github("GET", "/actions/runs/" + str(run_id))).json()
    title = str(run.get("display_title", "")) + " " + str(run.get("name", ""))
    if job_id not in title:
        raise HTTPException(404, "Generation job was not found.")
    return run


@app.get("/v1/jobs/{run_id}")
async def job_progress(run_id: int, job_id: str):
    run = await _verify_job_run(run_id, job_id)
    status, conclusion = str(run.get("status", "queued")), str(run.get("conclusion") or "")
    if status == "completed":
        return {
            "status": status,
            "conclusion": conclusion,
            "progress": 100,
            "stage": "Generation " + conclusion,
        }

    jobs = (await _github(
        "GET", "/actions/runs/" + str(run_id) + "/jobs",
        params={"per_page": 20},
    )).json().get("jobs", [])
    current, completed = "", 0
    for job in jobs:
        for step in job.get("steps", []):
            if step.get("status") == "completed":
                completed += 1
            if step.get("status") == "in_progress":
                current = str(step.get("name", ""))
                break
        if current:
            break
    lower = current.lower()
    progress = (
        14 if "validate" in lower else
        30 if "build" in lower else
        62 if "run script" in lower else
        92 if "upload" in lower else
        4 if status == "queued" else min(88, 7 + completed * 7)
    )
    return {
        "status": status,
        "conclusion": conclusion,
        "progress": progress,
        "stage": current or (
            "Waiting for a GitHub runner" if status == "queued"
            else "Preparing generation job"
        ),
    }


async def _download_redirect_to_spool(path: str, max_bytes: int) -> tempfile.SpooledTemporaryFile:
    response = await _github("GET", path)
    if response.status_code not in (301, 302, 303, 307, 308):
        raise HTTPException(502, "GitHub did not return a download redirect.")

    location = response.headers.get("location", "")
    parsed = urlparse(location)
    if parsed.scheme != "https" or not parsed.netloc:
        raise HTTPException(502, "GitHub returned an invalid download redirect.")

    spool = tempfile.SpooledTemporaryFile(max_size=SPOOL_MEMORY_BYTES, mode="w+b")
    total = 0
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(120.0, connect=15.0),
            follow_redirects=True,
        ) as client:
            async with client.stream("GET", location) as downloaded:
                if downloaded.status_code != 200:
                    raise HTTPException(502, "GitHub download failed.")
                length = downloaded.headers.get("content-length", "")
                if length.isdecimal() and int(length) > max_bytes:
                    raise HTTPException(413, "The downloaded archive exceeds the gateway limit.")
                async for chunk in downloaded.aiter_bytes(1024 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        raise HTTPException(413, "The downloaded archive exceeds the gateway limit.")
                    spool.write(chunk)
        if total == 0:
            raise HTTPException(502, "GitHub returned an empty download.")
        spool.seek(0)
        return spool
    except httpx.TimeoutException as exc:
        spool.close()
        raise HTTPException(504, "The GitHub download timed out.") from exc
    except httpx.RequestError as exc:
        spool.close()
        raise HTTPException(502, "The GitHub download could not be completed.") from exc
    except Exception:
        spool.close()
        raise


@app.get("/v1/jobs/{run_id}/error")
async def job_error(run_id: int, job_id: str):
    await _verify_job_run(run_id, job_id)
    jobs = (await _github(
        "GET", "/actions/runs/" + str(run_id) + "/jobs",
        params={"per_page": 50},
    )).json().get("jobs", [])
    failed_job = next((
        job for job in jobs
        if job.get("conclusion") == "failure" and job.get("id")
    ), None)
    if not failed_job:
        return {
            "error": "The workflow failed, but GitHub did not report a failed job.",
            "category": "WORKFLOW_FAILURE",
            "job": None,
            "step": None,
            "run_id": run_id,
            "logs_available": False,
        }
    failed_step = next((
        step for step in (failed_job.get("steps") or [])
        if step.get("conclusion") == "failure"
    ), None)
    result = {
        "error": "The workflow job failed. Open the workflow logs for the full runner output.",
        "category": "WORKFLOW_FAILURE",
        "job": failed_job.get("name") or "Generation worker",
        "step": (failed_step or {}).get("name"),
        "run_id": run_id,
        "logs_available": True,
    }
    archive = await _download_redirect_to_spool(
        "/actions/jobs/" + str(failed_job["id"]) + "/logs",
        MAX_LOG_ARCHIVE_BYTES,
    )
    try:
        try:
            with zipfile.ZipFile(archive) as zipped:
                log_files = []
                for info in zipped.infolist():
                    if info.is_dir():
                        continue
                    with zipped.open(info) as log_file:
                        log = log_file.read(4 * 1024 * 1024).decode("utf-8", errors="replace")
                    log_files.append((info.filename, log))
                for filename, log in log_files:
                    found = re.search(r"GENERATION_ERROR:\\s*([^\\r\\n]+)", log)
                    if found:
                        lines = log.splitlines()
                        marker_line = next((i for i, line in enumerate(lines) if "GENERATION_ERROR:" in line), 0)
                        excerpt = "\\n".join(lines[max(0, marker_line - 8):min(len(lines), marker_line + 24)])
                        result.update({
                            "error": found.group(1).strip(),
                            "category": "SCRIPT_OR_ENGINE_ERROR",
                            "log_file": filename,
                            "log_excerpt": excerpt[-12000:],
                        })
                        return result
                for filename, log in log_files:
                    useful = [line for line in log.splitlines()
                              if re.search(r"(?i)(error|failed|exception|denied|not found|timed out)", line)]
                    if useful:
                        result.update({
                            "category": "WORKFLOW_STEP_ERROR",
                            "log_file": filename,
                            "log_excerpt": "\\n".join(useful[-35:])[-12000:],
                        })
                        break
        except zipfile.BadZipFile as exc:
            raise HTTPException(502, "GitHub returned an invalid generation log archive.") from exc
        return result
    finally:
        archive.close()


@app.get("/v1/jobs/{run_id}/asset")
async def download_asset(run_id: int, job_id: str):
    run = await _verify_job_run(run_id, job_id)
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        raise HTTPException(409, "Generation is not complete.")

    name = "hallsforge-" + job_id
    items = (await _github(
        "GET", "/actions/runs/" + str(run_id) + "/artifacts",
        params={"name": name, "per_page": 10},
    )).json().get("artifacts", [])
    artifact = next((
        item for item in items
        if item.get("name") == name and not item.get("expired")
    ), None)
    if not artifact:
        raise HTTPException(404, "Generated GLB artifact is not available or has expired.")

    archive_file = await _download_redirect_to_spool(
        "/actions/artifacts/" + str(int(artifact["id"])) + "/zip",
        MAX_ARTIFACT_ARCHIVE_BYTES,
    )
    try:
        try:
            with zipfile.ZipFile(archive_file) as zipped:
                candidates = [
                    info for info in zipped.infolist()
                    if not info.is_dir() and info.filename.split("/")[-1] == "output.glb"
                ]
                if len(candidates) != 1:
                    raise HTTPException(422, "Artifact must contain exactly one output.glb.")
                info = candidates[0]
                if info.file_size < 20 or info.file_size > MAX_GLB_BYTES:
                    raise HTTPException(413, "Generated GLB is incomplete or exceeds the 50 MB limit.")
                with zipped.open(info) as member:
                    header = member.read(12)
        except zipfile.BadZipFile as exc:
            raise HTTPException(502, "GitHub returned an invalid artifact archive.") from exc
        except KeyError as exc:
            raise HTTPException(502, "GitHub returned an incomplete artifact archive.") from exc

        if len(header) != 12:
            raise HTTPException(422, "Generated GLB is incomplete.")
        magic, version, declared_size = struct.unpack("<4sII", header)
        if magic != b"glTF" or version != 2 or declared_size != info.file_size:
            raise HTTPException(422, "Generated file is not a valid GLB 2.0 asset.")

    except Exception:
        archive_file.close()
        raise

    def stream_glb():
        sent = 0
        try:
            archive_file.seek(0)
            with zipfile.ZipFile(archive_file) as zipped:
                with zipped.open(info) as member:
                    current_header = member.read(12)
                    if current_header != header:
                        raise RuntimeError("The generated GLB changed while preparing the response.")
                    sent = len(current_header)
                    yield current_header
                    while True:
                        chunk = member.read(1024 * 1024)
                        if not chunk:
                            break
                        sent += len(chunk)
                        if sent > info.file_size:
                            raise RuntimeError("Generated GLB exceeded its declared size.")
                        yield chunk
                    if sent != info.file_size:
                        raise RuntimeError("Generated GLB was truncated during download.")
        finally:
            archive_file.close()

    return StreamingResponse(
        stream_glb(),
        media_type="model/gltf-binary",
        headers={
            "Content-Disposition": 'attachment; filename="output.glb"',
            "Content-Length": str(info.file_size),
            "Cache-Control": "no-store",
        },
    )
