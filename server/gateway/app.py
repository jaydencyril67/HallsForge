"""Private-credential GitHub Actions gateway for the HallsForge Android client."""
from __future__ import annotations
import asyncio
import io
import os
import re
import struct
import time
import zipfile
from collections import defaultdict, deque
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

GITHUB_API = "https://api.github.com"
REPOSITORY = os.getenv("HALLSFORGE_REPOSITORY", "jaydencyril67/HallsForge")
WORKFLOW = "generate-asset.yml"
MAX_SCRIPT_BYTES = 48 * 1024
MAX_GLB_BYTES = 50 * 1024 * 1024
API_VERSION = "2026-03-10"
app = FastAPI(title="HallsForge Generation Gateway", version="0.10.0")
_submit_history: dict[str, deque[float]] = defaultdict(deque)


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    script: str = Field(min_length=1, max_length=MAX_SCRIPT_BYTES)


def _token() -> str:
    token = os.getenv("HALLSFORGE_GITHUB_TOKEN", "").strip()
    if not token:
        raise HTTPException(503, "Generation gateway is not configured.")
    return token


def _request_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",", 1)[0].strip() if forwarded else (request.client.host if request.client else "unknown")


def _limit_submissions(ip: str):
    now = time.monotonic()
    recent = _submit_history[ip]
    while recent and now - recent[0] > 3600:
        recent.popleft()
    if len(recent) >= 5:
        raise HTTPException(429, "Generation limit reached for this network address. Try again later.")
    recent.append(now)


async def _github(method: str, path: str, **kwargs) -> httpx.Response:
    headers = {
        "Authorization": "Bearer " + _token(),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": "HallsForge-Generation-Gateway",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=15.0)) as client:
        response = await client.request(method, GITHUB_API + "/repos/" + REPOSITORY + path,
                                        headers=headers, **kwargs)
    if response.status_code >= 400:
        try:
            detail = response.json().get("message") or "GitHub Actions request failed."
        except Exception:
            detail = "GitHub Actions request failed."
        raise HTTPException(502, detail)
    return response


async def _find_run(job_id: str) -> int:
    for _ in range(24):
        response = await _github(
            "GET", "/actions/workflows/" + WORKFLOW + "/runs",
            params={"event": "workflow_dispatch", "branch": "main", "per_page": 30},
        )
        for run in response.json().get("workflow_runs", []):
            title = str(run.get("display_title", "")) + " " + str(run.get("name", ""))
            if job_id in title and int(run.get("id") or 0):
                return int(run["id"])
        await asyncio.sleep(1.0)
    raise HTTPException(504, "GitHub accepted the job but its workflow run was not discovered.")


@app.get("/health")
async def health():
    return {"status": "ok", "engine_version": "0.10.0",
            "github_configured": bool(os.getenv("HALLSFORGE_GITHUB_TOKEN", "").strip())}


@app.post("/v1/jobs")
async def create_job(payload: JobRequest, request: Request):
    if not payload.script.strip():
        raise HTTPException(422, "The generation script is empty.")
    if len(payload.script.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise HTTPException(413, "The script exceeds the 48 KB limit.")
    _limit_submissions(_request_ip(request))
    await _github(
        "POST", "/actions/workflows/" + WORKFLOW + "/dispatches",
        json={"ref": "main", "inputs": {"job_id": payload.job_id, "script": payload.script}},
    )
    run_id = await _find_run(payload.job_id)
    return {"job_id": payload.job_id, "run_id": run_id, "status": "queued"}


@app.get("/v1/jobs/{run_id}")
async def _verify_job_run(run_id: int, job_id: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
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
        return {"status": status, "conclusion": conclusion, "progress": 100,
                "stage": "Generation " + conclusion}
    jobs = (await _github("GET", "/actions/runs/" + str(run_id) + "/jobs",
                          params={"per_page": 20})).json().get("jobs", [])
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
    progress = (14 if "validate" in lower else 30 if "build" in lower else
                62 if "run script" in lower else 92 if "upload" in lower else
                4 if status == "queued" else min(88, 7 + completed * 7))
    return {"status": status, "conclusion": conclusion, "progress": progress,
            "stage": current or ("Waiting for a GitHub runner" if status == "queued" else "Preparing generation job")}


async def _download_redirect(path: str) -> bytes:
    response = await _github("GET", path)
    if response.status_code not in (301, 302, 303, 307, 308):
        raise HTTPException(502, "GitHub did not return a download redirect.")
    location = response.headers.get("location", "")
    if not location.startswith("https://"):
        raise HTTPException(502, "GitHub returned an invalid download redirect.")
    async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
        downloaded = await client.get(location)
    if downloaded.status_code != 200:
        raise HTTPException(502, "GitHub download failed.")
    return downloaded.content


@app.get("/v1/jobs/{run_id}/error")
async def job_error(run_id: int, job_id: str):
    await _verify_job_run(run_id, job_id)
    jobs = (await _github("GET", "/actions/runs/" + str(run_id) + "/jobs",
                          params={"per_page": 20})).json().get("jobs", [])
    failed = next((int(job["id"]) for job in jobs
                   if job.get("conclusion") == "failure" and job.get("id")), 0)
    if not failed:
        return {"error": ""}
    archive = await _download_redirect("/actions/jobs/" + str(failed) + "/logs")
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
            for name in zipped.namelist():
                if name.endswith("/"):
                    continue
                log = zipped.read(name)[:2 * 1024 * 1024].decode("utf-8", errors="replace")
                found = re.search(r"GENERATION_ERROR:\s*([^\r\n]+)", log)
                if found:
                    return {"error": found.group(1).strip()}
    except zipfile.BadZipFile:
        raise HTTPException(502, "GitHub returned invalid generation diagnostics.")
    return {"error": ""}


@app.get("/v1/jobs/{run_id}/asset")
async def download_asset(run_id: int, job_id: str):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise HTTPException(422, "Invalid generation job ID.")
    run = await _verify_job_run(run_id, job_id)
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        raise HTTPException(409, "Generation is not complete.")
    name = "hallsforge-" + job_id
    items = (await _github("GET", "/actions/runs/" + str(run_id) + "/artifacts",
                           params={"name": name, "per_page": 10})).json().get("artifacts", [])
    artifact = next((item for item in items if item.get("name") == name and not item.get("expired")), None)
    if not artifact:
        raise HTTPException(404, "Generated GLB artifact is not available.")
    archive = await _download_redirect("/actions/artifacts/" + str(int(artifact["id"])) + "/zip")
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
            candidates = [item for item in zipped.namelist() if item.split("/")[-1] == "output.glb"]
            if len(candidates) != 1:
                raise HTTPException(422, "Artifact must contain exactly one output.glb.")
            info = zipped.getinfo(candidates[0])
            if info.file_size < 20 or info.file_size > MAX_GLB_BYTES:
                raise HTTPException(413, "Generated GLB is incomplete or exceeds the 50 MB limit.")
            data = zipped.read(candidates[0])
    except zipfile.BadZipFile:
        raise HTTPException(502, "GitHub returned an invalid artifact archive.")
    if len(data) < 20:
        raise HTTPException(422, "Generated GLB is incomplete.")
    magic, version, declared = struct.unpack_from("<4sII", data)
    if magic != b"glTF" or version != 2 or declared != len(data):
        raise HTTPException(422, "Generated file is not a valid GLB 2.0 asset.")
    return Response(content=data, media_type="model/gltf-binary",
                    headers={"Content-Disposition": 'attachment; filename="output.glb"',
                             "Cache-Control": "no-store"})
