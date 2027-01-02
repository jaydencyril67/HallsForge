"""Manifest-backed reusable texture library for isolated HallsForge jobs."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath

from .errors import GeometryError
from .materials import Material, TextureMap


_MAP_ALIASES = {
    "normal": "normal",
    "normal (opengl +y)": "normal",
    "normal (directx -y)": "normal",
    "displacement": "height",
    "height / displacement": "height",
    "height": "height",
    "albedo/base color": "base_color",
    "albedo / base color": "base_color",
    "albedo": "base_color",
    "base color": "base_color",
    "base_color": "base_color",
    "basecolor": "base_color",
    "diffuse": "base_color",
    "metallic": "metallic",
    "metalness": "metallic",
    "metal": "metallic",
    "roughness": "roughness",
    "rough": "roughness",
    "ambient occlusion/ao": "occlusion",
    "ambient occlusion / ao": "occlusion",
    "ambient occlusion": "occlusion",
    "ambient_occlusion": "occlusion",
    "occlusion": "occlusion",
    "ao": "occlusion",
}
_MAX_TEXTURES = 128
_MAX_FILE_BYTES = 25 * 1024 * 1024
_MAX_TOTAL_BYTES = 100 * 1024 * 1024
_MAX_TOTAL_PIXELS = 64_000_000
_MAX_IMAGE_DIMENSION = 16384


def _role(value: str) -> str:
    raw = str(value).strip().lower()
    if raw.startswith("normal"):
        return "normal"
    normalized = raw.replace("-", "_")
    result = _MAP_ALIASES.get(normalized, _MAP_ALIASES.get(normalized.replace("_", " ")))
    if result is None:
        raise GeometryError(f"Unsupported texture map type {value!r}.")
    return result


@dataclass(frozen=True, slots=True)
class TextureAsset:
    id: str
    name: str
    group: str
    map_type: str
    path: Path
    mime_type: str
    sha256: str
    normal_y: str = "opengl"

    @property
    def role(self) -> str:
        if self.map_type.strip().lower().startswith("normal"):
            return "normal"
        return _role(self.map_type)

    def as_map(self) -> TextureMap:
        return TextureMap(self.path, self.role, self.normal_y)


class TextureLibrary:
    """Read-only view of the textures attached to the current generation job.

    Use TextureLibrary.from_environment() in a generation script. A material
    group can then be converted into a reusable Material and assigned to one or
    more SceneNode objects. The source images are never rewritten.
    """

    def __init__(self, assets=(), *, root: str | Path | None = None, disabled=False):
        self.root = None if root is None else Path(root).resolve()
        self.disabled = bool(disabled)
        self._assets = tuple(assets)
        if len(self._assets) > _MAX_TEXTURES:
            raise GeometryError("Texture library exceeds the per-job map limit.")

    @classmethod
    def from_environment(cls) -> "TextureLibrary":
        mode = os.getenv("HALLSFORGE_TEXTURE_MODE", "TEXTURED").strip().upper()
        if mode in {"TEXTURELESS", "OFF", "DISABLED", "0", "FALSE"}:
            return cls(disabled=True)
        directory = os.getenv("HALLSFORGE_TEXTURE_DIR", "").strip()
        if not directory:
            return cls()
        return cls.from_directory(directory)

    @classmethod
    def from_directory(cls, directory: str | Path) -> "TextureLibrary":
        root = Path(directory).expanduser().resolve()
        manifest_path = root / "manifest.json"
        if not root.is_dir() or not manifest_path.is_file():
            raise GeometryError("Texture library directory or manifest.json is missing.")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise GeometryError(f"Could not read the texture library manifest: {exc}") from exc
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
            raise GeometryError("Unsupported HallsForge texture library manifest version.")
        records = manifest.get("textures")
        if not isinstance(records, list) or len(records) > _MAX_TEXTURES:
            raise GeometryError("Texture library manifest has an invalid texture list.")
        assets = []
        total_bytes = 0
        total_pixels = 0
        seen_ids = set()
        for record in records:
            if not isinstance(record, dict):
                raise GeometryError("Texture library contains an invalid map record.")
            texture_id = str(record.get("id", ""))
            if len(texture_id) != 32 or any(ch not in "0123456789abcdef" for ch in texture_id):
                raise GeometryError("Texture library contains an invalid texture ID.")
            if texture_id in seen_ids:
                raise GeometryError("Texture library contains a duplicate texture ID.")
            seen_ids.add(texture_id)
            if not record.get("enabled", True):
                continue
            relative = PurePosixPath(str(record.get("file_name", "")))
            if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
                raise GeometryError("Texture library contains an unsafe image path.")
            path = (root / Path(*relative.parts)).resolve()
            if root not in path.parents or not path.is_file():
                raise GeometryError("Texture library image path is missing or outside its bundle.")
            size = path.stat().st_size
            total_bytes += size
            if size < 1 or size > _MAX_FILE_BYTES or total_bytes > _MAX_TOTAL_BYTES:
                raise GeometryError("Texture library image storage exceeds its safety limits.")
            try:
                from PIL import Image
                with Image.open(path) as image:
                    width, height = image.size
                    image.verify()
            except Exception as exc:
                raise GeometryError(f"Texture image {path.name!r} could not be inspected: {exc}") from exc
            if (width < 1 or height < 1 or width > _MAX_IMAGE_DIMENSION or
                height > _MAX_IMAGE_DIMENSION):
                raise GeometryError("Texture image dimensions exceed the 16,384-pixel side limit.")
            if record.get("width_px") is not None and int(record["width_px"]) != width:
                raise GeometryError(f"Texture width metadata does not match {path.name!r}.")
            if record.get("height_px") is not None and int(record["height_px"]) != height:
                raise GeometryError(f"Texture height metadata does not match {path.name!r}.")
            total_pixels += int(width) * int(height)
            if total_pixels > _MAX_TOTAL_PIXELS:
                raise GeometryError("Texture library exceeds the 64-million decoded-pixel job budget.")
            mime = str(record.get("mime_type", "")).lower()
            if mime not in {"image/jpeg", "image/png", "image/webp"}:
                raise GeometryError("Texture library contains an unsupported image format.")
            expected_hash = str(record.get("sha256", "")).lower()
            if len(expected_hash) != 64:
                raise GeometryError("Texture library image is missing its SHA-256 checksum.")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != expected_hash:
                raise GeometryError(f"Texture checksum failed for {path.name!r}.")
            raw_map_type = str(record.get("map_type", "Albedo/Base Color"))
            role = _role(raw_map_type)
            map_type = {
                "normal": "Normal",
                "height": "Displacement",
                "base_color": "Albedo/Base Color",
                "metallic": "Metallic",
                "roughness": "Roughness",
                "occlusion": "Ambient Occlusion/AO",
            }[role]
            normal_y = str(record.get("normal_y", "opengl")).lower()
            if normal_y not in {"opengl", "directx"}:
                raise GeometryError("Normal map convention must be opengl or directx.")
            assets.append(TextureAsset(
                id=texture_id,
                name=str(record.get("name", path.stem))[:80],
                group=str(record.get("map_group", "Unassigned"))[:60] or "Unassigned",
                map_type=map_type,
                path=path,
                mime_type=mime,
                sha256=expected_hash,
                normal_y=normal_y,
            ))
        return cls(assets, root=root)

    @property
    def assets(self) -> tuple[TextureAsset, ...]:
        return self._assets

    @property
    def groups(self) -> tuple[str, ...]:
        return tuple(sorted({asset.group for asset in self._assets}))

    def list_maps(self, group: str | None = None) -> tuple[TextureAsset, ...]:
        if group is None:
            return self._assets
        return tuple(asset for asset in self._assets if asset.group.casefold() == group.casefold())

    def get(self, name_or_id: str) -> TextureAsset:
        query = str(name_or_id).strip().casefold()
        matches = [asset for asset in self._assets
                   if asset.id.casefold() == query or asset.name.casefold() == query]
        if len(matches) != 1:
            raise GeometryError(f"Texture lookup {name_or_id!r} returned {len(matches)} matches.")
        return matches[0]

    def _one(self, group: str, role: str) -> TextureAsset | None:
        matches = [
            asset for asset in self._assets
            if asset.group.casefold() == group.casefold() and asset.role == role
        ]
        if len(matches) > 1:
            names = ", ".join(asset.name for asset in matches)
            raise GeometryError(
                f"Material group {group!r} has multiple {role} maps ({names}); keep one active map per role."
            )
        return matches[0] if matches else None

    def material(
        self,
        group: str,
        *,
        name: str | None = None,
        base_color: tuple[float, ...] | None = None,
        metallic_factor: float | None = None,
        roughness_factor: float | None = None,
        height_scale: float = 1.0,
        alpha_mode: str | None = None,
        double_sided: bool = False,
    ) -> Material:
        """Build a PBR material from the active maps in one material group."""
        if self.disabled:
            raise GeometryError("Texture use is disabled for this generation.")
        label = str(group).strip()
        if not label:
            raise GeometryError("A material group name is required.")
        maps = {role: self._one(label, role) for role in (
            "normal", "height", "base_color", "metallic", "roughness", "occlusion",
        )}
        # The library calls this map Displacement; the engine consumes it as height.
        if not any(maps.values()):
            raise GeometryError(f"Material group {label!r} contains no enabled texture maps.")
        color_map = maps["base_color"]
        metal_map = maps["metallic"]
        rough_map = maps["roughness"]
        return Material(
            name=name or label,
            base_color=base_color or ((1.0, 1.0, 1.0, 1.0) if color_map else (0.46, 0.47, 0.49, 1.0)),
            metallic_factor=(1.0 if metal_map else 0.0) if metallic_factor is None else metallic_factor,
            roughness_factor=(1.0 if rough_map else 0.92) if roughness_factor is None else roughness_factor,
            double_sided=double_sided,
            base_color_texture=color_map.as_map() if color_map else None,
            normal_texture=maps["normal"].as_map() if maps["normal"] else None,
            roughness_texture=maps["roughness"].as_map() if maps["roughness"] else None,
            metallic_texture=maps["metallic"].as_map() if maps["metallic"] else None,
            occlusion_texture=maps["occlusion"].as_map() if maps["occlusion"] else None,
            height_texture=maps["height"].as_map() if maps["height"] and not maps["normal"] else None,
            height_scale=height_scale,
            alpha_mode=alpha_mode,
        )


__all__ = ["TextureAsset", "TextureLibrary"]
