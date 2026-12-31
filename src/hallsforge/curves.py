"""Bézier and Catmull-Rom curves."""
from dataclasses import dataclass

import numpy as np

from .errors import GeometryError


def _points(value):
    p = np.asarray(value, dtype=float)
    if p.ndim != 2 or p.shape[1] != 3 or len(p) < 2 or not np.isfinite(p).all():
        raise GeometryError("Curve control points must be a finite (N, 3) array, N >= 2.")
    return p.copy()


@dataclass(slots=True)
class BezierCurve:
    control_points: np.ndarray

    def __post_init__(self):
        self.control_points = _points(self.control_points)

    def evaluate(self, t: float) -> np.ndarray:
        if not 0 <= t <= 1:
            raise GeometryError("Curve parameter must be in [0, 1].")
        work = self.control_points.copy()
        while len(work) > 1:
            work = (1 - t) * work[:-1] + t * work[1:]
        return work[0]

    def sample(self, count: int = 32) -> np.ndarray:
        if count < 2:
            raise GeometryError("Curve sampling needs at least two points.")
        return np.asarray([self.evaluate(float(t)) for t in np.linspace(0, 1, count)])


@dataclass(slots=True)
class CatmullRomSpline:
    control_points: np.ndarray

    def __post_init__(self):
        self.control_points = _points(self.control_points)

    def evaluate(self, t: float) -> np.ndarray:
        if not 0 <= t <= 1:
            raise GeometryError("Spline parameter must be in [0, 1].")
        p, n = self.control_points, len(self.control_points) - 1
        scaled = min(t * n, float(n))
        i = min(int(np.floor(scaled)), n - 1)
        u = scaled - i
        p0, p1 = p[max(i-1, 0)], p[i]
        p2, p3 = p[i+1], p[min(i+2, len(p)-1)]
        u2, u3 = u*u, u*u*u
        return 0.5 * (2*p1 + (-p0+p2)*u + (2*p0-5*p1+4*p2-p3)*u2
                      + (-p0+3*p1-3*p2+p3)*u3)

    def sample(self, count: int = 32) -> np.ndarray:
        if count < 2:
            raise GeometryError("Spline sampling needs at least two points.")
        return np.asarray([self.evaluate(float(t)) for t in np.linspace(0, 1, count)])
