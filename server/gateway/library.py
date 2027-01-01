"""Supabase-backed, remotely managed HallsForge asset script library."""
from __future__ import annotations

import hmac
import os
import re
from typing import Any

import httpx
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter()
ENGINE_VERSION = "0.12.0"
TABLE_PATH = "/rest/v1/hallsforge_library_scripts"
MAX_SCRIPT_BYTES = 48 * 1024
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"

PUBLIC_FIELDS = (
    "slug,name,category,description,engine_version,version,updated_at,sort_order"
)


class LibraryScriptCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str = Field(min_length=2, max_length=80, pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=80)
    category: str = Field(min_length=1, max_length=50)
    description: str = Field(default="", max_length=600)
    script: str = Field(min_length=1, max_length=MAX_SCRIPT_BYTES)
    engine_version: str = Field(default=ENGINE_VERSION, min_length=1, max_length=30)
    published: bool = False
    sort_order: int = Field(default=0, ge=0, le=100000)


class LibraryScriptUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=80)
    category: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=600)
    script: str | None = Field(default=None, min_length=1, max_length=MAX_SCRIPT_BYTES)
    engine_version: str | None = Field(default=None, min_length=1, max_length=30)
    published: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=100000)


def _database_config() -> tuple[str, str]:
    base_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = (
        os.getenv("SUPABASE_SECRET_KEY", "").strip()
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    )
    if not base_url or not service_key:
        raise HTTPException(
            503,
            "The HallsForge Asset Library is not connected. Configure Supabase on the gateway.",
        )
    if not base_url.startswith("https://"):
        raise HTTPException(503, "SUPABASE_URL must use HTTPS.")
    return base_url, service_key


async def _supabase_request(
    method: str,
    *,
    params: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    prefer: str | None = None,
) -> Any:
    base_url, service_key = _database_config()
    headers = {
        "apikey": service_key,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    # New sb_secret_* keys authenticate through apikey. Legacy service_role
    # JWTs also use the Authorization bearer header.
    if not service_key.startswith("sb_secret_"):
        headers["Authorization"] = "Bearer " + service_key
    if prefer:
        headers["Prefer"] = prefer

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0)) as client:
            response = await client.request(
                method,
                base_url + TABLE_PATH,
                headers=headers,
                params=params,
                json=body,
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "Supabase did not respond before the library request timed out.") from exc
    except httpx.RequestError as exc:
        raise HTTPException(502, "The gateway could not reach Supabase.") from exc

    if response.status_code >= 400:
        message = "Supabase library request failed (HTTP " + str(response.status_code) + ")."
        try:
            payload = response.json()
            detail = payload.get("message") or payload.get("details")
            if detail:
                message += " " + str(detail)[:240]
            if response.status_code == 409 or payload.get("code") == "23505":
                raise HTTPException(409, "A library script with that slug already exists.")
        except HTTPException:
            raise
        except Exception:
            pass
        raise HTTPException(502, message)

    if not response.content:
        return []
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(502, "Supabase returned an invalid library response.") from exc


def _require_admin(authorization: str | None) -> None:
    expected = os.getenv("HALLSFORGE_LIBRARY_ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(503, "Library administration is not enabled on this gateway.")
    prefix = "Bearer "
    supplied = authorization[len(prefix):].strip() if authorization and authorization.startswith(prefix) else ""
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(401, "A valid library administrator token is required.")


def _check_script_size(script: str | None) -> None:
    if script is None:
        return
    if not script.strip():
        raise HTTPException(422, "A generation script cannot be empty.")
    if len(script.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise HTTPException(413, "A library script cannot exceed 48 KB.")


def _first_row(result: Any) -> dict[str, Any] | None:
    if isinstance(result, list) and result and isinstance(result[0], dict):
        return result[0]
    return None


@router.get("/v1/library/scripts")
async def list_library_scripts():
    """Return published scripts compatible with the running engine."""
    rows = await _supabase_request(
        "GET",
        params={
            "select": PUBLIC_FIELDS,
            "published": "eq.true",
            "engine_version": "eq." + ENGINE_VERSION,
            "order": "sort_order.asc,name.asc",
        },
    )
    return {"engine_version": ENGINE_VERSION, "scripts": rows if isinstance(rows, list) else []}


@router.get("/v1/library/scripts/{slug}")
async def get_library_script(slug: str):
    if not re.fullmatch(SLUG_PATTERN, slug):
        raise HTTPException(404, "Library script was not found.")
    rows = await _supabase_request(
        "GET",
        params={
            "select": "slug,name,category,description,engine_version,version,script,updated_at",
            "slug": "eq." + slug,
            "published": "eq.true",
            "engine_version": "eq." + ENGINE_VERSION,
            "limit": "1",
        },
    )
    row = _first_row(rows)
    if row is None:
        raise HTTPException(404, "Library script was not found or is not compatible with this engine.")
    _check_script_size(str(row.get("script", "")))
    return {"script": row}


@router.get("/v1/admin/library/scripts")
async def admin_list_library_scripts(authorization: str | None = Header(default=None)):
    _require_admin(authorization)
    rows = await _supabase_request(
        "GET",
        params={
            "select": "slug,name,category,description,engine_version,version,published,sort_order,updated_at",
            "order": "sort_order.asc,name.asc",
        },
    )
    return {"scripts": rows if isinstance(rows, list) else []}


@router.post("/v1/admin/library/scripts", status_code=201)
async def admin_create_library_script(
    payload: LibraryScriptCreate,
    authorization: str | None = Header(default=None),
):
    _require_admin(authorization)
    _check_script_size(payload.script)
    result = await _supabase_request(
        "POST",
        body=payload.model_dump(),
        prefer="return=representation",
    )
    row = _first_row(result)
    if row is None:
        raise HTTPException(502, "Supabase did not confirm the new library script.")
    return {"script": row}


@router.put("/v1/admin/library/scripts/{slug}")
async def admin_update_library_script(
    slug: str,
    payload: LibraryScriptUpdate,
    authorization: str | None = Header(default=None),
):
    _require_admin(authorization)
    if not re.fullmatch(SLUG_PATTERN, slug):
        raise HTTPException(404, "Library script was not found.")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "Provide at least one field to update.")
    if any(value is None for value in changes.values()):
        raise HTTPException(422, "Updated library fields cannot be null.")
    _check_script_size(changes.get("script"))
    result = await _supabase_request(
        "PATCH",
        params={"slug": "eq." + slug},
        body=changes,
        prefer="return=representation",
    )
    row = _first_row(result)
    if row is None:
        raise HTTPException(404, "Library script was not found.")
    return {"script": row}


@router.delete("/v1/admin/library/scripts/{slug}")
async def admin_delete_library_script(
    slug: str,
    authorization: str | None = Header(default=None),
):
    _require_admin(authorization)
    if not re.fullmatch(SLUG_PATTERN, slug):
        raise HTTPException(404, "Library script was not found.")
    result = await _supabase_request(
        "DELETE",
        params={"slug": "eq." + slug},
        prefer="return=representation",
    )
    row = _first_row(result)
    if row is None:
        raise HTTPException(404, "Library script was not found.")
    return {"deleted": True, "slug": slug}
