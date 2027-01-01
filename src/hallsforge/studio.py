"""Map-free studio presentation settings for neutral clay model previews.

This module describes presentation settings only. It does not add cameras,
lights, environment images, or materials to exported gameplay GLBs.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math

import numpy as np

from .errors import GeometryError


@dataclass(frozen=True, slots=True)
class ClayStudioProfile:
    """Validated look-development settings for geometry-only studio previews."""

    name: str = "HallsForge Neutral Clay Studio"
    environment: str = "neutral"
    tone_mapping: str = "neutral"
    exposure: float = 0.85
    shadow_intensity: float = 1.0
    shadow_softness: float = 0.82
    field_of_view_degrees: float = 32.0
    camera_azimuth_degrees: float = 35.0
    camera_elevation_degrees: float = 68.0
    rotation_per_second_degrees: float = 7.0
    background_rgb: tuple[float, float, float] = (0.105, 0.112, 0.13)

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise GeometryError("Studio profile name must be non-empty.")
        if self.environment != "neutral":
            raise GeometryError("The built-in clay studio uses the map-free neutral environment.")
        if self.tone_mapping not in ("neutral", "aces", "filmic"):
            raise GeometryError("tone_mapping must be 'neutral', 'aces', or 'filmic'.")
        if not np.isfinite(self.exposure) or not 0.1 <= self.exposure <= 4.0:
            raise GeometryError("exposure must be in [0.1, 4].")
        if not np.isfinite(self.shadow_intensity) or not 0.0 <= self.shadow_intensity <= 2.0:
            raise GeometryError("shadow_intensity must be in [0, 2].")
        if not np.isfinite(self.shadow_softness) or not 0.0 <= self.shadow_softness <= 1.0:
            raise GeometryError("shadow_softness must be in [0, 1].")
        if not np.isfinite(self.field_of_view_degrees) or not 5.0 <= self.field_of_view_degrees <= 90.0:
            raise GeometryError("field_of_view_degrees must be in [5, 90].")
        if not np.isfinite(self.camera_azimuth_degrees):
            raise GeometryError("camera_azimuth_degrees must be finite.")
        if not np.isfinite(self.camera_elevation_degrees) or not 1.0 <= self.camera_elevation_degrees <= 179.0:
            raise GeometryError("camera_elevation_degrees must be in [1, 179].")
        if not np.isfinite(self.rotation_per_second_degrees) or not 0.0 <= self.rotation_per_second_degrees <= 90.0:
            raise GeometryError("rotation_per_second_degrees must be in [0, 90].")
        colour = tuple(float(value) for value in self.background_rgb)
        if len(colour) != 3 or not all(np.isfinite(value) and 0.0 <= value <= 1.0 for value in colour):
            raise GeometryError("background_rgb must contain three finite values in [0, 1].")
        object.__setattr__(self, "background_rgb", colour)

    def camera_for_bounds(self, bounds, *, margin=1.2):
        """Return a centred camera target and safe orbit radius for mesh/scene bounds."""
        values = np.asarray(bounds, dtype=float)
        if values.shape != (2, 3) or not np.isfinite(values).all():
            raise GeometryError("bounds must be a finite (2, 3) lower/upper array.")
        if np.any(values[1] <= values[0]):
            raise GeometryError("Every bounds maximum must be greater than its minimum.")
        if not np.isfinite(margin) or margin < 1.0 or margin > 4.0:
            raise GeometryError("camera margin must be in [1, 4].")
        target = (values[0] + values[1]) * 0.5
        radius = float(np.linalg.norm(values[1] - values[0]) * 0.5)
        half_angle = math.radians(self.field_of_view_degrees * 0.5)
        distance = radius / max(math.sin(half_angle), 1e-6) * float(margin)
        return {
            "target": tuple(float(value) for value in target),
            "distance": float(distance),
            "field_of_view_degrees": float(self.field_of_view_degrees),
            "azimuth_degrees": float(self.camera_azimuth_degrees),
            "elevation_degrees": float(self.camera_elevation_degrees),
            "near": max(0.001, radius * 0.001),
            "far": max(10.0, distance + radius * 4.0),
        }

    def to_dict(self):
        """Return plain, serialisable presentation settings for a renderer adapter."""
        return asdict(self)


CLAY_STUDIO = ClayStudioProfile()

__all__ = ["ClayStudioProfile", "CLAY_STUDIO"]
