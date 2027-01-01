"""PostgreSQL-backed, remotely managed HallsForge asset script library."""
from __future__ import annotations

import hmac
import os
import re
import textwrap
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from importlib.metadata import version as package_version

router = APIRouter()
ENGINE_VERSION = package_version("hallsforge")
TABLE = "public.hallsforge_library_scripts"
MAX_SCRIPT_BYTES = 48 * 1024
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
PUBLIC_FIELDS = "slug,name,category,description,engine_version,version,updated_at,sort_order"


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


def _database_url() -> str:
    value = os.getenv("DATABASE_URL", "").strip()
    if not value:
        raise HTTPException(503, "The HallsForge Asset Library is not connected. Configure DATABASE_URL on the gateway.")
    if not value.startswith(("postgres://", "postgresql://")):
        raise HTTPException(503, "DATABASE_URL must be a PostgreSQL connection string.")
    return value


async def _query(sql: str, params: tuple[Any, ...] = (), *, returning: bool = True) -> list[dict[str, Any]]:
    try:
        async with await psycopg.AsyncConnection.connect(
            _database_url(), connect_timeout=10, sslmode="require",
            row_factory=dict_row,
        ) as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, params)
                rows = await cur.fetchall() if cur.description else []
            await conn.commit()
            return list(rows)
    except HTTPException:
        raise
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "A library script with that slug already exists.") from exc
    except psycopg.OperationalError as exc:
        raise HTTPException(502, "The gateway could not connect to the Supabase PostgreSQL database. Check DATABASE_URL and its password.") from exc
    except psycopg.Error as exc:
        raise HTTPException(502, "The Supabase library database request failed. Confirm the library table SQL has been applied.") from exc


def _admin_accounts() -> list[tuple[str, str]]:
    accounts: list[tuple[str, str]] = []
    for index in (1, 2):
        token = os.getenv(f"HALLSFORGE_ADMIN_{index}_TOKEN", "").strip()
        if token:
            name = os.getenv(f"HALLSFORGE_ADMIN_{index}_NAME", f"Administrator {index}").strip()
            accounts.append((name or f"Administrator {index}", token))
    return accounts


def _admin_identity(authorization: str | None) -> str:
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
    if not supplied:
        raise HTTPException(401, "A valid HallsForge administrator token is required.")
    for name, expected in _admin_accounts():
        if hmac.compare_digest(supplied, expected):
            return name
    raise HTTPException(401, "A valid HallsForge administrator token is required.")


def _require_admin(authorization: str | None) -> str:
    if not _admin_accounts():
        raise HTTPException(503, "Library administration is not enabled. Configure the two administrator tokens on the gateway.")
    return _admin_identity(authorization)


@router.post("/v1/admin/session")
async def admin_session(authorization: str | None = Header(default=None)):
    name = _require_admin(authorization)
    return {"authenticated": True, "administrator": name, "engine_version": ENGINE_VERSION}


def _normalize_script(script: str) -> str:
    """Remove accidental common leading indentation from stored/editor scripts."""
    return textwrap.dedent(script).lstrip("\r\n")


def _check_script_size(script: str | None) -> None:
    if script is None:
        return
    if not script.strip():
        raise HTTPException(422, "A generation script cannot be empty.")
    if len(script.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise HTTPException(413, "A library script cannot exceed 48 KB.")


async def ensure_default_library_scripts() -> list[dict[str, Any]]:
    """Migrate built-in compatible scripts and refresh only the untouched Forge Door seed."""
    # 0.20.0 retains compatibility with the public modelling API from 0.12.0 through 0.19.0.
    # Promote only known built-in slugs; preserve every stored script body/edit.
    await _query(
        f"UPDATE {TABLE} SET engine_version=%s WHERE engine_version = ANY(%s) AND slug = ANY(%s)",
        (
            ENGINE_VERSION,
            ["0.12.0", "0.13.0", "0.14.0", "0.15.0", "0.16.0", "0.17.0", "0.18.0", "0.19.0"],
            ["ornate-panel-door", "framed-window", "modern-staircase",
             "studio-table", "spur-gear", "forge-door"],
        ),
    )
    script_path = Path(__file__).with_name("default_scripts") / "forge_door.py"
    script = _normalize_script(script_path.read_text(encoding="utf-8"))
    _check_script_size(script)
    return await _query(
        f"""
        INSERT INTO {TABLE}
            (slug, name, category, description, script, engine_version, published, sort_order)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (slug) DO UPDATE
        SET script = EXCLUDED.script,
            description = EXCLUDED.description
        WHERE public.hallsforge_library_scripts.version = 1
          AND public.hallsforge_library_scripts.name = EXCLUDED.name
          AND public.hallsforge_library_scripts.category = EXCLUDED.category
          AND public.hallsforge_library_scripts.description IN (%s, %s, %s)
          AND public.hallsforge_library_scripts.engine_version IN (EXCLUDED.engine_version, '0.12.0', '0.13.0', '0.14.0', '0.15.0', '0.16.0', '0.17.0', '0.18.0', '0.19.0')
          AND (public.hallsforge_library_scripts.script LIKE %s
               OR public.hallsforge_library_scripts.script LIKE %s
               OR public.hallsforge_library_scripts.script LIKE %s)
        RETURNING slug
        """,
        (
            "forge-door",
            "Forge Door",
            "Architecture",
            "A precision-sculpted double-leaf architectural door with deep panel joinery, rounded moulding profiles, detailed hinges, cross-recessed fasteners, latch and shoot-bolt hardware, compression seals, and UV-mapped physical geometry.",
            script,
            ENGINE_VERSION,
            True,
            5,
            "A hybrid architectural entry door with double-sided panel geometry, curved mouldings, machined hardware, UVs and physical surface detail.",
            "A slim, fully framed architectural double door with two independent panelled leaves, layered casing, sculpted geometric detail, UVs and paired hardware.",
            "A precision-sculpted double-leaf architectural door with deep panel joinery, rounded moulding profiles, detailed hinges, cross-recessed fasteners, latch and shoot-bolt hardware, compression seals, and UV-mapped physical geometry.",
            "\"\"\"Forge Door — hybrid architectural entry assembly%",
            "\"\"\"Forge Door — slim dual-leaf architectural entrance for HallsForge 0.14.0%",
            "\"\"\"Forge Door — slim dual-leaf architectural entrance for HallsForge 0.15.0%",
        ),
    )


def _valid_slug(slug: str) -> None:
    if not re.fullmatch(SLUG_PATTERN, slug):
        raise HTTPException(404, "Library script was not found.")


@router.get("/v1/library/scripts")
async def list_library_scripts():
    rows = await _query(
        f"SELECT {PUBLIC_FIELDS} FROM {TABLE} WHERE published = TRUE AND engine_version = %s ORDER BY sort_order, name",
        (ENGINE_VERSION,),
    )
    return {"engine_version": ENGINE_VERSION, "scripts": rows}


@router.get("/v1/library/scripts/{slug}")
async def get_library_script(slug: str):
    _valid_slug(slug)
    rows = await _query(
        f"SELECT slug,name,category,description,engine_version,version,script,updated_at FROM {TABLE} WHERE slug=%s AND published=TRUE AND engine_version=%s LIMIT 1",
        (slug, ENGINE_VERSION),
    )
    if not rows:
        raise HTTPException(404, "Library script was not found or is not compatible with this engine.")
    _check_script_size(str(rows[0].get("script", "")))
    rows[0]["script"] = _normalize_script(str(rows[0].get("script", "")))
    return {"script": rows[0]}


@router.get("/v1/admin/library/scripts")
async def admin_list_library_scripts(authorization: str | None = Header(default=None)):
    _require_admin(authorization)
    rows = await _query(
        f"SELECT slug,name,category,description,engine_version,version,script,published,sort_order,updated_at FROM {TABLE} ORDER BY sort_order,name"
    )
    return {"scripts": rows}


@router.post("/v1/admin/library/scripts", status_code=201)
async def admin_create_library_script(payload: LibraryScriptCreate, authorization: str | None = Header(default=None)):
    _require_admin(authorization)
    _check_script_size(payload.script)
    fields = ("slug","name","category","description","script","engine_version","published","sort_order")
    values = payload.model_dump()
    values["script"] = _normalize_script(values["script"])
    rows = await _query(
        f"INSERT INTO {TABLE} ({','.join(fields)}) VALUES ({','.join(['%s'] * len(fields))}) RETURNING *",
        tuple(values[field] for field in fields),
    )
    if not rows:
        raise HTTPException(502, "Supabase did not confirm the new library script.")
    return {"script": rows[0]}


@router.put("/v1/admin/library/scripts/{slug}")
async def admin_update_library_script(slug: str, payload: LibraryScriptUpdate, authorization: str | None = Header(default=None)):
    _require_admin(authorization)
    _valid_slug(slug)
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(422, "Provide non-null fields to update.")
    _check_script_size(changes.get("script"))
    if "script" in changes:
        changes["script"] = _normalize_script(changes["script"])
    assignments = ", ".join(f"{key}=%s" for key in changes)
    rows = await _query(
        f"UPDATE {TABLE} SET {assignments} WHERE slug=%s RETURNING *",
        (*changes.values(), slug),
    )
    if not rows:
        raise HTTPException(404, "Library script was not found.")
    return {"script": rows[0]}


@router.delete("/v1/admin/library/scripts/{slug}")
async def admin_delete_library_script(slug: str, authorization: str | None = Header(default=None)):
    _require_admin(authorization)
    _valid_slug(slug)
    rows = await _query(f"DELETE FROM {TABLE} WHERE slug=%s RETURNING slug", (slug,))
    if not rows:
        raise HTTPException(404, "Library script was not found.")
    return {"deleted": True, "slug": slug}
