"""Local, mask-aware sculpt brushes for polygon meshes."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .normals import compute_vertex_normals
from .topology import face_adjacency


def _face_normals(mesh: Mesh) -> np.ndarray:
    result = []
    for face in mesh.faces:
        points = mesh.vertices[np.asarray(face, dtype=int)]
        normal = np.sum(np.cross(points, np.roll(points, -1, axis=0)), axis=0)
        length = float(np.linalg.norm(normal))
        if length < 1e-12:
            raise GeometryError("Sculpting requires faces with stable normals.")
        result.append(normal / length)
    return np.asarray(result, dtype=float)


def _validate_orientation(source: Mesh, candidate: Mesh) -> None:
    before = _face_normals(source)
    after = _face_normals(candidate)
    if np.any(np.einsum("ij,ij->i", before, after) <= 1e-5):
        raise GeometryError("Sculpt brush would invert or collapse one or more faces.")


def sculpt_brush(
    mesh: Mesh,
    center,
    radius: float,
    *,
    brush: str = "draw",
    strength: float = 0.1,
    direction=None,
    iterations: int = 1,
    falloff: str = "smooth",
    vertex_mask=None,
    mask_attribute: str | None = None,
    preserve_boundary: bool = False,
) -> Mesh:
    """Apply one localized sculpt stroke without changing mesh connectivity.

    Supported brushes: draw, inflate, grab, smooth, flatten and pinch.
    A vertex mask uses 0 for fully affected and 1 for fully protected vertices.
    """
    if not isinstance(mesh, Mesh):
        raise TypeError("sculpt_brush expects a HallsForge Mesh.")
    origin = np.asarray(center, dtype=float)
    if origin.shape != (3,) or not np.isfinite(origin).all():
        raise GeometryError("Sculpt center must be a finite 3D point.")
    if not np.isfinite(radius) or radius <= 0:
        raise GeometryError("Sculpt radius must be positive and finite.")
    if brush not in ("draw", "inflate", "grab", "smooth", "flatten", "pinch"):
        raise GeometryError("Unsupported sculpt brush.")
    if not np.isfinite(strength):
        raise GeometryError("Sculpt strength must be finite.")
    if int(iterations) != iterations or not 1 <= iterations <= 100:
        raise GeometryError("Sculpt iterations must be an integer from 1 to 100.")
    if falloff not in ("smooth", "linear", "constant"):
        raise GeometryError("Falloff must be 'smooth', 'linear', or 'constant'.")
    if mask_attribute is not None and vertex_mask is not None:
        raise GeometryError("Use vertex_mask or mask_attribute, not both.")

    distances = np.linalg.norm(mesh.vertices - origin, axis=1)
    t = np.clip(distances / float(radius), 0.0, 1.0)
    if falloff == "smooth":
        weights = 1.0 - (3.0 * t**2 - 2.0 * t**3)
    elif falloff == "linear":
        weights = 1.0 - t
    else:
        weights = (distances <= radius).astype(float)

    if mask_attribute is not None:
        if mask_attribute not in mesh.vertex_attributes:
            raise GeometryError(f"Unknown vertex mask attribute {mask_attribute!r}.")
        mask = np.asarray(mesh.vertex_attributes[mask_attribute], dtype=float)
    elif vertex_mask is not None:
        mask = np.asarray(vertex_mask, dtype=float)
    else:
        mask = np.zeros(mesh.vertex_count, dtype=float)
    if mask.shape != (mesh.vertex_count,) or not np.isfinite(mask).all():
        raise GeometryError(f"Vertex mask must be a finite array with shape ({mesh.vertex_count},).")
    if np.any((mask < 0.0) | (mask > 1.0)):
        raise GeometryError("Vertex mask values must be in [0, 1].")
    weights *= 1.0 - mask

    if preserve_boundary:
        boundary = {
            vertex for edge, incident in face_adjacency(mesh).items()
            if len(incident) == 1 for vertex in edge
        }
        if boundary:
            weights[np.asarray(sorted(boundary), dtype=int)] = 0.0

    if not np.any(weights > 0.0):
        return Mesh(mesh.vertices, mesh.faces, mesh.uvs, mesh.corner_uvs,
                    mesh.vertex_attributes, mesh.face_attributes, mesh.corner_attributes)

    points = mesh.vertices.copy()
    normals = compute_vertex_normals(mesh)
    vector = None if direction is None else np.asarray(direction, dtype=float)
    if vector is not None and (vector.shape != (3,) or not np.isfinite(vector).all()):
        raise GeometryError("Brush direction must be a finite 3D vector.")

    if brush in ("draw", "inflate"):
        if brush == "inflate" and vector is None:
            displacement = normals
        else:
            stroke_direction = (
                np.sum(normals * weights[:, None], axis=0)
                if vector is None else vector
            )
            length = float(np.linalg.norm(stroke_direction))
            if length < 1e-12:
                raise GeometryError("Brush could not determine a stable stroke direction.")
            displacement = np.repeat(
                (stroke_direction / length)[None, :], mesh.vertex_count, axis=0
            )
        points += displacement * (float(strength) * weights)[:, None]
    elif brush == "grab":
        if vector is None or np.linalg.norm(vector) < 1e-15:
            raise GeometryError("The grab brush requires a non-zero direction offset.")
        points += vector[None, :] * (float(strength) * weights)[:, None]
    elif brush == "flatten":
        normal = normals.mean(axis=0) if vector is None else vector
        length = float(np.linalg.norm(normal))
        if length < 1e-12:
            raise GeometryError("Flatten brush requires a stable plane normal.")
        normal = normal / length
        signed = (points - origin) @ normal
        points -= (float(strength) * weights * signed)[:, None] * normal[None, :]
    elif brush == "pinch":
        toward = origin[None, :] - points
        tangent = toward - np.einsum("ij,ij->i", toward, normals)[:, None] * normals
        lengths = np.linalg.norm(tangent, axis=1)
        valid = lengths > 1e-12
        tangent[valid] /= lengths[valid, None]
        points += tangent * (float(strength) * weights)[:, None]
    else:
        adjacency = face_adjacency(mesh)
        neighbors = [set() for _ in range(mesh.vertex_count)]
        for a, b in adjacency:
            neighbors[a].add(b)
            neighbors[b].add(a)
        for _ in range(int(iterations)):
            updated = points.copy()
            for vertex, connected in enumerate(neighbors):
                if weights[vertex] <= 0.0 or not connected:
                    continue
                indices = np.fromiter(sorted(connected), dtype=int)
                average = points[indices].mean(axis=0)
                updated[vertex] = points[vertex] + float(strength) * weights[vertex] * (
                    average - points[vertex]
                )
            points = updated

    result = Mesh(points, mesh.faces, mesh.uvs, mesh.corner_uvs,
                  mesh.vertex_attributes, mesh.face_attributes, mesh.corner_attributes)
    _validate_orientation(mesh, result)
    return result


__all__ = ["sculpt_brush"]
