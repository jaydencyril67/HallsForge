"""ImageKit-backed texture library and GitHub catalogue synchronization."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlparse, urlsplit, unquote

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/v1/textures", tags=["textures"])
GITHUB_API = "https://api.github.com"
IMAGEKIT_API = "https://api.imagekit.io/v1"
CATALOGUE_PATH = "server/gateway/default_scripts/textures/catalogue.json"
SUPPORTED_MAP_TYPES = {
    "Normal", "Displacement", "Albedo/Base Color", "Metallic",
    "Roughness", "Ambient Occlusion/AO",
}
ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
HASH_PATTERN = re.compile(r"^[a-f0-9]{64}$")


def _config() -> tuple[str, str, str]:
    public = os.getenv("IMAGEKIT_PUBLIC_KEY", "").strip()
    private = os.getenv("IMAGEKIT_PRIVATE_KEY", "").strip()
    endpoint = os.getenv("IMAGEKIT_URL_ENDPOINT", "").strip().rstrip("/")
    parsed = urlparse(endpoint)
    if (not public or not private or parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise HTTPException(503, "ImageKit is not configured on the HallsForge gateway yet.")
    return public, private, endpoint


def _github_headers() -> dict[str, str]:
    token = os.getenv("HALLSFORGE_GITHUB_TOKEN", "").strip()
    if not token:
        raise HTTPException(503, "The GitHub catalogue connection is not configured.")
    return {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "HallsForge-Texture-Catalogue",
    }


class TextureDeletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    folder_name: str = Field(min_length=1, max_length=60, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")
    file_id: str = Field(min_length=1, max_length=200)


class TextureCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    name: str = Field(min_length=1, max_length=160)
    file_name: str = Field(min_length=1, max_length=180)
    mime_type: str = Field(pattern=r"^image/(jpeg|png|webp)$")
    size_bytes: int = Field(gt=0, le=26214400)
    width_px: int = Field(gt=0, le=16384)
    height_px: int = Field(gt=0, le=16384)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    folder_name: str = Field(min_length=1, max_length=60, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")
    map_type: str
    enabled_for_use: bool = True
    file_id: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=12, max_length=2048)


async def _github_catalogue() -> tuple[dict, str | None]:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            f"{GITHUB_API}/repos/{os.getenv('HALLSFORGE_REPOSITORY', 'jaydencyril67/HallsForge')}/contents/{CATALOGUE_PATH}",
            headers=_github_headers(),
        )
    if response.status_code == 404:
        return {"schema_version": 1, "provider": "imagekit", "textures": []}, None
    if response.status_code != 200:
        raise HTTPException(502, "Could not read the GitHub texture catalogue.")
    data = response.json()
    import base64
    try:
        catalogue = json.loads(base64.b64decode(data["content"]).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(502, "The GitHub texture catalogue is invalid.") from exc
    if not isinstance(catalogue, dict) or catalogue.get("schema_version") != 1 or not isinstance(catalogue.get("textures"), list):
        raise HTTPException(502, "The GitHub texture catalogue has an unsupported format.")
    return catalogue, data.get("sha")


async def _save_catalogue(catalogue: dict, sha: str | None) -> None:
    import base64
    repo = os.getenv("HALLSFORGE_REPOSITORY", "jaydencyril67/HallsForge")
    body = {
        "message": "Sync ImageKit texture catalogue",
        "content": base64.b64encode((json.dumps(catalogue, indent=2, ensure_ascii=False) + "\n").encode()).decode(),
        "branch": "main",
    }
    if sha:
        body["sha"] = sha
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.put(
            f"{GITHUB_API}/repos/{repo}/contents/{CATALOGUE_PATH}",
            headers=_github_headers(),
            json=body,
        )
    if response.status_code not in (200, 201):
        raise HTTPException(409 if response.status_code == 409 else 502, "GitHub rejected the texture catalogue update. Retry the sync.")


@router.get("/upload-auth")
async def texture_upload_auth():
    public, private, _ = _config()
    token = secrets.token_urlsafe(32)
    expire = int(time.time()) + 30 * 60
    signature = hmac.new(private.encode(), (token + str(expire)).encode(), hashlib.sha1).hexdigest()
    return {"token": token, "expire": expire, "signature": signature, "publicKey": public}


@router.post("/complete")
async def texture_upload_complete(payload: TextureCompletion):
    public, private, endpoint = _config()
    if payload.map_type not in SUPPORTED_MAP_TYPES:
        raise HTTPException(422, "Unsupported PBR map type.")
    if payload.width_px * payload.height_px > 67_108_864:
        raise HTTPException(422, "Texture exceeds the decoded pixel limit.")
    parsed_url = payload.url
    if not parsed_url.startswith(endpoint + "/"):
        raise HTTPException(422, "Uploaded texture URL does not belong to the configured ImageKit endpoint.")

    # Verify the returned file ID against ImageKit using the server-only private key.
    auth = (private, "")
    async with httpx.AsyncClient(timeout=20, auth=auth) as client:
        verified = await client.get(f"{IMAGEKIT_API}/files/{quote(payload.file_id, safe='')}/details")
    if verified.status_code != 200:
        raise HTTPException(422, "ImageKit could not verify the uploaded file.")
    file_data = verified.json()
    expected_name = payload.id + { "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp" }[payload.mime_type]
    expected_path = "/HallsForge/Textures/" + payload.folder_name + "/" + expected_name
    mismatches = []
    # ImageKit may normalize the CDN URL between the upload response and
    # file-details response (for example, escaping or a trailing slash).
    # Compare the actual CDN origin and decoded path, not query/fragment text.
    verified_url = str(file_data.get("url") or "")
    try:
        uploaded_parts = urlsplit(payload.url)
        verified_parts = urlsplit(verified_url)
        same_url = (
            uploaded_parts.scheme.lower() == verified_parts.scheme.lower()
            and uploaded_parts.netloc.lower() == verified_parts.netloc.lower()
            and unquote(uploaded_parts.path).rstrip("/") == unquote(verified_parts.path).rstrip("/")
        )
    except Exception:
        same_url = False
    if not same_url:
        mismatches.append("URL origin/path")
    try:
        remote_size = int(file_data.get("size") or 0)
    except (TypeError, ValueError):
        remote_size = -1
    if remote_size != payload.size_bytes:
        mismatches.append("file size")
    if file_data.get("name") != expected_name:
        mismatches.append("uploaded filename")
    if file_data.get("filePath") != expected_path:
        mismatches.append("folder path")
    if mismatches:
        raise HTTPException(
            422,
            "ImageKit verification mismatch: " + ", ".join(mismatches)
            + ". Expected filename " + expected_name + " in " + expected_path + ".",
        )
    record = {
        "id": payload.id,
        "name": payload.name,
        "file_name": payload.file_name,
        "mime_type": payload.mime_type,
        "size_bytes": payload.size_bytes,
        "width_px": payload.width_px,
        "height_px": payload.height_px,
        "sha256": payload.sha256,
        "folder_name": payload.folder_name,
        "map_group": payload.folder_name,
        "map_type": payload.map_type,
        "enabled_for_use": payload.enabled_for_use,
        "provider": "imagekit",
        "file_id": payload.file_id,
        "url": payload.url,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    # Re-read on conflict so concurrent uploads do not overwrite one another.
    for attempt in range(4):
        catalogue, sha = await _github_catalogue()
        catalogue["url_endpoint"] = endpoint
        records = catalogue["textures"]
        existing = next((item for item in records if item.get("id") == payload.id), None)
        if existing:
            if existing.get("sha256") != payload.sha256:
                raise HTTPException(409, "This texture ID already exists with different image bytes.")
            records[records.index(existing)] = record
        else:
            records.append(record)
        try:
            await _save_catalogue(catalogue, sha)
            return {"status": "synced", "id": payload.id, "file_id": payload.file_id}
        except HTTPException as exc:
            if exc.status_code != 409 or attempt == 3:
                raise
    raise HTTPException(409, "Texture catalogue is busy. Retry the synchronization.")


async def validate_texture_selection(texture_ids: list[str]) -> None:
    catalogue, _ = await _github_catalogue()
    available = {
        str(item.get("id")): item
        for item in catalogue.get("textures", [])
        if isinstance(item, dict)
    }
    missing = [item for item in texture_ids if item not in available]
    disabled = [item for item in texture_ids if item in available and not available[item].get("enabled_for_use", True)]
    if missing:
        raise HTTPException(422, "One or more selected textures are not present in the ImageKit catalogue.")
    if disabled:
        raise HTTPException(422, "One or more selected textures are disabled in the ImageKit catalogue.")


@router.post("/delete")
async def texture_delete(payload: TextureDeletion):
    """Delete only an ImageKit file whose path is bound to this HallsForge texture ID."""
    _, private, _ = _config()
    auth = (private, "")
    expected_prefix = "/HallsForge/Textures/" + payload.folder_name + "/"
    expected_name = re.compile(r"^" + re.escape(payload.id) + r"\.(jpg|png|webp)$")

    for attempt in range(4):
        catalogue, sha = await _github_catalogue()
        records = catalogue["textures"]
        record = next((item for item in records if item.get("id") == payload.id), None)
        if record is not None:
            if record.get("file_id") != payload.file_id or record.get("folder_name") != payload.folder_name:
                raise HTTPException(409, "The uploaded file does not match this texture's catalogue record.")

        async with httpx.AsyncClient(timeout=25, auth=auth) as client:
            verified = await client.get(f"{IMAGEKIT_API}/files/{quote(payload.file_id, safe='')}/details")
            if verified.status_code == 200:
                file_data = verified.json()
                file_path = str(file_data.get("filePath") or "")
                file_name = str(file_data.get("name") or "")
                if not file_path.startswith(expected_prefix) or not expected_name.fullmatch(file_name) or not file_path.endswith("/" + file_name):
                    raise HTTPException(403, "The ImageKit file is not owned by this HallsForge texture.")
                deleted = await client.delete(f"{IMAGEKIT_API}/files/{quote(payload.file_id, safe='')}")
            elif verified.status_code == 404:
                deleted = verified
            else:
                raise HTTPException(502, "ImageKit could not verify the texture before deletion.")

        if deleted.status_code not in (200, 204, 404):
            raise HTTPException(502, "ImageKit could not delete the uploaded texture. The local copy was kept.")

        catalogue["textures"] = [item for item in records if item.get("id") != payload.id]
        try:
            await _save_catalogue(catalogue, sha)
            return {"status": "deleted", "id": payload.id, "imagekit_deleted": deleted.status_code != 404}
        except HTTPException as exc:
            if exc.status_code != 409 or attempt == 3:
                raise
    raise HTTPException(409, "Texture catalogue is busy. Retry the deletion.")


@router.get("/catalogue")
async def texture_catalogue():
    catalogue, _ = await _github_catalogue()
    return catalogue
