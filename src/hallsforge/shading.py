"""Geometry-aware neutral-clay shading for map-free GLB inspection."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from .errors import GeometryError
from .normals import compute_corner_normals, compute_face_normals, compute_vertex_normals


_STUDIO_KEY_LIGHT = np.asarray((-0.45, -0.55, 0.72), dtype=float)
_STUDIO_KEY_LIGHT /= np.linalg.norm(_STUDIO_KEY_LIGHT)
_STUDIO_FILL_LIGHT = np.asarray((0.58, -0.18, 0.79), dtype=float)
_STUDIO_FILL_LIGHT /= np.linalg.norm(_STUDIO_FILL_LIGHT)
_STUDIO_RIM_LIGHT = np.asarray((0.18, 0.88, 0.44), dtype=float)
_STUDIO_RIM_LIGHT /= np.linalg.norm(_STUDIO_RIM_LIGHT)


def _transform_points(points, transform):
    matrix = np.asarray(transform, dtype=float)
    return points @ matrix[:3, :3].T + matrix[:3, 3]


def _surface_samples(mesh, transform):
    vertices = _transform_points(mesh.vertices, transform)
    face_centres = np.asarray([
        mesh.vertices[np.asarray(face, dtype=np.int64)].mean(axis=0)
        for face in mesh.faces
    ], dtype=float)
    edges = mesh.edges
    edge_midpoints = (
        mesh.vertices[edges].mean(axis=1)
        if len(edges) else np.empty((0, 3), dtype=float)
    )
    samples = np.vstack((
        vertices,
        _transform_points(face_centres, transform),
        _transform_points(edge_midpoints, transform),
    ))
    return vertices, samples


def scene_ambient_occlusion(instances):
    """Estimate soft contact occlusion between separate scene components.

    Samples from vertices, edge midpoints and face centres make the result
    stable for both coarse box parts and denser curved components. Each target
    component is queried only against the other components, so its own surface
    tessellation cannot accidentally darken the whole object.
    """
    records = []
    for node, transform in instances:
        if node.mesh is None:
            continue
        vertices, samples = _surface_samples(node.mesh, transform)
        records.append((node, node.mesh, vertices, samples))

    if len(records) < 2:
        return {}

    all_samples = np.vstack([record[3] for record in records])
    strength = 0.34
    result = {}

    for index, (node, _mesh, world_vertices, _) in enumerate(records):
        other_samples = [
            record[3] for other_index, record in enumerate(records)
            if other_index != index and len(record[3])
        ]
        if not other_samples:
            continue
        # Size contact falloff to the target component. Small hinges or
        # fasteners beside a large assembly retain fine-scale contact shading.
        component_extent = float(np.linalg.norm(np.ptp(world_vertices, axis=0)))
        radius = max(component_extent * 0.075, 1e-6)
        decay = max(radius * 0.48, 1e-6)
        tree = cKDTree(np.vstack(other_samples))
        distances, _ = tree.query(world_vertices, k=1)
        occlusion = 1.0 - strength * np.exp(-distances / decay)
        occlusion = np.clip(occlusion, 0.66, 1.0)
        # Contact shading belongs to a placement, not the shared mesh
        # datablock. Export can still share the final geometry when the
        # resulting vertex-colour stream is exactly identical.
        result[id(node)] = occlusion

    return result


def _crease_masks(mesh):
    """Return vertex-level convex-ridge and concave-cavity emphasis masks."""
    face_normals = compute_face_normals(mesh)
    edge_uses = {}
    for face_index, face in enumerate(mesh.faces):
        for a, b in zip(face, face[1:] + face[:1]):
            edge_uses.setdefault((min(a, b), max(a, b)), []).append(
                (face_index, a, b)
            )

    ridge = np.zeros(mesh.vertex_count, dtype=float)
    cavity = np.zeros(mesh.vertex_count, dtype=float)

    closed = bool(edge_uses) and all(len(uses) == 2 for uses in edge_uses.values())
    orientation = 1.0
    if closed:
        triangles = mesh.triangulated_faces()
        points = mesh.vertices[triangles]
        signed_volume = float(np.einsum(
            "ij,ij->i", points[:, 0],
            np.cross(points[:, 1], points[:, 2]),
        ).sum() / 6.0)
        if signed_volume < 0.0:
            orientation = -1.0

    for uses in edge_uses.values():
        if len(uses) != 2:
            continue
        first, second = uses
        face_a, a, b = first
        face_b, c, d = second
        # Consistent manifold winding traverses a shared edge in opposite directions.
        if a != d or b != c:
            continue
        edge_direction = mesh.vertices[b] - mesh.vertices[a]
        edge_length = float(np.linalg.norm(edge_direction))
        if edge_length < 1e-12:
            continue
        edge_direction /= edge_length

        dot = float(np.clip(np.dot(face_normals[face_a], face_normals[face_b]), -1.0, 1.0))
        angle = float(np.arccos(dot))
        amount = float(np.clip(
            (angle - np.deg2rad(7.0)) / np.deg2rad(65.0), 0.0, 1.0
        ))
        if amount <= 0.0:
            continue

        signed_turn = float(np.dot(
            np.cross(face_normals[face_a], face_normals[face_b]),
            edge_direction,
        )) * orientation
        target = ridge if signed_turn >= 0.0 else cavity
        target[[a, b]] = np.maximum(target[[a, b]], amount)

    return ridge, cavity


def compute_clay_colors(
    mesh,
    triangles,
    corner_ids,
    base_color,
    *,
    world_transform=None,
    ambient_occlusion=None,
    per_corner=True,
):
    """Build per-corner or per-vertex grey values with geometric depth.

    The result is standard glTF COLOR_0 data. It contains no image texture,
    normal map, metallic/roughness map or exported PBR material.
    """
    triangles = np.asarray(triangles, dtype=np.int64)
    corner_ids = np.asarray(corner_ids, dtype=np.int64)
    base = np.asarray(base_color, dtype=float)
    if base.shape != (4,) or not np.isfinite(base).all():
        raise GeometryError("Clay base colour must be a finite RGBA value.")

    if per_corner:
        sample_normals = compute_corner_normals(mesh)[corner_ids].reshape((-1, 3))
        sample_indices = triangles.reshape(-1)
    else:
        sample_normals = compute_vertex_normals(mesh)
        sample_indices = np.arange(mesh.vertex_count, dtype=np.int64)

    transform = np.eye(4, dtype=float) if world_transform is None else np.asarray(
        world_transform, dtype=float
    )
    if transform.shape != (4, 4) or not np.isfinite(transform).all():
        raise GeometryError("Clay shading transform must be a finite 4x4 matrix.")
    try:
        normal_matrix = np.linalg.inv(transform[:3, :3])
    except np.linalg.LinAlgError as exc:
        raise GeometryError("Clay shading cannot use a singular transform.") from exc

    world_normals = sample_normals @ normal_matrix
    normal_lengths = np.linalg.norm(world_normals, axis=1)
    if np.any(normal_lengths < 1e-12):
        raise GeometryError("Clay shading encountered a zero-length transformed normal.")
    world_normals /= normal_lengths[:, None]

    key = np.clip(world_normals @ _STUDIO_KEY_LIGHT, 0.0, 1.0)
    fill = np.clip(world_normals @ _STUDIO_FILL_LIGHT, 0.0, 1.0)
    rim = np.clip(world_normals @ _STUDIO_RIM_LIGHT, 0.0, 1.0)
    upward_fill = np.clip(world_normals[:, 2], 0.0, 1.0)
    ridge, cavity = _crease_masks(mesh)
    # Balanced key/fill/rim response separates planes while preserving a
    # readable dark side. Existing ridge and cavity masks keep bevels and
    # recesses legible without new texture or material payloads.
    shade = (
        0.38
        + 0.48 * key
        + 0.16 * fill
        + 0.06 * rim
        + 0.035 * upward_fill
        + 0.075 * ridge[sample_indices]
        - 0.16 * cavity[sample_indices]
    )

    if ambient_occlusion is not None:
        ao = np.asarray(ambient_occlusion, dtype=float)
        if ao.shape != (mesh.vertex_count,) or not np.isfinite(ao).all():
            raise GeometryError("Ambient occlusion must contain one finite value per mesh vertex.")
        shade *= ao[sample_indices]

    shade = np.clip(shade, 0.20, 1.15)
    rgb = base[None, :3] * shade[:, None]
    alpha = np.full((len(shade), 1), base[3], dtype=float)
    return np.concatenate((rgb, alpha), axis=1).astype(np.float32)


__all__ = ["compute_clay_colors", "scene_ambient_occlusion"]
