"""Regular voxel scalar fields and marching-cubes extraction."""
from dataclasses import dataclass
from typing import Sequence, Callable

import numpy as np

from .errors import GeometryError
from .mesh import Mesh


@dataclass(slots=True)
class VoxelVolume:
    """Scalar grid stored z-y-x; origin and spacing use x-y-z coordinates."""
    values: np.ndarray
    origin: Sequence[float] = (0, 0, 0)
    spacing: Sequence[float] = (1, 1, 1)

    def __post_init__(self):
        values = np.asarray(self.values, dtype=np.float32)
        origin, spacing = np.asarray(self.origin, float), np.asarray(self.spacing, float)
        if values.ndim != 3 or min(values.shape) < 2 or not np.isfinite(values).all():
            raise GeometryError("Voxel values must be a finite 3D array with each dimension >= 2.")
        if origin.shape != (3,) or not np.isfinite(origin).all():
            raise GeometryError("Volume origin must be a finite 3D vector.")
        if spacing.shape != (3,) or not np.isfinite(spacing).all() or np.any(spacing <= 0):
            raise GeometryError("Volume spacing must be positive finite xyz values.")
        self.values, self.origin, self.spacing = values.copy(), tuple(origin), tuple(spacing)

    @property
    def shape_xyz(self):
        nz, ny, nx = self.values.shape
        return nx, ny, nz

    @property
    def bounds(self):
        nx, ny, nz = self.shape_xyz
        o, s = np.asarray(self.origin), np.asarray(self.spacing)
        return o.copy(), o + s*np.array([nx-1, ny-1, nz-1])

    @classmethod
    def from_function(cls, function: Callable[[np.ndarray], np.ndarray],
                      bounds: Sequence[float], resolution=(48,48,48)):
        b = np.asarray(bounds, dtype=float)
        if b.shape != (6,) or not np.isfinite(b).all() or np.any(b[::2] >= b[1::2]):
            raise GeometryError("Bounds must be finite (xmin,xmax,ymin,ymax,zmin,zmax).")
        if len(resolution) != 3 or any(int(n) != n or n < 2 for n in resolution):
            raise GeometryError("Resolution must contain three integer values >= 2.")
        nx, ny, nz = map(int, resolution)
        xmin,xmax,ymin,ymax,zmin,zmax = b
        x, y, z = np.linspace(xmin,xmax,nx), np.linspace(ymin,ymax,ny), np.linspace(zmin,zmax,nz)
        zz, yy, xx = np.meshgrid(z, y, x, indexing="ij")
        points = np.stack((xx,yy,zz), axis=-1)
        values = np.asarray(function(points), dtype=np.float32)
        if values.shape != (nz,ny,nx):
            raise GeometryError("Scalar callback returned an unexpected array shape.")
        spacing = ((xmax-xmin)/(nx-1), (ymax-ymin)/(ny-1), (zmax-zmin)/(nz-1))
        return cls(values, (xmin,ymin,zmin), spacing)

    def to_mesh(self, level: float = 0.0) -> Mesh:
        lo, hi = float(self.values.min()), float(self.values.max())
        if not np.isfinite(level) or not lo <= level <= hi or lo == hi:
            raise GeometryError(f"Isosurface level must be within volume range [{lo}, {hi}].")
        try:
            from skimage.measure import marching_cubes
        except ImportError as exc:
            raise GeometryError("Volume extraction requires scikit-image.") from exc
        sx, sy, sz = self.spacing
        verts, faces, _normals, _values = marching_cubes(self.values, level=level, spacing=(sz,sy,sx))
        verts = verts[:,[2,1,0]] + np.asarray(self.origin)
        return Mesh(verts, faces[:,[0,2,1]])
