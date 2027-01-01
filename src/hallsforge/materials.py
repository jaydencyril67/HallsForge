"""Reusable PBR materials and image-backed texture maps."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import math

import numpy as np

from .errors import GeometryError

_TEXTURE_ROLES = {
    "base_color", "normal", "roughness", "metallic", "occlusion",
    "orm", "emissive", "opacity", "height", "other",
}


@dataclass(frozen=True, slots=True)
class TextureMap:
    """Reusable image reference for one PBR channel.

    normal_y accepts opengl (positive Y, glTF convention) or directx
    (negative Y). DirectX maps are converted on an export copy only.
    """

    path: str | Path
    role: str = "base_color"
    normal_y: str = "opengl"

    def __post_init__(self):
        if not isinstance(self.path, (str, Path)) or not str(self.path).strip():
            raise GeometryError("TextureMap path must be a non-empty file path.")
        role = str(self.role).strip().lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "basecolor": "base_color", "albedo": "base_color", "diffuse": "base_color",
            "other": "other",
            "ao": "occlusion", "ambient_occlusion": "occlusion",
            "metalness": "metallic", "displacement": "height",
            "alpha": "opacity", "mask": "opacity", "emission": "emissive",
        }
        role = aliases.get(role, role)
        if role not in _TEXTURE_ROLES:
            raise GeometryError(f"Unsupported texture map role {self.role!r}.")
        normal_y = str(self.normal_y).strip().lower()
        if normal_y not in {"opengl", "directx"}:
            raise GeometryError("normal_y must be 'opengl' or 'directx'.")
        object.__setattr__(self, "path", Path(self.path).expanduser())
        object.__setattr__(self, "role", role)
        object.__setattr__(self, "normal_y", normal_y)

    @property
    def cache_key(self):
        try:
            path = self.path.resolve()
        except OSError:
            path = self.path
        return (str(path), self.role, self.normal_y)

    def load_image(self, image_cache=None):
        """Decode a private PIL image, optionally shared across materials."""
        key = self.cache_key
        if image_cache is not None and key in image_cache:
            return image_cache[key]
        if not self.path.is_file():
            raise GeometryError(f"Texture image does not exist: {self.path}")
        try:
            from PIL import Image, ImageOps
            with Image.open(self.path) as source:
                width, height = source.size
                if (width < 1 or height < 1 or width > 16384 or height > 16384 or
                    width * height > 67_108_864):
                    raise GeometryError("Texture image dimensions exceed the HallsForge safety limit.")
                source.load()
                image = ImageOps.exif_transpose(source)
                if self.role in {"roughness", "metallic", "occlusion", "opacity", "height"}:
                    if image.mode in {"L", "1", "I", "F"}:
                        image = image.convert("L")
                    elif "R" in image.getbands():
                        # PBR scalar maps encode the value in a channel, not
                        # in perceptual luminance. Preserve the red channel.
                        image = image.getchannel("R").convert("L")
                    else:
                        image = image.convert("L")
                elif self.role == "normal":
                    image = image.convert("RGB")
                else:
                    image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                image = image.copy()
                image.format = "JPEG" if source.format == "JPEG" and image.mode in {"RGB", "L"} else "PNG"
            if image.width < 1 or image.height < 1 or image.width > 16384 or image.height > 16384 or image.width * image.height > 67_108_864:
            raise GeometryError("Texture image dimensions exceed the HallsForge safety limit.")
        if self.role == "normal" and self.normal_y == "directx":
                channels = np.asarray(image, dtype=np.uint8).copy()
                channels[..., 1] = 255 - channels[..., 1]
                image = Image.fromarray(channels, mode="RGB")
                image.format = "PNG"
        except Exception as exc:
            raise GeometryError(f"Could not decode texture image {self.path.name!r}: {exc}") from exc
        if image_cache is not None:
            image_cache[key] = image
        return image


def _load_map(value, role, image_cache=None):
    if value is None:
        return None
    texture = value if isinstance(value, TextureMap) else TextureMap(value, role)
    if texture.role != role and not (role == "occlusion" and texture.role == "orm"):
        raise GeometryError(f"Expected a {role!r} map, received {texture.role!r}.")
    return texture.load_image(image_cache)


def _resample_channel(image, size):
    from PIL import Image
    channel = image.convert("L")
    if channel.size != size:
        channel = channel.resize(size, Image.Resampling.LANCZOS)
    return channel


def _pack_orm(occlusion, roughness, metallic):
    """Pack glTF ORM channels: AO=R, roughness=G, metallic=B."""
    from PIL import Image
    sources = [item for item in (occlusion, roughness, metallic) if item is not None]
    if not sources:
        return None
    size = (max(image.width for image in sources), max(image.height for image in sources))
    red = _resample_channel(occlusion, size) if occlusion is not None else Image.new("L", size, 255)
    green = _resample_channel(roughness, size) if roughness is not None else Image.new("L", size, 255)
    blue = _resample_channel(metallic, size) if metallic is not None else Image.new("L", size, 0)
    packed = Image.merge("RGB", (red, green, blue))
    packed.format = "PNG"
    return packed


def _height_to_normal(height_image, strength):
    """Convert a height image into a tangent-space +Y normal map on a copy."""
    from PIL import Image
    height = np.asarray(height_image.convert("L"), dtype=np.float32) / 255.0
    # np.gradient uses one-sided differences at borders rather than wrapping
    # opposite texture edges together, avoiding false seams on non-tileable maps.
    dy, dx = np.gradient(height)
    dx *= float(strength)
    dy *= float(strength)
    normals = np.stack((-dx, -dy, np.ones_like(height)), axis=-1)
    normals /= np.maximum(np.linalg.norm(normals, axis=-1, keepdims=True), 1e-8)
    encoded = np.rint((normals * 0.5 + 0.5) * 255.0).clip(0, 255).astype(np.uint8)
    result = Image.fromarray(encoded, mode="RGB")
    result.format = "PNG"
    return result


def _merge_opacity(base_color, opacity):
    from PIL import Image, ImageChops
    if opacity is None:
        return base_color
    if base_color is None:
        alpha = opacity.convert("L")
        base_color = Image.new("RGB", alpha.size, (255, 255, 255)).convert("RGBA")
    else:
        base_color = base_color.convert("RGBA")
        alpha = opacity.convert("L")
        if alpha.size != base_color.size:
            alpha = alpha.resize(base_color.size, Image.Resampling.LANCZOS)
    base_color.putalpha(ImageChops.multiply(base_color.getchannel("A"), alpha))
    base_color.format = "PNG"
    return base_color


@dataclass(frozen=True, slots=True)
class Material:
    """Validated glTF metallic-roughness PBR material with optional maps."""

    name: str = "HallsForge Neutral Clay"
    base_color: tuple[float, ...] = (0.46, 0.47, 0.49, 1.0)
    metallic_factor: float = 0.0
    roughness_factor: float = 0.92
    double_sided: bool = False
    base_color_texture: TextureMap | str | Path | None = None
    normal_texture: TextureMap | str | Path | None = None
    roughness_texture: TextureMap | str | Path | None = None
    metallic_texture: TextureMap | str | Path | None = None
    occlusion_texture: TextureMap | str | Path | None = None
    orm_texture: TextureMap | str | Path | None = None
    emissive_texture: TextureMap | str | Path | None = None
    opacity_texture: TextureMap | str | Path | None = None
    height_texture: TextureMap | str | Path | None = None
    emissive_factor: tuple[float, ...] = (0.0, 0.0, 0.0)
    alpha_mode: str | None = None
    alpha_cutoff: float = 0.5
    height_scale: float = 1.0

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise GeometryError("Material name must be a non-empty string.")
        try:
            color = tuple(float(channel) for channel in self.base_color)
            emissive = tuple(float(channel) for channel in self.emissive_factor)
        except (TypeError, ValueError) as exc:
            raise GeometryError("Material colours must contain numeric channels.") from exc
        if len(color) == 3:
            color = (*color, 1.0)
        if len(color) != 4 or not all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in color):
            raise GeometryError("Material base_color must be normalized RGBA values in [0, 1].")
        if len(emissive) != 3 or not all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in emissive):
            raise GeometryError("Material emissive_factor must contain three normalized values in [0, 1].")
        metallic = float(self.metallic_factor)
        roughness = float(self.roughness_factor)
        cutoff = float(self.alpha_cutoff)
        height_scale = float(self.height_scale)
        if not math.isfinite(metallic) or not 0.0 <= metallic <= 1.0:
            raise GeometryError("Material metallic_factor must be in [0, 1].")
        if not math.isfinite(roughness) or not 0.0 <= roughness <= 1.0:
            raise GeometryError("Material roughness_factor must be in [0, 1].")
        if not isinstance(self.double_sided, bool):
            raise GeometryError("Material double_sided must be boolean.")
        if not math.isfinite(cutoff) or not 0.0 <= cutoff <= 1.0:
            raise GeometryError("Material alpha_cutoff must be in [0, 1].")
        if not math.isfinite(height_scale) or height_scale < 0.0:
            raise GeometryError("Material height_scale must be finite and non-negative.")
        alpha_mode = None if self.alpha_mode is None else str(self.alpha_mode).upper()
        if alpha_mode not in {None, "OPAQUE", "MASK", "BLEND"}:
            raise GeometryError("Material alpha_mode must be OPAQUE, MASK, BLEND or None.")
        roles = (
            ("base_color_texture", "base_color"), ("normal_texture", "normal"),
            ("roughness_texture", "roughness"), ("metallic_texture", "metallic"),
            ("occlusion_texture", "occlusion"), ("orm_texture", "orm"),
            ("emissive_texture", "emissive"), ("opacity_texture", "opacity"),
            ("height_texture", "height"),
        )
        for attribute, role in roles:
            value = getattr(self, attribute)
            if value is not None and not isinstance(value, TextureMap):
                object.__setattr__(self, attribute, TextureMap(value, role))
            elif isinstance(value, TextureMap) and value.role not in {role, "orm"}:
                raise GeometryError(f"{attribute} expects a {role!r} TextureMap.")
        if self.orm_texture is not None and (
            self.roughness_texture is not None or self.metallic_texture is not None
        ):
            raise GeometryError(
                "Use either one packed ORM texture or separate roughness/metallic maps, not both."
            )
        object.__setattr__(self, "base_color", color)
        object.__setattr__(self, "emissive_factor", emissive)
        object.__setattr__(self, "metallic_factor", metallic)
        object.__setattr__(self, "roughness_factor", roughness)
        object.__setattr__(self, "alpha_cutoff", cutoff)
        object.__setattr__(self, "height_scale", height_scale)
        object.__setattr__(self, "alpha_mode", alpha_mode)

    @property
    def has_textures(self) -> bool:
        return any(getattr(self, name) is not None for name in (
            "base_color_texture", "normal_texture", "roughness_texture",
            "metallic_texture", "occlusion_texture", "orm_texture",
            "emissive_texture", "opacity_texture", "height_texture",
        ))

    def to_trimesh_material(self, image_cache=None):
        """Build a glTF-compatible trimesh PBR material from shared images."""
        from trimesh.visual.material import PBRMaterial
        channels = tuple(int(round(channel * 255.0)) for channel in self.base_color)
        base_color_image = _load_map(self.base_color_texture, "base_color", image_cache)
        opacity_image = _load_map(self.opacity_texture, "opacity", image_cache)
        base_color_image = _merge_opacity(base_color_image, opacity_image)

        if self.orm_texture is not None:
            packed = _load_map(self.orm_texture, "orm", image_cache)
            metallic_roughness_image = packed
            occlusion_image = _load_map(self.occlusion_texture, "occlusion", image_cache) or packed
        else:
            roughness = _load_map(self.roughness_texture, "roughness", image_cache)
            metallic = _load_map(self.metallic_texture, "metallic", image_cache)
            occlusion = _load_map(self.occlusion_texture, "occlusion", image_cache)
            if roughness is not None or metallic is not None:
                metallic_roughness_image = _pack_orm(occlusion, roughness, metallic)
                occlusion_image = metallic_roughness_image if occlusion is not None else None
            else:
                metallic_roughness_image = None
                occlusion_image = occlusion

        normal_image = _load_map(self.normal_texture, "normal", image_cache)
        if normal_image is None and self.height_texture is not None and self.height_scale > 0.0:
            height_image = _load_map(self.height_texture, "height", image_cache)
            normal_image = _height_to_normal(height_image, self.height_scale)
        emissive_image = _load_map(self.emissive_texture, "emissive", image_cache)
        alpha_mode = self.alpha_mode or ("BLEND" if opacity_image is not None else "OPAQUE")
        material_args = {
            "name": self.name,
            "baseColorFactor": channels,
            "metallicFactor": self.metallic_factor,
            "roughnessFactor": self.roughness_factor,
            "doubleSided": self.double_sided,
            "baseColorTexture": base_color_image,
            "metallicRoughnessTexture": metallic_roughness_image,
            "normalTexture": normal_image,
            "occlusionTexture": occlusion_image,
            "emissiveTexture": emissive_image,
            "emissiveFactor": tuple(float(value) for value in self.emissive_factor),
            "alphaMode": alpha_mode,
        }
        if alpha_mode == "MASK":
            material_args["alphaCutoff"] = self.alpha_cutoff
        return PBRMaterial(**material_args)


DEFAULT_CLAY = Material(
    name="HallsForge Neutral Clay",
    base_color=(0.46, 0.47, 0.49, 1.0),
    metallic_factor=0.0,
    roughness_factor=0.92,
)
DEFAULT_POLISHED_METAL = DEFAULT_CLAY

__all__ = ["DEFAULT_CLAY", "DEFAULT_POLISHED_METAL", "Material", "TextureMap"]
