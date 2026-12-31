"""HallsForge remote MCP gateway.

This service authenticates ChatGPT users, dispatches the existing GitHub Actions
workflow, tracks runs, and returns short-lived GLB download links. It never runs
user scripts itself; execution remains inside the isolated GitHub Actions worker.
"""
from __future__ import annotations

import asyncio
import base64
import contextvars
import hashlib
import hmac
import io
import json
import os
import re
import time
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from jwt import PyJWKClient
from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from mcp.server.transport_security import TransportSecuritySettings

REPOSITORY = os.getenv("GITHUB_REPOSITORY", "jaydencyril67/HallsForge")
WORKFLOW_FILE = os.getenv("GITHUB_WORKFLOW_FILE", "generate-asset.yml")
WORKFLOW_REF = os.getenv("GITHUB_WORKFLOW_REF", "main")
GITHUB_API = "https://api.github.com"
MAX_SCRIPT_BYTES = 48 * 1024
MAX_GLB_BYTES = 50 * 1024 * 1024
MAX_LOG_CHARS = 12_000
JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")
USER_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar("hallsforge_user_id", default=None)
PERMISSIONS: contextvars.ContextVar[set[str] | None] = contextvars.ContextVar("hallsforge_permissions", default=None)


def _public_base_url() -> str:
    configured = os.getenv("PUBLIC_BASE_URL", "").strip()
    if configured:
        return configured.rstrip("/")
    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip()
    if render_url:
        return render_url.rstrip("/")
    render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
    if render_host:
        return f"https://{render_host}"
    return "http://localhost:10000"


def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _signing_secret() -> bytes:
    return _required_env("HALLSFORGE_SIGNING_SECRET").encode()


def _auth_config() -> tuple[str, str, str]:
    domain = _required_env("AUTH0_DOMAIN").removeprefix("https://").rstrip("/")
    audience = _required_env("AUTH0_AUDIENCE")
    issuer = os.getenv("AUTH0_ISSUER", f"https://{domain}/").strip()
    if not issuer.endswith("/"):
        issuer += "/"
    return domain, audience, issuer


def _github_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {_required_env('GITHUB_TOKEN')}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "HallsForge-MCP-Gateway",
    }


def _require_permission(permission: str) -> None:
    permissions = PERMISSIONS.get()
    if permissions is None:
        raise PermissionError("The access token does not contain permissions.")
    if permission not in permissions and not (
        permission == "generate:read" and "generate:write" in permissions
    ):
        raise PermissionError(f"Missing required permission: {permission}")


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _make_generation_ref(job_id: str, owner: str) -> str:
    payload = json.dumps(
        {"job_id": job_id, "sub_hash": hashlib.sha256(owner.encode()).hexdigest(), "exp": int(time.time()) + 30 * 86400},
        separators=(",", ":"),
    ).encode()
    body = _b64encode(payload)
    signature = hmac.new(_signing_secret(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{signature}"


def _read_generation_ref(reference: str) -> str:
    try:
        body, signature = reference.split(".", 1)
        expected = hmac.new(_signing_secret(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        payload = json.loads(_b64decode(body))
        if payload.get("exp", 0) < int(time.time()):
            raise ValueError
        owner = USER_ID.get()
        if not owner or payload.get("sub_hash") != hashlib.sha256(owner.encode()).hexdigest():
            raise ValueError
        job_id = payload.get("job_id", "")
        if not isinstance(job_id, str) or not JOB_ID_RE.fullmatch(job_id):
            raise ValueError
        return job_id
    except Exception as exc:
        raise ValueError("Invalid, expired, or inaccessible generation reference.") from exc


def _verify_access_token(token: str) -> dict[str, Any]:
    domain, audience, issuer = _auth_config()
    jwks = PyJWKClient(f"https://{domain}/.well-known/jwks.json")
    signing_key = jwks.get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        audience=audience,
        issuer=issuer,
        options={"require": ["exp", "iat", "sub", "iss", "aud"]},
    )
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise jwt.InvalidTokenError("Token has no subject.")
    raw = claims.get("permissions") or str(claims.get("scope", "")).split()
    claims["_hallsforge_permissions"] = set(raw if isinstance(raw, list) else raw.split())
    return claims


class OAuthGuard:
    """Validate Auth0 JWTs on MCP calls; public health and discovery stay reachable."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/mcp"):
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        authorization = headers.get(b"authorization", b"").decode("latin1")
        token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
        if not token:
            await self._unauthorized(send)
            return
        try:
            claims = await asyncio.to_thread(_verify_access_token, token)
        except Exception:
            await self._unauthorized(send)
            return
        user_context = USER_ID.set(claims["sub"])
        permissions_context = PERMISSIONS.set(claims["_hallsforge_permissions"])
        try:
            await self.app(scope, receive, send)
        finally:
            USER_ID.reset(user_context)
            PERMISSIONS.reset(permissions_context)

    async def _unauthorized(self, send):
        base = _public_base_url()
        metadata = f"{base}/.well-known/oauth-protected-resource" if base else ""
        challenge = f'Bearer resource_metadata="{metadata}"' if metadata else "Bearer"
        body = json.dumps({
            "error": "unauthorized",
            "message": "Connect an authorized HallsForge account.",
        }).encode()
        await send({
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"www-authenticate", challenge.encode("latin1")),
                (b"content-length", str(len(body)).encode()),
            ],
        })
        await send({"type": "http.response.body", "body": body})


async def _github(method: str, path: str, **kwargs) -> httpx.Response:
    url = f"{GITHUB_API}/repos/{REPOSITORY}/{path.lstrip('/')}"
    async with httpx.AsyncClient(timeout=httpx.Timeout(35, connect=10), follow_redirects=True) as client:
        response = await client.request(method, url, headers=_github_headers(), **kwargs)
    if response.status_code >= 400:
        message = "GitHub request failed."
        try:
            message = response.json().get("message", message)
        except Exception:
            pass
        raise RuntimeError(f"GitHub API returned {response.status_code}: {message}")
    return response


async def _find_run(job_id: str) -> dict[str, Any] | None:
    response = await _github(
        "GET",
        f"actions/workflows/{WORKFLOW_FILE}/runs",
        params={"event": "workflow_dispatch", "per_page": 100},
    )
    for run in response.json().get("workflow_runs", []):
        if job_id in " ".join(str(run.get(key, "")) for key in ("display_title", "run_name", "name")):
            return run
    return None


async def _refresh_job(job_id: str) -> dict[str, Any]:
    run = await _find_run(job_id)
    if not run:
        return {
            "status": "queued",
            "message": "Waiting for GitHub Actions to register the generation.",
        }
    run_id = int(run["id"])
    status = run.get("status", "queued")
    conclusion = run.get("conclusion")
    state = conclusion if status == "completed" else status
    jobs_response = await _github(
        "GET", f"actions/runs/{run_id}/jobs", params={"per_page": 100}
    )
    steps = []
    for job in jobs_response.json().get("jobs", []):
        for step in job.get("steps", []):
            steps.append({
                "name": step.get("name", "Step"),
                "status": step.get("status", "queued"),
                "conclusion": step.get("conclusion"),
            })
    return {
        "status": state,
        "run_url": run.get("html_url"),
        "steps": steps,
        "created_at": run.get("created_at"),
        "updated_at": run.get("updated_at"),
    }


async def _load_glb(job_id: str) -> bytes:
    run = await _find_run(job_id)
    if not run or run.get("status") != "completed" or run.get("conclusion") != "success":
        raise RuntimeError("A successful generation artifact is not available yet.")
    run_id = int(run["id"])
    artifacts_response = await _github(
        "GET", f"actions/runs/{run_id}/artifacts", params={"per_page": 100}
    )
    expected = f"hallsforge-{job_id}"
    artifact = next(
        (item for item in artifacts_response.json().get("artifacts", [])
         if item.get("name") == expected and not item.get("expired")),
        None,
    )
    if not artifact:
        raise RuntimeError("The generation artifact is missing or has expired.")
    archive_response = await _github("GET", f"actions/artifacts/{artifact['id']}/zip")
    if len(archive_response.content) > MAX_GLB_BYTES + 2 * 1024 * 1024:
        raise RuntimeError("The downloaded artifact archive exceeds the allowed size.")
    try:
        with zipfile.ZipFile(io.BytesIO(archive_response.content)) as archive:
            candidates = [name for name in archive.namelist() if Path(name).name == "output.glb"]
            if len(candidates) != 1:
                raise RuntimeError("The artifact must contain exactly one output.glb.")
            info = archive.getinfo(candidates[0])
            if info.file_size <= 0 or info.file_size > MAX_GLB_BYTES:
                raise RuntimeError("Generated GLB is empty or exceeds the 50 MB limit.")
            payload = archive.read(candidates[0])
    except zipfile.BadZipFile as exc:
        raise RuntimeError("GitHub returned an invalid artifact archive.") from exc
    if len(payload) < 12 or payload[:4] != b"glTF":
        raise RuntimeError("The generated output is not a valid GLB file.")
    return payload


def _download_url(job_id: str) -> str:
    base = _public_base_url()
    expires = int(time.time()) + 900
    message = f"{job_id}:{expires}".encode()
    signature = hmac.new(_signing_secret(), message, hashlib.sha256).hexdigest()
    return f"{base}/downloads/{job_id}?{urlencode({'expires': expires, 'sig': signature})}"


mcp = MCPServer(
    "HallsForge",
    instructions=(
        "HallsForge generates 3D assets from Python scripts. Scripts run only in "
        "the repository's isolated GitHub Actions worker. generate_asset returns "
        "an opaque generation reference. Use that exact reference with status, "
        "error, and result tools."
    ),
)


@mcp.tool(meta={"securitySchemes": [{"type": "oauth2", "scopes": ["generate:write"]}]})
async def generate_asset(script: str) -> dict[str, Any]:
    """Submit a HallsForge Python script to the isolated generation worker."""
    _require_permission("generate:write")
    owner = USER_ID.get()
    if not owner:
        raise PermissionError("Authentication is required.")
    if not isinstance(script, str) or not script.strip():
        raise ValueError("Provide a non-empty HallsForge Python script.")
    if len(script.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise ValueError("The script exceeds the 48 KB limit.")
    job_id = os.urandom(16).hex()
    response = await _github(
        "POST",
        f"actions/workflows/{WORKFLOW_FILE}/dispatches",
        json={"ref": WORKFLOW_REF, "inputs": {"job_id": job_id, "script": script}},
    )
    if response.status_code not in (201, 204):
        raise RuntimeError(f"Unexpected workflow dispatch status: {response.status_code}")
    return {
        "generation_id": _make_generation_ref(job_id, owner),
        "status": "queued",
        "message": "Generation submitted. Use this generation_id to monitor progress.",
    }


@mcp.tool(meta={"securitySchemes": [{"type": "oauth2", "scopes": ["generate:read"]}]})
async def get_generation_status(generation_id: str) -> dict[str, Any]:
    """Get the current generation status and individual workflow steps."""
    _require_permission("generate:read")
    job_id = _read_generation_ref(generation_id)
    return {"generation_id": generation_id, **await _refresh_job(job_id)}


@mcp.tool(meta={"securitySchemes": [{"type": "oauth2", "scopes": ["generate:read"]}]})
async def get_generation_error(generation_id: str) -> dict[str, Any]:
    """Retrieve the relevant worker logs and error details for a failed generation."""
    _require_permission("generate:read")
    job_id = _read_generation_ref(generation_id)
    status = await _refresh_job(job_id)
    if status["status"] not in ("failure", "cancelled", "timed_out", "action_required"):
        return {"generation_id": generation_id, "status": status["status"], "message": "No completed failure is available."}
    run = await _find_run(job_id)
    if not run:
        return {"generation_id": generation_id, "error": "The workflow run could not be located."}
    jobs_response = await _github(
        "GET", f"actions/runs/{run['id']}/jobs", params={"per_page": 100}
    )
    log_text = ""
    for job in [item for item in jobs_response.json().get("jobs", []) if item.get("conclusion") == "failure"][:3]:
        response = await _github("GET", f"actions/jobs/{job['id']}/logs")
        try:
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                log_text += "\n".join(
                    archive.read(name).decode("utf-8", "replace")
                    for name in archive.namelist() if name.endswith(".txt")
                )
        except zipfile.BadZipFile:
            log_text += response.content.decode("utf-8", "replace")
    lines = log_text.splitlines()
    relevant = [line for line in lines if (
        "GENERATION_ERROR:" in line
        or "Traceback (most recent call last)" in line
        or line.lstrip().startswith("File ")
    )]
    error = "\n".join(relevant[-80:]) or log_text[-MAX_LOG_CHARS:]
    return {
        "generation_id": generation_id,
        "status": status["status"],
        "error": error[-MAX_LOG_CHARS:] or "The workflow failed but no readable logs were returned.",
        "run_url": status.get("run_url"),
    }


@mcp.tool(meta={"securitySchemes": [{"type": "oauth2", "scopes": ["generate:read"]}]})
async def get_generation_result(generation_id: str) -> dict[str, Any]:
    """Prepare a short-lived download URL for a successfully generated GLB."""
    _require_permission("generate:read")
    job_id = _read_generation_ref(generation_id)
    status = await _refresh_job(job_id)
    if status["status"] != "success":
        return {
            "generation_id": generation_id,
            "status": status["status"],
            "message": "The GLB is available only after generation succeeds.",
        }
    payload = await _load_glb(job_id)
    return {
        "generation_id": generation_id,
        "status": "success",
        "file_name": f"hallsforge-{job_id}.glb",
        "size_bytes": len(payload),
        "format": "glb",
        "download_url": _download_url(job_id),
        "url_expires_in_seconds": 900,
    }


async def health(_request: Request) -> Response:
    return JSONResponse({"status": "ok", "service": "hallsforge-mcp"})


async def oauth_resource_metadata(_request: Request) -> Response:
    base = _public_base_url()
    issuer = os.getenv("AUTH0_ISSUER", "").strip()
    if not issuer:
        domain = os.getenv("AUTH0_DOMAIN", "").strip().removeprefix("https://").rstrip("/")
        issuer = f"https://{domain}/" if domain else ""
    return JSONResponse({
        "resource": f"{base}/mcp",
        "authorization_servers": [issuer] if issuer else [],
        "bearer_methods_supported": ["header"],
        "scopes_supported": ["generate:read", "generate:write"],
    })


async def download_asset(request: Request) -> Response:
    job_id = request.path_params["job_id"]
    expires = request.query_params.get("expires", "")
    signature = request.query_params.get("sig", "")
    if not JOB_ID_RE.fullmatch(job_id) or not expires.isdigit() or not signature:
        return JSONResponse({"error": "invalid_download_link"}, status_code=403)
    expiry = int(expires)
    now = int(time.time())
    if expiry < now or expiry > now + 901:
        return JSONResponse({"error": "download_link_expired"}, status_code=403)
    expected = hmac.new(
        _signing_secret(), f"{job_id}:{expiry}".encode(), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return JSONResponse({"error": "invalid_download_signature"}, status_code=403)
    try:
        payload = await _load_glb(job_id)
    except Exception as exc:
        return JSONResponse({"error": "asset_unavailable", "message": str(exc)}, status_code=404)
    return Response(
        payload,
        media_type="model/gltf-binary",
        headers={
            "Content-Disposition": f'attachment; filename="hallsforge-{job_id}.glb"',
            "Cache-Control": "private, no-store",
            "Content-Length": str(len(payload)),
        },
    )


def _transport_security() -> TransportSecuritySettings:
    base = _public_base_url()
    parsed = urlsplit(base)
    if not parsed.scheme or not parsed.hostname:
        raise RuntimeError("PUBLIC_BASE_URL must be an absolute HTTPS URL.")
    if parsed.scheme != "https" and parsed.hostname not in ("localhost", "127.0.0.1"):
        raise RuntimeError("PUBLIC_BASE_URL must use HTTPS outside local development.")
    host = parsed.hostname
    origin = f"{parsed.scheme}://{host}"
    if parsed.port:
        origin = f"{origin}:{parsed.port}"
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[host, f"{host}:*"],
        allowed_origins=[origin, f"{parsed.scheme}://{host}:*"],
    )


# Keep the MCP SDK's route and lifespan on the root app; mounting its default
# /mcp route beneath another /mcp mount would accidentally produce /mcp/mcp.
app = mcp.streamable_http_app(
    stateless_http=True,
    transport_security=_transport_security(),
)
app.router.routes.extend([
    Route("/health", health, methods=["GET"]),
    Route("/.well-known/oauth-protected-resource", oauth_resource_metadata, methods=["GET"]),
    Route("/downloads/{job_id}", download_asset, methods=["GET"]),
])
app.add_middleware(OAuthGuard)
