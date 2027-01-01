"""Surface projection and topology-preserving retopology relaxation tools."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency
from .transfer import _SurfaceSampler


def _face_normals(mesh: Mesh) -> np.ndarray:
    normals = []
    for face in mesh.faces:
        points = mesh.vertices[np.asarray(face, dtype=int)]
        vector = np.sum(np.cross(points, np.roll(points, -1, axis=0)), axis=0)
        length = float(np.linalg.norm(vector))
        if length < 1e-12:
            raise GeometryError("Retopology requires non-degenerate target faces.")
        normals.append(vector / length)
    return np.asarray(normals, dtype=float)


def _closest_point_batch(point: np.ndarray, triangles: np.ndarray):
    """Return closest points, normals and squared distances for one query point."""
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    ab, ac, ap = b - a, c - a, point[None, :] - a
    d1 = np.einsum("ij,ij->i", ab, ap)
    d2 = np.einsum("ij,ij->i", ac, ap)
    closest = np.empty_like(a)
    assigned = np.zeros(len(a), dtype=bool)

    def assign(mask, values):
        mask = mask & ~assigned
        closest[mask] = values[mask]
        assigned[mask] = True

    assign((d1 <= 0.0) & (d2 <= 0.0), a)

    bp = point[None, :] - b
    d3 = np.einsum("ij,ij->i", ab, bp)
    d4 = np.einsum("ij,ij->i", ac, bp)
    assign((d3 >= 0.0) & (d4 <= d3), b)

    vc = d1 * d4 - d3 * d2
    mask = (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    v = np.divide(d1, d1 - d3, out=np.zeros_like(d1), where=np.abs(d1 - d3) > 1e-15)
    assign(mask, a + v[:, None] * ab)

    cp = point[None, :] - c
    d5 = np.einsum("ij,ij->i", ab, cp)
    d6 = np.einsum("ij,ij->i", ac, cp)
    assign((d6 >= 0.0) & (d5 <= d6), c)

    vb = d5 * d2 - d1 * d6
    mask = (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    w = np.divide(d2, d2 - d6, out=np.zeros_like(d2), where=np.abs(d2 - d6) > 1e-15)
    assign(mask, a + w[:, None] * ac)

    va = d3 * d6 - d5 * d4
    mask = ((va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0))
    denominator = (d4 - d3) + (d5 - d6)
    w = np.divide(d4 - d3, denominator, out=np.zeros_like(denominator),
                  where=np.abs(denominator) > 1e-15)
    assign(mask, b + w[:, None] * (c - b))

    mask = ~assigned
    denominator = va + vb + vc
    v = np.divide(vb, denominator, out=np.zeros_like(vb), where=np.abs(denominator) > 1e-15)
    w = np.divide(vc, denominator, out=np.zeros_like(vc), where=np.abs(denominator) > 1e-15)
    assign(mask, a + ab * v[:, None] + ac * w[:, None])

    delta = closest - point[None, :]
    distances = np.einsum("ij,ij->i", delta, delta)
    cross = np.cross(ab, ac)
    lengths = np.linalg.norm(cross, axis=1)
    normals = cross / np.maximum(lengths[:, None], 1e-15)
    index = int(np.argmin(distances))
    return closest[index], normals[index], float(distances[index])


def _project_points(points: np.ndarray, reference: Mesh, *, sampler=None):
    """Project points with HallsForge's exact, spatially accelerated surface sampler.

    The sampler's spatial tree is reusable across a complete relaxation pass, so
    each iteration does not rebuild the reference-surface index.
    """
    query = np.asarray(points, dtype=float)
    active_sampler = _SurfaceSampler(reference) if sampler is None else sampler
    _, triangle_vertices, weights = active_sampler.sample(query)
    triangles = active_sampler.source_vertices[triangle_vertices]
    projected = np.einsum("ni,nij->nj", weights, triangles)
    cross = np.cross(
        triangles[:, 1] - triangles[:, 0],
        triangles[:, 2] - triangles[:, 0],
    )
    lengths = np.linalg.norm(cross, axis=1)
    normals = cross / np.maximum(lengths[:, None], 1e-15)
    distances = np.linalg.norm(projected - query, axis=1)
    return projected, normals, distances


def project_to_surface(
    mesh: Mesh,
    reference: Mesh,
    *,
    max_distance: float | None = None,
) -> Mesh:
    """Project a retopology mesh's vertices onto the nearest reference triangles.

    Connectivity, UV seams, face data and custom attributes belong to the input
    retopology mesh and are preserved unchanged.
    """
    if not isinstance(mesh, Mesh) or not isinstance(reference, Mesh):
        raise TypeError("project_to_surface expects two HallsForge Mesh objects.")
    if max_distance is not None and (not np.isfinite(max_distance) or max_distance <= 0):
        raise GeometryError("max_distance must be positive and finite when supplied.")
    sampler = _SurfaceSampler(reference)
    points, _, distances = _project_points(mesh.vertices, reference, sampler=sampler)
    if max_distance is not None and np.any(distances > max_distance):
        worst = float(distances.max())
        raise GeometryError(
            f"Surface projection exceeded max_distance ({worst:.6g} > {max_distance:.6g})."
        )
    return Mesh(points, mesh.faces, mesh.uvs, mesh.corner_uvs,
                mesh.vertex_attributes, mesh.face_attributes, mesh.corner_attributes)


def retopo_relax(
    mesh: Mesh,
    reference: Mesh,
    *,
    iterations: int = 5,
    strength: float = 0.35,
    preserve_boundary: bool = True,
    max_projection_distance: float | None = None,
) -> Mesh:
    """Even retopology vertex spacing tangentially, reprojecting after each pass.

    This relaxes a user-supplied target topology; it does not generate a new
    quad layout or replace a dedicated automatic quad-remesher.
    """
    if not isinstance(mesh, Mesh) or not isinstance(reference, Mesh):
        raise TypeError("retopo_relax expects two HallsForge Mesh objects.")
    if int(iterations) != iterations or not 1 <= iterations <= 100:
        raise GeometryError("iterations must be an integer from 1 to 100.")
    if not np.isfinite(strength) or not 0.0 < strength <= 1.0:
        raise GeometryError("strength must be in (0, 1].")
    if max_projection_distance is not None and (
        not np.isfinite(max_projection_distance) or max_projection_distance <= 0
    ):
        raise GeometryError("max_projection_distance must be positive and finite.")

    adjacency = face_adjacency(mesh)
    if any(len(incident) > 2 for incident in adjacency.values()):
        raise GeometryError("Retopology relaxation requires manifold target edges.")
    neighbors = [set() for _ in range(mesh.vertex_count)]
    boundary = set()
    for (a, b), incident in adjacency.items():
        neighbors[a].add(b)
        neighbors[b].add(a)
        if len(incident) == 1:
            boundary.update((a, b))
    locked = set(boundary) if preserve_boundary else set()

    sampler = _SurfaceSampler(reference)
    current_points, _, initial_distances = _project_points(
        mesh.vertices, reference, sampler=sampler
    )
    if (max_projection_distance is not None
            and np.any(initial_distances > max_projection_distance)):
        worst = float(initial_distances.max())
        raise GeometryError(
            f"Surface projection exceeded max_distance ({worst:.6g} > {max_projection_distance:.6g})."
        )
    current = Mesh(current_points, mesh.faces, mesh.uvs, mesh.corner_uvs,
                   mesh.vertex_attributes, mesh.face_attributes, mesh.corner_attributes)
    locked_positions = current.vertices.copy()
    for _ in range(int(iterations)):
        _, normals, _ = _project_points(current.vertices, reference, sampler=sampler)
        proposed = current.vertices.copy()
        for vertex, connected in enumerate(neighbors):
            if vertex in locked or not connected:
                continue
            indices = np.fromiter(sorted(connected), dtype=int)
            delta = current.vertices[indices].mean(axis=0) - current.vertices[vertex]
            tangent = delta - np.dot(delta, normals[vertex]) * normals[vertex]
            proposed[vertex] += float(strength) * tangent
        if locked:
            ids = np.asarray(sorted(locked), dtype=int)
            proposed[ids] = locked_positions[ids]
        candidate_points, _, distances = _project_points(proposed, reference, sampler=sampler)
        if max_projection_distance is not None and np.any(distances > max_projection_distance):
            raise GeometryError("Retopology relaxation exceeded max_projection_distance.")
        if locked:
            candidate_points[ids] = locked_positions[ids]
        candidate = Mesh(candidate_points, current.faces, current.uvs, current.corner_uvs,
                         current.vertex_attributes, current.face_attributes,
                         current.corner_attributes)
        before_normals = _face_normals(current)
        after_normals = _face_normals(candidate)
        alignment = np.einsum("ij,ij->i", before_normals, after_normals)
        if np.any(alignment <= 1e-5):
            # A smaller tangential step is safer around tight curvature and poles.
            accepted = False
            amount = float(strength) * 0.5
            for _attempt in range(5):
                retry = current.vertices.copy()
                for vertex, connected in enumerate(neighbors):
                    if vertex in locked or not connected:
                        continue
                    indices = np.fromiter(sorted(connected), dtype=int)
                    delta = current.vertices[indices].mean(axis=0) - current.vertices[vertex]
                    tangent = delta - np.dot(delta, normals[vertex]) * normals[vertex]
                    retry[vertex] += amount * tangent
                if locked:
                    retry[ids] = locked_positions[ids]
                retry, _, _ = _project_points(retry, reference, sampler=sampler)
                if locked:
                    retry[ids] = locked_positions[ids]
                test = Mesh(retry, current.faces)
                test_normals = _face_normals(test)
                if np.all(np.einsum("ij,ij->i", before_normals, test_normals) > 1e-5):
                    candidate = Mesh(retry, current.faces, current.uvs, current.corner_uvs,
                                     current.vertex_attributes, current.face_attributes,
                                     current.corner_attributes)
                    accepted = True
                    break
                amount *= 0.5
            if not accepted:
                continue
        current = candidate
    return current


__all__ = ["project_to_surface", "retopo_relax"]
