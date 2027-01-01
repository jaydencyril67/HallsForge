"""Physically based materials used by HallsForge GLB exports."""
from __future__ import annotations

from dataclasses import dataclass
import math

from .errors import GeometryError


@dataclass(frozen=True, slots=True)
class Material:
    """Validated glTF metallic-roughness material.

    base_color uses normalized RGBA channels in the range [0, 1].
    """

    name: str = "HallsForge Neutral Clay"
    base_color: tuple[float, ...] = (0.46, 0.47, 0.49, 1.0)
    metallic_factor: float = 0.0
    roughness_factor: float = 0.92
    double_sided: bool = False

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise GeometryError("Material name must be a non-empty string.")
        try:
            color = tuple(float(channel) for channel in self.base_color)
        except (TypeError, ValueError) as exc:
            raise GeometryError(
                "Material base_color must contain three or four numeric channels."
            ) from exc
        if len(color) == 3:
            color = (*color, 1.0)
        if len(color) != 4 or not all(
            math.isfinite(channel) and 0.0 <= channel <= 1.0
            for channel in color
        ):
            raise GeometryError(
                "Material base_color must be finite normalized RGBA values in [0, 1]."
            )
        metallic = float(self.metallic_factor)
        roughness = float(self.roughness_factor)
        if not math.isfinite(metallic) or not 0.0 <= metallic <= 1.0:
            raise GeometryError("Material metallic_factor must be in [0, 1].")
        if not math.isfinite(roughness) or not 0.0 <= roughness <= 1.0:
            raise GeometryError("Material roughness_factor must be in [0, 1].")
        if not isinstance(self.double_sided, bool):
            raise GeometryError("Material double_sided must be boolean.")
        object.__setattr__(self, "base_color", color)
        object.__setattr__(self, "metallic_factor", metallic)
        object.__setattr__(self, "roughness_factor", roughness)

    def to_trimesh_material(self):
        """Build a trimesh PBR material from normalized HallsForge values."""
        from trimesh.visual.material import PBRMaterial

        channels = tuple(int(round(channel * 255.0)) for channel in self.base_color)
        return PBRMaterial(
            name=self.name,
            baseColorFactor=channels,
            metallicFactor=self.metallic_factor,
            roughnessFactor=self.roughness_factor,
            doubleSided=self.double_sided,
        )


DEFAULT_CLAY = Material(
    name="HallsForge Neutral Clay",
    base_color=(0.46, 0.47, 0.49, 1.0),
    metallic_factor=0.0,
    roughness_factor=0.92,
)

# Backwards-compatible import alias. The default export finish is now clay;
# scripts that need metal should pass an explicit Material instance.
DEFAULT_POLISHED_METAL = DEFAULT_CLAY

__all__ = ["DEFAULT_CLAY", "DEFAULT_POLISHED_METAL", "Material"]
