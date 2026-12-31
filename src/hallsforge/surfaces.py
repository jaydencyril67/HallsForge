"""Parametric surfaces and quad tessellation."""
from dataclasses import dataclass
from typing import Callable, Sequence

import numpy as np

from .errors import GeometryError
from .mesh import Mesh


@dataclass(slots=True)
class ParametricSurface:
    evaluator: Callable[[float, float], Sequence[float]]
    u_range: tuple[float, float] = (0, 1)
    v_range: tuple[float, float] = (0, 1)
    wrap_u: bool = False
    wrap_v: bool = False

    def __post_init__(self):
        for interval in (self.u_range, self.v_range):
            if len(interval) != 2 or not np.isfinite(interval).all() or interval[0] == interval[1]:
                raise GeometryError("Surface parameter ranges need two distinct finite values.")

    def evaluate(self, u: float, v: float) -> np.ndarray:
        u0, u1 = self.u_range
        v0, v1 = self.v_range
        point = np.asarray(self.evaluator(u0+(u1-u0)*u, v0+(v1-v0)*v), dtype=float)
        if point.shape != (3,) or not np.isfinite(point).all():
            raise GeometryError("Surface evaluator must return a finite 3D point.")
        return point

    def tessellate(self, u_segments: int = 24, v_segments: int = 12) -> Mesh:
        if u_segments < 1 or v_segments < 1:
            raise GeometryError("Surface segment counts must be positive.")
        nu = u_segments if self.wrap_u else u_segments + 1
        nv = v_segments if self.wrap_v else v_segments + 1
        us = np.linspace(0, 1, nu, endpoint=not self.wrap_u)
        vs = np.linspace(0, 1, nv, endpoint=not self.wrap_v)
        vertices = np.asarray([self.evaluate(float(u), float(v)) for v in vs for u in us])
        faces = []
        for j in range(v_segments):
            j1 = (j + 1) % nv
            for i in range(u_segments):
                i1 = (i + 1) % nu
                a, b = j*nu+i, j*nu+i1
                c, d = j1*nu+i1, j1*nu+i
                faces.append((a, b, c, d))
        return Mesh(vertices, faces)


def plane_surface(origin=(0,0,0), u_axis=(1,0,0), v_axis=(0,1,0)):
    o, u, v = (np.asarray(x, dtype=float) for x in (origin, u_axis, v_axis))
    if any(x.shape != (3,) or not np.isfinite(x).all() for x in (o,u,v)):
        raise GeometryError("Plane origin and axes must be finite 3D vectors.")
    if np.linalg.norm(np.cross(u, v)) < 1e-12:
        raise GeometryError("Plane axes cannot be parallel.")
    return ParametricSurface(lambda s, t: o + s*u + t*v)


def sphere_surface(radius: float = 1.0):
    if not np.isfinite(radius) or radius <= 0:
        raise GeometryError("Sphere radius must be positive and finite.")
    def point(longitude, latitude):
        c = np.cos(latitude)
        return radius*np.array([np.cos(longitude)*c, np.sin(longitude)*c, np.sin(latitude)])
    return ParametricSurface(point, (0, 2*np.pi), (-np.pi/2, np.pi/2), wrap_u=True)
