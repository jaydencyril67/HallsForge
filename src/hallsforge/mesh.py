"""Polygon mesh data, topology queries, and n-gon triangulation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .errors import GeometryError


def _cross2(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    ab, ac = b - a, c - a
    return float(ab[0] * ac[1] - ab[1] * ac[0])


def _triangulate(vertices: np.ndarray, face: tuple[int, ...]) -> list[tuple[int, int, int]]:
    """Ear-clip a planar simple polygon, preserving its original winding."""
    if len(face) == 3:
        return [face]
    points = vertices[np.asarray(face)]
    normal = sum((np.cross(a, b) for a, b in zip(points, np.roll(points, -1, axis=0))),
                 np.zeros(3))
    axis = int(np.argmax(np.abs(normal)))
    if np.linalg.norm(normal) < 1e-12:
        raise GeometryError("Cannot triangulate a degenerate polygon.")
    p = np.delete(points, axis, axis=1)
    area = sum(p[i, 0] * p[(i + 1) % len(p), 1]
               - p[(i + 1) % len(p), 0] * p[i, 1] for i in range(len(p)))
    if abs(float(area)) < 1e-12:
        raise GeometryError("Cannot triangulate a zero-area polygon.")
    orient, remaining, triangles = (1.0 if area > 0 else -1.0), list(range(len(face))), []
    eps, guard = 1e-12, len(face) * len(face)
    while len(remaining) > 3 and guard:
        guard -= 1
        found = False
        for pos, cur in enumerate(remaining):
            prev, nxt = remaining[pos - 1], remaining[(pos + 1) % len(remaining)]
            a, b, c = p[prev], p[cur], p[nxt]
            if orient * _cross2(a, b, c) <= eps:
                continue
            inside = False
            for candidate in remaining:
                if candidate in (prev, cur, nxt):
                    continue
                q = p[candidate]
                tests = (orient * _cross2(a, b, q),
                         orient * _cross2(b, c, q),
                         orient * _cross2(c, a, q))
                if min(tests) >= -eps:
                    inside = True
                    break
            if inside:
                continue
            triangles.append((face[prev], face[cur], face[nxt]))
            del remaining[pos]
            found = True
            break
        if not found:
            raise GeometryError("Polygon triangulation failed; check for self-intersection or non-planarity.")
    if len(remaining) != 3:
        raise GeometryError("Polygon triangulation did not converge.")
    triangles.append(tuple(face[i] for i in remaining))
    return triangles


@dataclass(slots=True)
class Mesh:
    """Shared-vertex polygon mesh; faces may be triangles, quads, or simple n-gons."""
    vertices: np.ndarray
    faces: Sequence[Sequence[int]]
    uvs: np.ndarray | None = None

    def __post_init__(self) -> None:
        v = np.asarray(self.vertices, dtype=np.float64)
        if v.ndim != 2 or v.shape[1] != 3 or len(v) < 3 or not np.isfinite(v).all():
            raise GeometryError("Vertices must be a finite (N, 3) array with N >= 3.")
        self.vertices = v.copy()
        normalized = []
        for raw in self.faces:
            face = []
            for value in raw:
                integer = int(value)
                if integer != value or integer < 0 or integer >= len(v):
                    raise GeometryError("Face indices must be valid integers.")
                face.append(integer)
            if len(face) < 3 or len(set(face)) < 3:
                raise GeometryError("Each face needs at least three distinct vertices.")
            normalized.append(tuple(face))
        if not normalized:
            raise GeometryError("A mesh must contain at least one face.")
        self.faces = tuple(normalized)
        if self.uvs is not None:
            uv = np.asarray(self.uvs, dtype=np.float64)
            if uv.shape != (len(v), 2) or not np.isfinite(uv).all():
                raise GeometryError("UVs must be a finite (N, 2) array.")
            self.uvs = uv.copy()

    @property
    def vertex_count(self) -> int:
        return len(self.vertices)

    @property
    def face_count(self) -> int:
        return len(self.faces)

    @property
    def edges(self) -> np.ndarray:
        unique = set()
        for face in self.faces:
            unique.update((min(a, b), max(a, b)) for a, b in zip(face, face[1:] + face[:1]))
        return np.asarray(sorted(unique), dtype=np.int64).reshape((-1, 2))

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        return self.vertices.min(axis=0), self.vertices.max(axis=0)

    def triangulated_faces(self) -> np.ndarray:
        tris = [tri for face in self.faces for tri in _triangulate(self.vertices, face)]
        return np.asarray(tris, dtype=np.int64).reshape((-1, 3))

    @property
    def surface_area(self) -> float:
        f = self.triangulated_faces()
        a, b, c = (self.vertices[f[:, i]] for i in range(3))
        return float(0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum())

    @classmethod
    def cube(cls, size: float | Sequence[float] = 1.0,
             center: Sequence[float] = (0, 0, 0)) -> "Mesh":
        dims = np.asarray(size, dtype=float)
        if dims.ndim == 0:
            dims = np.repeat(dims, 3)
        center = np.asarray(center, dtype=float)
        if dims.shape != (3,) or center.shape != (3,) or not np.isfinite(dims).all() \
                or not np.isfinite(center).all() or np.any(dims <= 0):
            raise GeometryError("Cube size must be positive and size/center must be finite 3D values.")
        lo, hi = center - dims / 2, center + dims / 2
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        v = [[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],
             [x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]]
        f = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
        return cls(np.asarray(v), f)
