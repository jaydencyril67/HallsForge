"""Geometric normals and UV-derived tangent frames for polygon meshes."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency


def _face_area_vectors(mesh: Mesh):
    """Return unnormalised, winding-aware area vectors for polygon faces."""
    return np.asarray([
        np.sum(
            np.cross(
                mesh.vertices[np.asarray(face)],
                np.roll(mesh.vertices[np.asarray(face)], -1, axis=0),
            ),
            axis=0,
        )
        for face in mesh.faces
    ], dtype=float)


def compute_face_normals(mesh: Mesh):
    """Return one normalized, winding-aware normal for each polygon face."""
    areas = _face_area_vectors(mesh)
    lengths = np.linalg.norm(areas, axis=1)
    invalid = np.flatnonzero(lengths < 1e-12)
    if len(invalid):
        raise GeometryError(
            f"Face {int(invalid[0])} is degenerate and has no stable normal."
        )
    return areas / lengths[:, None]


def compute_vertex_normals(mesh: Mesh):
    """Return area-weighted smooth normals, one per geometric vertex."""
    areas = _face_area_vectors(mesh)
    loop_vertices = np.fromiter(
        (vertex for face in mesh.faces for vertex in face),
        dtype=np.int64,
        count=mesh.corner_count,
    )
    loop_areas = np.repeat(
        areas, np.fromiter((len(face) for face in mesh.faces),
                           dtype=np.int64, count=mesh.face_count),
        axis=0,
    )
    accum = np.column_stack([
        np.bincount(
            loop_vertices, weights=loop_areas[:, axis],
            minlength=mesh.vertex_count,
        )
        for axis in range(3)
    ])
    lengths = np.linalg.norm(accum, axis=1)
    if np.any(lengths < 1e-12):
        raise GeometryError("At least one vertex has no stable accumulated normal.")
    return accum / lengths[:, None]


def compute_corner_normals(mesh: Mesh, *, sharp_edges=None, split_angle_degrees=60.0):
    """Return per-corner normals, splitting smoothing across sharp edges/angles.

    Each vertex's smoothing fans are connected once, then their shared
    area-weighted normals are assigned to all corners in the fan. This avoids
    repeating an identical graph traversal for every face corner.
    """
    if not np.isfinite(split_angle_degrees) or not 0 <= split_angle_degrees <= 180:
        raise GeometryError("Normal split angle must be in [0, 180] degrees.")
    face_areas = _face_area_vectors(mesh)
    face_lengths = np.linalg.norm(face_areas, axis=1)
    invalid = np.flatnonzero(face_lengths < 1e-12)
    if len(invalid):
        raise GeometryError(
            f"Face {int(invalid[0])} is degenerate and has no stable normal."
        )
    face_normals = face_areas / face_lengths[:, None]
    adjacency = face_adjacency(mesh)
    sharp = set() if sharp_edges is None else {
        tuple(sorted(map(int, edge))) for edge in sharp_edges
    }
    for edge in sharp:
        if edge not in adjacency:
            raise GeometryError(f"Sharp edge {edge} is not part of the mesh.")

    threshold = float(np.cos(np.deg2rad(split_angle_degrees)))
    incident_faces = [[] for _ in range(mesh.vertex_count)]
    incident_edges = [[] for _ in range(mesh.vertex_count)]
    offsets = np.cumsum(
        [0] + [len(face) for face in mesh.faces[:-1]], dtype=np.int64
    )
    for face_index, face in enumerate(mesh.faces):
        for vertex in face:
            incident_faces[vertex].append(face_index)

    for edge, incident in adjacency.items():
        incident_edges[edge[0]].append((edge, incident))
        incident_edges[edge[1]].append((edge, incident))

    result = np.zeros((mesh.corner_count, 3), dtype=float)
    for vertex, candidates in enumerate(incident_faces):
        if not candidates:
            continue
        graph = {face_index: set() for face_index in candidates}
        for edge, incident in incident_edges[vertex]:
            if edge in sharp or len(incident) < 2:
                continue
            for index, left in enumerate(incident[:-1]):
                for right in incident[index + 1:]:
                    if float(np.dot(face_normals[left], face_normals[right])) >= threshold - 1e-10:
                        graph[left].add(right)
                        graph[right].add(left)

        unseen = set(candidates)
        while unseen:
            seed = min(unseen)
            unseen.remove(seed)
            stack = [seed]
            component = []
            while stack:
                current = stack.pop()
                component.append(current)
                for neighbor in graph[current]:
                    if neighbor in unseen:
                        unseen.remove(neighbor)
                        stack.append(neighbor)
            weighted = face_areas[np.asarray(component, dtype=np.int64)].sum(axis=0)
            length = float(np.linalg.norm(weighted))
            if length < 1e-12:
                raise GeometryError("Could not compute a stable corner normal.")
            normal = weighted / length
            for face_index in component:
                start = int(offsets[face_index])
                for local_index, corner_vertex in enumerate(mesh.faces[face_index]):
                    if corner_vertex == vertex:
                        result[start + local_index] = normal
    return result


def compute_tangents(mesh: Mesh, normals=None):
    """Return per-corner tangent vectors as (x, y, z, handedness).

    UV seams remain split by geometric-vertex/UV pairs. Triangle derivatives
    and seam-group accumulation are vectorized to avoid Python work per corner.
    Degenerate UV triangles use a stable perpendicular fallback frame.
    """
    if mesh.corner_uvs is None and mesh.uvs is None:
        raise GeometryError("Tangent generation requires vertex or corner UV coordinates.")
    corner_normals = (
        compute_corner_normals(mesh, split_angle_degrees=180.0)
        if normals is None else np.asarray(normals, dtype=float)
    )
    if corner_normals.shape == (mesh.vertex_count, 3):
        corner_normals = corner_normals[
            np.fromiter(
                (vertex for face in mesh.faces for vertex in face),
                dtype=np.int64,
                count=mesh.corner_count,
            )
        ]
    if (
        corner_normals.shape != (mesh.corner_count, 3)
        or not np.isfinite(corner_normals).all()
    ):
        raise GeometryError(
            f"Normals must have shape ({mesh.corner_count}, 3) "
            f"or ({mesh.vertex_count}, 3)."
        )

    corner_uv = (
        mesh.corner_uvs
        if mesh.corner_uvs is not None
        else np.vstack([mesh.uvs[np.asarray(face)] for face in mesh.faces])
    )
    corner_vertices = np.fromiter(
        (vertex for face in mesh.faces for vertex in face),
        dtype=np.int64,
        count=mesh.corner_count,
    )
    triangles = mesh.triangulated_faces()
    loop_triangles = mesh.triangulated_corner_indices()

    # Compute the tangent frame for every UV triangle in one NumPy pass.
    triangle_positions = mesh.vertices[triangles]
    triangle_uvs = corner_uv[loop_triangles]
    edge1 = triangle_positions[:, 1] - triangle_positions[:, 0]
    edge2 = triangle_positions[:, 2] - triangle_positions[:, 0]
    delta1 = triangle_uvs[:, 1] - triangle_uvs[:, 0]
    delta2 = triangle_uvs[:, 2] - triangle_uvs[:, 0]
    determinants = (
        delta1[:, 0] * delta2[:, 1] - delta1[:, 1] * delta2[:, 0]
    )
    valid = np.abs(determinants) >= 1e-12

    triangle_tangents = np.zeros((len(triangles), 3), dtype=float)
    triangle_bitangents = np.zeros((len(triangles), 3), dtype=float)
    if np.any(valid):
        reciprocal = 1.0 / determinants[valid]
        triangle_tangents[valid] = (
            edge1[valid] * delta2[valid, 1, None]
            - edge2[valid] * delta1[valid, 1, None]
        ) * reciprocal[:, None]
        triangle_bitangents[valid] = (
            edge2[valid] * delta1[valid, 0, None]
            - edge1[valid] * delta2[valid, 0, None]
        ) * reciprocal[:, None]

    # A corner belongs to a group only when both its geometric vertex and
    # rounded UV coordinate match. This preserves tangent discontinuities at
    # seams without duplicating shared positions in the source mesh.
    group_keys = np.column_stack((
        corner_vertices,
        np.round(corner_uv, 9),
    ))
    _, group_ids = np.unique(group_keys, axis=0, return_inverse=True)
    group_count = int(group_ids.max()) + 1

    valid_loop_ids = loop_triangles[valid].reshape(-1)
    valid_group_ids = group_ids[valid_loop_ids]
    tangent_contributions = np.repeat(triangle_tangents[valid], 3, axis=0)
    bitangent_contributions = np.repeat(triangle_bitangents[valid], 3, axis=0)

    tangent_sums = np.column_stack([
        np.bincount(
            valid_group_ids,
            weights=tangent_contributions[:, axis],
            minlength=group_count,
        )
        for axis in range(3)
    ])
    bitangent_sums = np.column_stack([
        np.bincount(
            valid_group_ids,
            weights=bitangent_contributions[:, axis],
            minlength=group_count,
        )
        for axis in range(3)
    ])

    # Keep degenerate-UV fallback arithmetic in floating point even when
    # NumPy returns an integer accumulator for an empty weighted reduction.
    output_tangents = np.asarray(tangent_sums[group_ids], dtype=float).copy()
    output_bitangents = np.asarray(bitangent_sums[group_ids], dtype=float)
    output_tangents -= corner_normals * np.einsum(
        "ij,ij->i", corner_normals, output_tangents
    )[:, None]

    lengths = np.linalg.norm(output_tangents, axis=1)
    unstable = lengths < 1e-12
    if np.any(unstable):
        # Choose the least-parallel basis axis to construct a stable tangent.
        reference = np.eye(3)[
            np.argmin(np.abs(corner_normals[unstable]), axis=1)
        ]
        fallback = np.cross(reference, corner_normals[unstable])
        fallback -= corner_normals[unstable] * np.einsum(
            "ij,ij->i", corner_normals[unstable], fallback
        )[:, None]
        output_tangents[unstable] = fallback
        lengths[unstable] = np.linalg.norm(fallback, axis=1)

    if np.any(lengths < 1e-12) or not np.isfinite(lengths).all():
        raise GeometryError("Could not construct a stable tangent frame.")
    output_tangents /= lengths[:, None]

    orientation = np.einsum(
        "ij,ij->i", np.cross(corner_normals, output_tangents),
        output_bitangents,
    )
    handedness = np.where(orientation >= 0.0, 1.0, -1.0)
    return np.column_stack((output_tangents, handedness))
