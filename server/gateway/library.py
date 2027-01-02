"""GitHub-backed, read-only HallsForge starter script library."""
from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from importlib.metadata import version as package_version

router = APIRouter()
ENGINE_VERSION = package_version("hallsforge")
MAX_SCRIPT_BYTES = 48 * 1024
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
ROOT = Path(__file__).with_name("default_scripts")


def _normalize_script(script: str) -> str:
    return textwrap.dedent(script).lstrip("\\r\\n")


def _catalogue() -> list[dict[str, Any]]:
    path = ROOT / "catalogue.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(503, "The GitHub-hosted HallsForge script catalogue is unavailable.") from exc
    entries = payload.get("scripts") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise HTTPException(503, "The GitHub-hosted HallsForge script catalogue is invalid.")
    return [item for item in entries if isinstance(item, dict)]


def _entry(slug: str) -> dict[str, Any]:
    if not re.fullmatch(SLUG_PATTERN, slug):
        raise HTTPException(404, "Library script was not found.")
    item = next((row for row in _catalogue() if row.get("slug") == slug), None)
    if item is None:
        raise HTTPException(404, "Library script was not found.")
    return item


def _script_source(item: dict[str, Any]) -> str:
    filename = item.get("file")
    if not isinstance(filename, str) or Path(filename).name != filename or not filename.endswith(".py"):
        raise HTTPException(503, "The GitHub script catalogue contains an invalid source path.")
    try:
        source = _normalize_script((ROOT / filename).read_text(encoding="utf-8"))
    except OSError as exc:
        raise HTTPException(503, "A GitHub-hosted library script is unavailable.") from exc
    if not source.strip():
        raise HTTPException(503, "A GitHub-hosted library script is empty.")
    if len(source.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise HTTPException(413, "A library script cannot exceed 48 KB.")
    return source


@router.get("/v1/library/scripts")
async def list_library_scripts():
    entries = sorted(_catalogue(), key=lambda row: (int(row.get("sort_order", 0)), str(row.get("name", ""))))
    scripts = []
    for item in entries:
        if not item.get("slug") or not item.get("name"):
            continue
        scripts.append({
            "slug": str(item["slug"]),
            "name": str(item["name"]),
            "category": str(item.get("category", "General")),
            "description": str(item.get("description", "")),
            "engine_version": ENGINE_VERSION,
            "version": int(item.get("version", 1)),
            "updated_at": None,
            "sort_order": int(item.get("sort_order", 0)),
        })
    return {"engine_version": ENGINE_VERSION, "scripts": scripts}


@router.get("/v1/library/scripts/{slug}")
async def get_library_script(slug: str):
    item = _entry(slug)
    source = _script_source(item)
    return {"script": {
        "slug": str(item["slug"]),
        "name": str(item["name"]),
        "category": str(item.get("category", "General")),
        "description": str(item.get("description", "")),
        "engine_version": ENGINE_VERSION,
        "version": int(item.get("version", 1)),
        "script": source,
        "updated_at": None,
    }}
