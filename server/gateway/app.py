"""Restart-safe GitHub Actions gateway for the HallsForge Android client."""
from __future__ import annotations

import asyncio
import hashlib
from importlib.metadata import version as package_version
import hmac
import ipaddress
import logging
import os
import re
import secrets
import struct
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

try:
    from .texture_bundles import MAX_BUNDLE_BYTES, store_texture_bundle, read_texture_bundle
except ImportError:
    from texture_bundles import MAX_BUNDLE_BYTES, store_texture_bundle, read_texture_bundle

try:
    from .library import ensure_default_library_scripts, router as library_router
except ImportError:  # `uvicorn app:app --app-dir server/gateway`
    from library import ensure_default_library_scripts, router as library_router

GITHUB_API = "https://api.github.com"
REPOSITORY = os.getenv("HALLSFORGE_REPOSITORY", "jaydencyril67/HallsForge")
WORKFLOW = "generate-asset.yml"
MAX_SCRIPT_BYTES = 48 * 1024
MAX_GLB_BYTES = 50 * 1024 * 1024
MAX_ARTIFACT_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_LOG_ARCHIVE_BYTES = 25 * 1024 * 1024
SPOOL_MEMORY_BYTES = 8 * 1024 * 1024
API_VERSION = "2026-03-10"
ENGINE_VERSION = package_version("hallsforge")


def _positive_limit(name: str, default: int, maximum: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a whole number.") from exc
    if value < 1 or value > maximum:
        raise RuntimeError(f"{name} must be between 1 and {maximum}.")
    return value


PER_CLIENT_HOURLY_LIMIT = _positive_limit("HALLSFORGE_PER_CLIENT_HOURLY_LIMIT", 5, 100)
PER_CLIENT_DAILY_LIMIT = _positive_limit("HALLSFORGE_PER_CLIENT_DAILY_LIMIT", 20, 1000)
GLOBAL_HOURLY_LIMIT = _positive_limit("HALLSFORGE_GLOBAL_HOURLY_LIMIT", 30, 1000)
GLOBAL_DAILY_LIMIT = _positive_limit("HALLSFORGE_GLOBAL_DAILY_LIMIT", 100, 1000)

app = FastAPI(title="HallsForge Generation Gateway", version=ENGINE_VERSION)
app.include_router(library_router)

logger = logging.getLogger("hallsforge.gateway")


@app.on_event("startup")
async def seed_default_library_scripts():
    # Seed only when a slug is absent. Never overwrite an edited or published
    # administrator-owned script. A missing database must not block generation.
    try:
        inserted = await ensure_default_library_scripts()
        if inserted:
            logger.info("Seeded the Forge Door default library script.")
    except Exception as exc:
        logger.warning("Forge Door default seed was skipped (%s).", type(exc).__name__)
_submission_lock = asyncio.Lock()
_RATE_KEY_PATTERN = re.compile(r"\[client:([0-9a-f]{32})\]")


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    script: str = Field(min_length=1, max_length=MAX_SCRIPT_BYTES)
    texture_mode: str = Field(default="TEXTURELESS", max_length=16)
    texture_bundle_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    texture_token: str | None = Field(default=None, min_length=32, max_length=128)


def _token() -> str:
    token = os.getenv("HALLSFORGE_GITHUB_TOKEN", "").strip()
    if not token:
        raise HTTPException(503, "Generation gateway is not configured.")
    return token


def _request_ip(request: Request) -> str:
    # Render's public ingress is behind Cloudflare. CF-Connecting-IP is set by
    # the trusted edge; do not trust caller-controlled X-Forwarded-For values.
    candidate = request.headers.get("cf-connecting-ip", "").strip()
    if not candidate and request.client:
        candidate = request.client.host
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return "unknown"


def _rate_key_for_ip(ip_address: str) -> str:
    # Persist only a keyed digest in workflow run names, never the raw IP.
    digest = hmac.new(_token().encode("utf-8"), ip_address.encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:32]


def _parse_github_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _rate_key_from_run(run: dict) -> str | None:
    title = str(run.get("display_title", "")) + " " + str(run.get("name", ""))
    match = _RATE_KEY_PATTERN.search(title)
    return match.group(1) if match else None


def _raise_rate_limit(message: str, retry_after: int) -> None:
    raise HTTPException(
        status_code=429,
        detail=message,
        headers={"Retry-After": str(max(1, retry_after))},
    )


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


async def _enforce_submission_limits(rate_key: str, job_id: str) -> int | None:
    now = datetime.now(timezone.utc)
    hour_ago = now - timedelta(hours=1)
    day_ago = now - timedelta(days=1)
    recent_global: list[datetime] = []
    recent_client: list[datetime] = []
    runs = await _workflow_runs()

    # Make dispatch idempotent: a client retry after a cold start or lost
    # response must receive the already-created run instead of starting a
    # duplicate generation. Workflow history is also the durable quota ledger.
    for run in runs:
        title = str(run.get("display_title", "")) + " " + str(run.get("name", ""))
        existing_run_id = int(run.get("id") or 0)
        if job_id in title and existing_run_id > 0:
            return existing_run_id

    # GitHub Actions run history survives Render Free sleep/restarts, unlike
    # local files, RAM counters, and Free Key Value.
    for run in runs:
        created = _parse_github_time(run.get("created_at"))
        if created is None or created < day_ago:
            continue
        recent_global.append(created)
        if _rate_key_from_run(run) == rate_key:
            recent_client.append(created)

    global_hour = [created for created in recent_global if created >= hour_ago]
    if len(global_hour) >= GLOBAL_HOURLY_LIMIT:
        oldest = min(global_hour)
        _raise_rate_limit(
            "HallsForge is currently at its hourly generation capacity. Try again later.",
            int((oldest + timedelta(hours=1) - now).total_seconds()) + 1,
        )

    if len(recent_global) >= GLOBAL_DAILY_LIMIT:
        oldest = min(recent_global)
        _raise_rate_limit(
            "HallsForge has reached its daily generation capacity. Please try again tomorrow.",
            int((oldest + timedelta(days=1) - now).total_seconds()) + 1,
        )

    client_hour = [created for created in recent_client if created >= hour_ago]
    if len(client_hour) >= PER_CLIENT_HOURLY_LIMIT:
        oldest = min(client_hour)
        _raise_rate_limit(
            "Generation limit reached for this network address. Try again later.",
            int((oldest + timedelta(hours=1) - now).total_seconds()) + 1,
        )

    if len(recent_client) >= PER_CLIENT_DAILY_LIMIT:
        oldest = min(recent_client)
        _raise_rate_limit(
            "The daily generation limit for this network address has been reached.",
            int((oldest + timedelta(days=1) - now).total_seconds()) + 1,
        )
    return None


async def _find_run(job_id: str, rate_key: str) -> int:
    marker = "[client:" + rate_key + "]"
    for _ in range(24):
        for run in await _workflow_runs():
            title = str(run.get("display_title", "")) + " " + str(run.get("name", ""))
            if job_id in title and marker in title and int(run.get("id") or 0):
                return int(run["id"])
        await asyncio.sleep(1.0)
    raise HTTPException(504, "GitHub accepted the job but its workflow run was not discovered.")



@app.post("/v1/texture-bundles/{bundle_id}")
async def upload_texture_bundle(bundle_id: str, request: Request):
    if not re.fullmatch(r"[0-9a-f]{32}", bundle_id):
        raise HTTPException(422, "Invalid texture bundle ID.")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/zip":
        raise HTTPException(415, "Texture bundles must be uploaded as application/zip.")
    content_length = request.headers.get("content-length", "")
    if content_length.isdecimal() and int(content_length) > MAX_BUNDLE_BYTES:
        raise HTTPException(413, "Texture bundle exceeds the 40 MB upload limit.")

    chunks = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BUNDLE_BYTES:
            raise HTTPException(413, "Texture bundle exceeds the 40 MB upload limit.")
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(422, "Texture bundle upload is empty.")

    token = secrets.token_urlsafe(32)
    rate_key = _rate_key_for_ip(_request_ip(request))
    try:
        await store_texture_bundle(bundle_id, token, b"".join(chunks), rate_key)
    except ValueError as exc:
        message = str(exc)
        status_code = 429 if "upload limit" in message.lower() or "capacity reached" in message.lower() else 422
        raise HTTPException(status_code, message) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Texture bundle storage failed.")
        raise HTTPException(503, "The texture bundle store is unavailable. Check the gateway PostgreSQL connection.") from exc
    return {
        "bundle_id": bundle_id,
        "texture_token": token,
        "expires_in_seconds": 6 * 60 * 60,
        "stored_bytes": total,
    }


@app.get("/v1/texture-bundles/{bundle_id}")
async def download_texture_bundle(bundle_id: str, authorization: str | None = Header(default=None)):
    if not re.fullmatch(r"[0-9a-f]{32}", bundle_id):
        raise HTTPException(422, "Invalid texture bundle ID.")
    token = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
    if len(token) < 32:
        raise HTTPException(401, "A valid texture bundle capability token is required.")
    try:
        payload = await read_texture_bundle(bundle_id, token)
    except Exception as exc:
        logger.exception("Texture bundle retrieval failed.")
        raise HTTPException(503, "The texture bundle store is unavailable.") from exc
    if payload is None:
        raise HTTPException(404, "Texture bundle was not found, has expired, or its capability token is invalid.")
    return Response(
        content=payload,
        media_type="application/zip",
        headers={
            "Content-Length": str(len(payload)),
            "Content-Disposition": 'attachment; filename="hallsforge-textures.zip"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )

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
        raise HTTPException(413, "The script exceeds the 48 KB limit.")

    texture_mode = payload.texture_mode.strip().upper()
    if texture_mode not in {"TEXTURED", "TEXTURELESS"}:
        raise HTTPException(422, "texture_mode must be TEXTURED or TEXTURELESS.")
    supplied_bundle = bool(payload.texture_bundle_id or payload.texture_token)
    texture_gateway_url = os.getenv(
        "HALLSFORGE_PUBLIC_URL", "https://hallsforge-gateway.onrender.com"
    ).strip().rstrip("/")
    if supplied_bundle:
        if texture_mode != "TEXTURED" or not (
            payload.texture_bundle_id and payload.texture_token
        ):
            raise HTTPException(422, "A texture bundle ID and capability token must be supplied together in TEXTURED mode.")
        parsed_gateway = urlparse(texture_gateway_url)
        if parsed_gateway.scheme != "https" or not parsed_gateway.hostname or parsed_gateway.username or parsed_gateway.password:
            raise HTTPException(503, "The gateway public HTTPS URL is not configured correctly.")

    rate_key = _rate_key_for_ip(_request_ip(request))
    # Render Free runs a single instance. This lock serializes check+dispatch
    # within that instance; GitHub run history preserves the counters on wake.
    async with _submission_lock:
        existing_run_id = await _enforce_submission_limits(rate_key, payload.job_id)
        if existing_run_id:
            run_id = existing_run_id
        else:
            await _github(
                "POST", "/actions/workflows/" + WORKFLOW + "/dispatches",
                json={
                    "ref": "main",
                    "inputs": {
                        "job_id": payload.job_id,
                        "script": payload.script,
                        "rate_key": rate_key,
                        "texture_mode": texture_mode,
                        "texture_bundle_id": payload.texture_bundle_id or "",
                        "texture_token": payload.texture_token or "",
                        "texture_gateway_url": texture_gateway_url if supplied_bundle else "",
                    },
                },
            )
            run_id = await _find_run(payload.job_id, rate_key)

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
        params={"per_page": 20},
    )).json().get("jobs", [])
    failed = next((
        int(job["id"]) for job in jobs
        if job.get("conclusion") == "failure" and job.get("id")
    ), 0)
    if not failed:
        return {"error": ""}

    archive = await _download_redirect_to_spool(
        "/actions/jobs/" + str(failed) + "/logs",
        MAX_LOG_ARCHIVE_BYTES,
    )
    try:
        try:
            with zipfile.ZipFile(archive) as zipped:
                for info in zipped.infolist():
                    if info.is_dir():
                        continue
                    with zipped.open(info) as log_file:
                        log = log_file.read(2 * 1024 * 1024).decode("utf-8", errors="replace")
                    found = re.search(r"GENERATION_ERROR:\s*([^\r\n]+)", log)
                    if found:
                        return {"error": found.group(1).strip()}
        except zipfile.BadZipFile as exc:
            raise HTTPException(502, "GitHub returned invalid generation diagnostics.") from exc
        return {"error": ""}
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
