"""Spatially accelerated closest-surface transfer for mesh domains and UV seams."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh


class _SurfaceSampler:
    """Exact closest-triangle sampler with a centroid spatial-index broad phase.

    The centroid tree is only a conservative candidate filter. Every candidate
    triangle is tested with the exact point-to-triangle distance, so the result
    remains the true nearest surface point rather than the nearest centroid.
    """

    def __init__(self, source: Mesh):
        if not isinstance(source, Mesh):
            raise TypeError("Source must be a HallsForge Mesh.")
        self.triangles = source.triangulated_faces()
        self.source_vertices = source.vertices
        if len(self.triangles) == 0:
            raise GeometryError("Cannot transfer data from a mesh without triangles.")

        all_points = source.vertices[self.triangles]
        cross = np.cross(
            all_points[:, 1] - all_points[:, 0],
            all_points[:, 2] - all_points[:, 0],
        )
        valid = np.einsum("ij,ij->i", cross, cross) > 1e-30
        self.source_triangle_ids = np.flatnonzero(valid).astype(np.int64)
        if len(self.source_triangle_ids) == 0:
            raise GeometryError("Cannot transfer data from a mesh without non-degenerate triangles.")

        self.triangle_points = all_points[valid]
        centers = self.triangle_points.mean(axis=1)
        radii = np.linalg.norm(self.triangle_points - centers[:, None, :], axis=2).max(axis=1)
        self.max_radius = float(radii.max())
        if not np.isfinite(self.max_radius) or self.max_radius <= 0:
            raise GeometryError("Source surface has no stable triangle bounds.")

        try:
            from scipy.spatial import cKDTree
            self.tree = cKDTree(centers, compact_nodes=True, balanced_tree=True)
        except Exception as exc:
            raise GeometryError(f"Could not build the surface spatial index: {exc}") from exc

        extent = float(np.linalg.norm(np.ptp(source.vertices, axis=0)))
        self.padding = max(extent, 1.0) * 32.0 * np.finfo(float).eps

    def sample(self, points, max_distance=None, *, chunk_size=4096):
        query = np.asarray(points, dtype=float)
        if query.ndim != 2 or query.shape[1] != 3 or not np.isfinite(query).all():
            raise GeometryError("Transfer sample points must be a finite (N, 3) array.")
        if max_distance is not None and (
            not np.isfinite(max_distance) or max_distance < 0
        ):
            raise GeometryError("max_distance must be finite and non-negative.")
        if int(chunk_size) != chunk_size or chunk_size < 1:
            raise GeometryError("chunk_size must be a positive integer.")

        if len(query) == 0:
            return (
                np.empty(0, dtype=np.int64),
                np.empty((0, 3), dtype=np.int64),
                np.empty((0, 3), dtype=float),
            )

        try:
            import trimesh
            nearest_centroid_distance, nearest_centroid_id = self.tree.query(query, k=1)
            triangle_ids = np.empty(len(query), dtype=np.int64)
            closest_points = np.empty((len(query), 3), dtype=float)
            distances = np.empty(len(query), dtype=float)

            for start in range(0, len(query), int(chunk_size)):
                stop = min(start + int(chunk_size), len(query))
                # Any triangle that can beat the nearest-centroid triangle must
                # have its centroid within this conservative radius:
                # d(query, centroid) <= best_distance + triangle_radius.
                search_radii = (
                    nearest_centroid_distance[start:stop]
                    + self.max_radius
                    + self.padding
                )
                neighborhoods = self.tree.query_ball_point(
                    query[start:stop], search_radii
                )
                for local_index, neighborhood in enumerate(neighborhoods):
                    query_index = start + local_index
                    candidate_ids = np.asarray(sorted(neighborhood), dtype=np.int64)
                    if candidate_ids.size == 0:
                        candidate_ids = np.asarray(
                            [nearest_centroid_id[query_index]], dtype=np.int64
                        )

                    candidate_points = self.triangle_points[candidate_ids]
                    query_points = np.broadcast_to(
                        query[query_index], (len(candidate_ids), 3)
                    )
                    candidates_closest = trimesh.triangles.closest_point(
                        candidate_points, query_points
                    )
                    delta = candidates_closest - query_points
                    squared_distances = np.einsum("ij,ij->i", delta, delta)
                    best = int(np.argmin(squared_distances))
                    local_triangle_id = int(candidate_ids[best])
                    triangle_ids[query_index] = self.source_triangle_ids[local_triangle_id]
                    closest_points[query_index] = candidates_closest[best]
                    distances[query_index] = np.sqrt(max(float(squared_distances[best]), 0.0))
        except GeometryError:
            raise
        except Exception as exc:
            raise GeometryError(f"Nearest-surface lookup failed: {exc}") from exc

        if max_distance is not None and np.any(distances > max_distance):
            worst = float(np.max(distances))
            raise GeometryError(
                f"At least one target sample is {worst:g} units from the source surface."
            )

        tri_vertices = self.triangles[triangle_ids]
        # Barycentric coordinates of the exact closest points on each selected triangle.
        points = self.source_vertices[tri_vertices]
        a, b, c = points[:, 0], points[:, 1], points[:, 2]
        v0 = b - a
        v1 = c - a
        v2 = closest_points - a
        d00 = np.einsum("ij,ij->i", v0, v0)
        d01 = np.einsum("ij,ij->i", v0, v1)
        d11 = np.einsum("ij,ij->i", v1, v1)
        d20 = np.einsum("ij,ij->i", v2, v0)
        d21 = np.einsum("ij,ij->i", v2, v1)
        denominator = d00 * d11 - d01 * d01
        safe = np.abs(denominator) > 1e-30
        v = np.zeros(len(query), dtype=float)
        w = np.zeros(len(query), dtype=float)
        v[safe] = (d11[safe] * d20[safe] - d01[safe] * d21[safe]) / denominator[safe]
        w[safe] = (d00[safe] * d21[safe] - d01[safe] * d20[safe]) / denominator[safe]
        weights = np.column_stack((1.0 - v - w, v, w))
        weights = np.maximum(weights, 0.0)
        totals = weights.sum(axis=1)
        weights /= np.maximum(totals[:, None], 1e-15)
        return triangle_ids, tri_vertices, weights


def _sample_surface(source: Mesh, points, max_distance=None, *, chunk_size=4096):
    """Compatibility helper for exact closest-surface transfer with bounded batches."""
    return _SurfaceSampler(source).sample(
        points, max_distance, chunk_size=chunk_size
    )


def _interpolate(values, indices, weights):
    data = np.asarray(values)
    samples = data[indices]
    if data.dtype.kind in "biuUS":
        return samples[np.arange(len(samples)), np.argmax(weights, axis=1)]
    return np.einsum("ni,ni...->n...", weights, samples)


def transfer_mesh_attributes(source: Mesh, target: Mesh, *, max_distance=None,
                              include_uvs=True, include_vertex_attributes=True,
                              include_face_attributes=True,
                              include_corner_attributes=True,
                              preserve_target_attributes=False):
    """Transfer source vertex/face/corner domains and UVs onto target topology.

    Vertex values use barycentric interpolation from the exact closest source
    triangle. Face-domain values use the closest source triangle at each target
    face centroid. Corner data is sampled independently at each target loop, so
    UV discontinuities remain attached to their respective source face corners.
    Categorical arrays select the strongest barycentric contributor. A shared
    spatial index is reused for all three target domains in this transfer.
    """
    if not isinstance(source, Mesh) or not isinstance(target, Mesh):
        raise TypeError("transfer_mesh_attributes expects source and target Mesh instances.")

    need_vertex_uvs = include_uvs and source.uvs is not None
    need_vertex_attributes = include_vertex_attributes and bool(source.vertex_attributes)
    need_face_attributes = include_face_attributes and bool(source.face_attributes)
    need_corner_uvs = include_uvs and source.corner_uvs is not None
    need_corner_attributes = include_corner_attributes and bool(source.corner_attributes)

    vertex_uvs = None
    corner_uvs = None
    vertex_attributes = {}
    face_attributes = {}
    corner_attributes = {}

    # Geometry-only meshes are common during procedural construction and beveling.
    # Avoid building a spatial index when there is no data to transfer.
    if any((
        need_vertex_uvs,
        need_vertex_attributes,
        need_face_attributes,
        need_corner_uvs,
        need_corner_attributes,
    )):
        sampler = _SurfaceSampler(source)

        if need_vertex_uvs or need_vertex_attributes:
            _, vertex_indices, vertex_weights = sampler.sample(
                target.vertices, max_distance
            )
            if need_vertex_uvs:
                vertex_uvs = _interpolate(source.uvs, vertex_indices, vertex_weights)
            if need_vertex_attributes:
                vertex_attributes = {
                    name: _interpolate(values, vertex_indices, vertex_weights)
                    for name, values in source.vertex_attributes.items()
                }

        if need_face_attributes:
            source_face_ids = np.repeat(
                np.arange(source.face_count),
                [len(face) - 2 for face in source.faces],
            )
            centers = np.asarray([
                np.mean(target.vertices[np.asarray(face)], axis=0)
                for face in target.faces
            ], dtype=float).reshape((-1, 3))
            face_tri_ids, _, _ = sampler.sample(centers, max_distance)
            parent_faces = source_face_ids[face_tri_ids]
            face_attributes = {
                name: np.asarray(values)[parent_faces]
                for name, values in source.face_attributes.items()
            }

        if need_corner_uvs or need_corner_attributes:
            target_corner_points = (
                np.vstack([
                    target.vertices[np.asarray(face)] for face in target.faces
                ])
                if target.corner_count
                else np.empty((0, 3), dtype=float)
            )
            corner_tri_ids, _, corner_weights = sampler.sample(
                target_corner_points, max_distance
            )
            source_loop_triangles = source.triangulated_corner_indices()
            corner_ids = source_loop_triangles[corner_tri_ids]
            if need_corner_uvs:
                corner_uvs = _interpolate(
                    source.corner_uvs, corner_ids, corner_weights
                )
            if need_corner_attributes:
                corner_attributes = {
                    name: _interpolate(values, corner_ids, corner_weights)
                    for name, values in source.corner_attributes.items()
                }

    if preserve_target_attributes:
        vertex_attributes = {**target.vertex_attributes, **vertex_attributes}
        face_attributes = {**target.face_attributes, **face_attributes}
        corner_attributes = {**target.corner_attributes, **corner_attributes}
        if vertex_uvs is None:
            vertex_uvs = target.uvs
        if corner_uvs is None:
            corner_uvs = target.corner_uvs

    return Mesh(
        target.vertices, target.faces, vertex_uvs, corner_uvs,
        vertex_attributes, face_attributes, corner_attributes,
    )
