"""Geometry representation conversion adapters."""
import numpy as np

from .curves import BezierCurve, CatmullRomSpline
from .errors import GeometryError
from .implicit import ImplicitField
from .mesh import Mesh
from .surfaces import ParametricSurface
from .volume import VoxelVolume


def curve_to_tube_mesh(curve, radius=0.05, samples=48, radial_segments=10):
    if not np.isfinite(radius) or radius <= 0 or samples < 2 or radial_segments < 3:
        raise GeometryError("Tube radius and segment counts are invalid.")
    path = curve.sample(samples)
    tangents = np.empty_like(path)
    tangents[0], tangents[-1] = path[1]-path[0], path[-1]-path[-2]
    if len(path) > 2:
        tangents[1:-1] = path[2:] - path[:-2]
    lengths = np.linalg.norm(tangents, axis=1)
    if np.any(lengths < 1e-12):
        raise GeometryError("Cannot sweep a tube over repeated curve samples.")
    tangents /= lengths[:,None]
    angles = np.linspace(0, 2*np.pi, radial_segments, endpoint=False)
    vertices = []
    for point, tangent in zip(path, tangents):
        ref = np.eye(3)[int(np.argmin(np.abs(tangent)))]
        normal = np.cross(tangent, ref)
        normal /= np.linalg.norm(normal)
        binormal = np.cross(tangent, normal)
        vertices.extend(point + radius*(np.cos(a)*normal + np.sin(a)*binormal) for a in angles)
    faces = []
    for i in range(samples-1):
        for j in range(radial_segments):
            j1 = (j+1) % radial_segments
            a,b = i*radial_segments+j, i*radial_segments+j1
            c,d = (i+1)*radial_segments+j1, (i+1)*radial_segments+j
            faces.append((a,b,c,d))
    start, end = len(vertices), len(vertices)+1
    vertices.extend((path[0], path[-1]))
    last = (samples-1)*radial_segments
    for j in range(radial_segments):
        j1 = (j+1)%radial_segments
        faces.extend(((start,j1,j),(end,last+j,last+j1)))
    return Mesh(np.asarray(vertices), faces)


def to_mesh(geometry, *, bounds=None, resolution=(48,48,48), level=None,
            u_segments=24, v_segments=12, tube_radius=None,
            curve_samples=48, radial_segments=10):
    if isinstance(geometry, Mesh):
        return geometry
    if isinstance(geometry, ParametricSurface):
        return geometry.tessellate(u_segments, v_segments)
    if isinstance(geometry, (BezierCurve, CatmullRomSpline)):
        if tube_radius is None:
            raise GeometryError("Curve conversion requires an explicit tube_radius.")
        return curve_to_tube_mesh(geometry, tube_radius, curve_samples, radial_segments)
    if isinstance(geometry, VoxelVolume):
        return geometry.to_mesh(0.0 if level is None else level)
    if isinstance(geometry, ImplicitField):
        if bounds is None:
            raise GeometryError("Implicit-field conversion requires xyz bounds.")
        return geometry.to_mesh(bounds, resolution, level)
    raise TypeError(f"Unsupported geometry type: {type(geometry).__name__}")
