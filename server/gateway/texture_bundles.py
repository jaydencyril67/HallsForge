"""Short-lived, capability-protected texture bundle transfer for isolated workers."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
from pathlib import PurePosixPath
import re
import zipfile

import psycopg

BUNDLE_TABLE = "public.hallsforge_texture_bundles"
MAX_BUNDLE_BYTES = 40 * 1024 * 1024
MAX_TEXTURE_BYTES = 25 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 100 * 1024 * 1024
MAX_TOTAL_PIXELS = 64_000_000
MAX_IMAGE_DIMENSION = 16384
MAX_TEXTURES = 128
SUPPORTED_MAP_TYPES = {
    "Normal",
    "Displacement",
    "Albedo / Base Color",
    "Metallic",
    "Roughness",
    "Ambient Occlusion / AO",
}
BUNDLE_TTL_HOURS = 6
_ID = re.compile(r"^[0-9a-f]{32}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")
_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


def validate_texture_bundle(payload: bytes) -> dict:
    """Validate archive paths, limits, manifest and every image checksum."""
    if not isinstance(payload, bytes) or not 1 <= len(payload) <= MAX_BUNDLE_BYTES:
        raise ValueError("Texture bundle must be between 1 byte and 40 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(payload), "r") as archive:
            entries = [info for info in archive.infolist() if not info.is_dir()]
            if len(entries) > MAX_TEXTURES + 1:
                raise ValueError("Texture bundle contains too many files.")
            names = [entry.filename for entry in entries]
            if len(names) != len(set(names)) or "manifest.json" not in names:
                raise ValueError("Texture bundle has duplicate paths or no manifest.json.")
            for entry in entries:
                path = PurePosixPath(entry.filename)
                if (path.is_absolute() or not path.parts or
                    any(part in {"", ".", ".."} for part in path.parts) or
                    "\\" in entry.filename or entry.flag_bits & 0x1):
                    raise ValueError("Texture bundle contains an unsafe or encrypted archive entry.")
            manifest_info = next(item for item in entries if item.filename == "manifest.json")
            if manifest_info.file_size > 256 * 1024:
                raise ValueError("Texture library manifest is too large.")
            manifest = json.loads(archive.read(manifest_info).decode("utf-8"))
            if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
                raise ValueError("Unsupported texture bundle manifest version.")
            records = manifest.get("textures")
            if not isinstance(records, list) or not 1 <= len(records) <= MAX_TEXTURES:
                raise ValueError("Texture bundle must contain between 1 and 128 maps.")
            if set(names) != {"manifest.json"} | {str(item.get("file_name", "")) for item in records if isinstance(item, dict)}:
                raise ValueError("Texture bundle contains unreferenced files or missing map files.")

            by_name = {entry.filename: entry for entry in entries}
            seen_ids = set()
            total = 0
            total_pixels = 0
            for record in records:
                if not isinstance(record, dict):
                    raise ValueError("Texture bundle contains an invalid map record.")
                texture_id = str(record.get("id", ""))
                if not _ID.fullmatch(texture_id) or texture_id in seen_ids:
                    raise ValueError("Texture bundle contains an invalid or duplicate map ID.")
                seen_ids.add(texture_id)
                mime = str(record.get("mime_type", "")).lower()
                extension = _EXTENSIONS.get(mime)
                file_name = str(record.get("file_name", ""))
                expected_path = f"textures/{texture_id}/texture{extension}" if extension else ""
                if file_name != expected_path:
                    raise ValueError("Texture bundle map path does not match its declared format.")
                if file_name not in by_name:
                    raise ValueError("Texture bundle image file is missing.")
                info = by_name[file_name]
                if not 1 <= info.file_size <= MAX_TEXTURE_BYTES:
                    raise ValueError("Each texture must be no larger than 25 MB.")
                total += info.file_size
                if total > MAX_TOTAL_IMAGE_BYTES:
                    raise ValueError("Texture bundle expands beyond the 100 MB safety limit.")
                digest = str(record.get("sha256", "")).lower()
                if not _HASH.fullmatch(digest):
                    raise ValueError("Texture bundle image is missing a valid SHA-256 checksum.")
                image = archive.read(info)
                if hashlib.sha256(image).hexdigest() != digest:
                    raise ValueError(f"Texture checksum failed for {file_name}.")
                if mime == "image/png" and not image.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise ValueError("A PNG texture has an invalid file signature.")
                if mime == "image/jpeg" and not image.startswith(b"\xff\xd8\xff"):
                    raise ValueError("A JPG texture has an invalid file signature.")
                if mime == "image/webp" and not (image.startswith(b"RIFF") and image[8:12] == b"WEBP"):
                    raise ValueError("A WebP texture has an invalid file signature.")
                try:
                    from PIL import Image
                    with Image.open(io.BytesIO(image)) as decoded:
                        width, height = decoded.size
                        decoded.verify()
                except Exception as exc:
                    raise ValueError(f"Texture image {file_name!r} is not a valid decodable image.") from exc
                if (width < 1 or height < 1 or width > MAX_IMAGE_DIMENSION or
                    height > MAX_IMAGE_DIMENSION):
                    raise ValueError("Texture dimensions exceed the 16,384-pixel side limit.")
                total_pixels += int(width) * int(height)
                if total_pixels > MAX_TOTAL_PIXELS:
                    raise ValueError("Texture bundle exceeds the 64-million decoded-pixel budget.")
                if int(record.get("width_px", width)) != width or int(record.get("height_px", height)) != height:
                    raise ValueError("Texture image dimensions do not match its manifest.")
                if str(record.get("map_group", "")).strip() == "":
                    raise ValueError("Texture map group cannot be blank.")
                map_type = str(record.get("map_type", "")).strip()
                if map_type not in SUPPORTED_MAP_TYPES:
                    raise ValueError(
                        "Unsupported texture map type. Use Normal, Displacement, "
                        "Albedo / Base Color, Metallic, Roughness or Ambient Occlusion / AO."
                    )
                if str(record.get("normal_y", "opengl")).lower() not in {"opengl", "directx"}:
                    raise ValueError("Normal map convention must be opengl or directx.")
            return manifest
    except zipfile.BadZipFile as exc:
        raise ValueError("Texture upload is not a valid ZIP archive.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Texture bundle manifest is not valid UTF-8 JSON.") from exc


def _database_url() -> str:
    value = os.getenv("DATABASE_URL", "").strip()
    if not value.startswith(("postgres://", "postgresql://")):
        raise RuntimeError("Texture bundle storage requires a PostgreSQL DATABASE_URL.")
    return value


async def store_texture_bundle(bundle_id: str, token: str, payload: bytes, client_hash: str) -> None:
    if not _ID.fullmatch(bundle_id):
        raise ValueError("Invalid texture bundle ID.")
    if not token or len(token) < 32:
        raise ValueError("Texture bundle capability token is invalid.")
    if not re.fullmatch(r"[0-9a-f]{32}", client_hash):
        raise ValueError("Texture upload client identifier is invalid.")
    validate_texture_bundle(payload)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    archive_hash = hashlib.sha256(payload).hexdigest()
    async with await psycopg.AsyncConnection.connect(
        _database_url(), connect_timeout=10, sslmode="require"
    ) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {BUNDLE_TABLE} (
                    bundle_id text PRIMARY KEY CHECK (bundle_id ~ '^[0-9a-f]{{32}}$'),
                    token_hash text NOT NULL,
                    archive_sha256 text NOT NULL,
                    archive bytea NOT NULL,
                    client_hash text,
                    created_at timestamptz NOT NULL DEFAULT now(),
                    expires_at timestamptz NOT NULL
                )
                """
            )
            await cursor.execute(
                f"ALTER TABLE {BUNDLE_TABLE} ADD COLUMN IF NOT EXISTS client_hash text"
            )
            await cursor.execute(f"ALTER TABLE {BUNDLE_TABLE} ENABLE ROW LEVEL SECURITY")
            await cursor.execute(f"REVOKE ALL ON TABLE {BUNDLE_TABLE} FROM PUBLIC, anon, authenticated")
            await cursor.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {BUNDLE_TABLE} TO service_role")
            await cursor.execute(
                f"CREATE INDEX IF NOT EXISTS hallsforge_texture_bundles_expiry_idx ON {BUNDLE_TABLE} (expires_at)"
            )
            await cursor.execute(
                f"CREATE INDEX IF NOT EXISTS hallsforge_texture_bundles_client_created_idx ON {BUNDLE_TABLE} (client_hash, created_at DESC)"
            )
            await cursor.execute(
                f"DELETE FROM {BUNDLE_TABLE} WHERE expires_at <= now()"
            )
            await cursor.execute(
                f"SELECT count(*) FROM {BUNDLE_TABLE} WHERE client_hash=%s AND created_at >= now() - interval '1 hour'",
                (client_hash,),
            )
            recent_uploads = int((await cursor.fetchone())[0])
            if recent_uploads >= 5:
                raise ValueError("Texture upload limit reached. Try again later.")
            await cursor.execute(
                f"SELECT count(*) FROM {BUNDLE_TABLE} WHERE created_at >= now() - interval '1 hour'"
            )
            global_uploads = int((await cursor.fetchone())[0])
            if global_uploads >= 30:
                raise ValueError("Global texture upload capacity reached. Try again later.")
            await cursor.execute(
                f"""
                INSERT INTO {BUNDLE_TABLE}
                    (bundle_id, token_hash, archive_sha256, archive, client_hash, expires_at)
                VALUES (%s, %s, %s, %s, %s, now() + interval '{BUNDLE_TTL_HOURS} hours')
                ON CONFLICT (bundle_id) DO UPDATE SET
                    token_hash=EXCLUDED.token_hash,
                    archive_sha256=EXCLUDED.archive_sha256,
                    archive=EXCLUDED.archive,
                    created_at=now(),
                    expires_at=EXCLUDED.expires_at
                """,
                (bundle_id, token_hash, archive_hash, payload, client_hash),
            )
        await connection.commit()


async def read_texture_bundle(bundle_id: str, token: str) -> bytes | None:
    if not _ID.fullmatch(bundle_id) or not token:
        return None
    async with await psycopg.AsyncConnection.connect(
        _database_url(), connect_timeout=10, sslmode="require"
    ) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(
                f"""
                SELECT token_hash, archive_sha256, archive
                FROM {BUNDLE_TABLE}
                WHERE bundle_id=%s AND expires_at > now()
                """,
                (bundle_id,),
            )
            row = await cursor.fetchone()
    if not row:
        return None
    supplied_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(str(row[0]), supplied_hash):
        return None
    payload = bytes(row[2])
    if hashlib.sha256(payload).hexdigest() != str(row[1]):
        return None
    return payload


__all__ = [
    "MAX_BUNDLE_BYTES", "validate_texture_bundle",
    "store_texture_bundle", "read_texture_bundle",
]
