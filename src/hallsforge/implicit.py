"""Implicit fields and smooth metaballs."""
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .errors import GeometryError
from .volume import VoxelVolume


class ImplicitField:
    iso_level = 0.0

    def evaluate(self, points: np.ndarray) -> np.ndarray:
        raise NotImplementedError

    def sample(self, bounds: Sequence[float], resolution=(48,48,48)) -> VoxelVolume:
        return VoxelVolume.from_function(self.evaluate, bounds, resolution)

    def to_mesh(self, bounds: Sequence[float], resolution=(48,48,48), level=None):
        return self.sample(bounds, resolution).to_mesh(self.iso_level if level is None else level)


@dataclass(slots=True)
class SphereField(ImplicitField):
    center: Sequence[float] = (0,0,0)
    radius: float = 1.0
    iso_level: float = 0.0

    def __post_init__(self):
        c = np.asarray(self.center, dtype=float)
        if c.shape != (3,) or not np.isfinite(c).all() or not np.isfinite(self.radius) or self.radius <= 0:
            raise GeometryError("Sphere field needs a finite center and positive radius.")
        self.center = tuple(c)

    def evaluate(self, points):
        p = np.asarray(points, dtype=float)
        if p.shape[-1] != 3:
            raise GeometryError("Field points must end in xyz.")
        return self.radius - np.linalg.norm(p-np.asarray(self.center), axis=-1)


@dataclass(frozen=True, slots=True)
class Metaball:
    center: tuple[float,float,float]
    radius: float = 1.0

    def __post_init__(self):
        c = np.asarray(self.center, dtype=float)
        if c.shape != (3,) or not np.isfinite(c).all() or not np.isfinite(self.radius) or self.radius <= 0:
            raise GeometryError("Metaball needs a finite 3D center and positive radius.")
        object.__setattr__(self, "center", tuple(c))


@dataclass(slots=True)
class MetaballField(ImplicitField):
    metaballs: Sequence[Metaball]
    iso_level: float = float(np.exp(-1))

    def __post_init__(self):
        if not self.metaballs or not np.isfinite(self.iso_level) or self.iso_level <= 0:
            raise GeometryError("Metaball field needs balls and a positive finite threshold.")
        self.metaballs = tuple(self.metaballs)

    def evaluate(self, points):
        p = np.asarray(points, dtype=float)
        if p.shape[-1] != 3:
            raise GeometryError("Field points must end in xyz.")
        result = np.zeros(p.shape[:-1], dtype=float)
        for ball in self.metaballs:
            delta = p - np.asarray(ball.center)
            result += np.exp(-np.sum(delta*delta, axis=-1)/(ball.radius**2))
        return result
