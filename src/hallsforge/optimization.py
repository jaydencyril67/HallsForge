"""Quality-preserving optimization helpers built from existing mesh operations."""
from __future__ import annotations

import math
import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .quality import simplify_mesh
from .topology import topology_report


def mesh_storage_report(mesh: Mesh) -> dict:
    """Report exact NumPy payload bytes owned by a mesh (not GPU VRAM)."""
    if not isinstance(mesh, Mesh):
        raise TypeError("mesh_storage_report expects a HallsForge Mesh.")
    domains = {
        "vertices": int(mesh.vertices.nbytes),
        "vertex_uvs": 0 if mesh.uvs is None else int(mesh.uvs.nbytes),
        "corner_uvs": 0 if mesh.corner_uvs is None else int(mesh.corner_uvs.nbytes),
        "vertex_attributes": sum(int(value.nbytes) for value in mesh.vertex_attributes.values()),
        "face_attributes": sum(int(value.nbytes) for value in mesh.face_attributes.values()),
        "corner_attributes": sum(int(value.nbytes) for value in mesh.corner_attributes.values()),
    }
    return {
        "numpy_payload_bytes": int(sum(domains.values())),
        "domains": domains,
        "vertex_count": mesh.vertex_count,
        "face_count": mesh.face_count,
        "triangle_count": len(mesh.triangulated_faces()),
        "note": "Exact NumPy array payload only; excludes Python object overhead, exporter copies and GPU allocations.",
    }


def build_lod_chain(
    mesh: Mesh,
    *,
    ratios=(0.5, 0.25, 0.125),
    min_face_count: int = 12,
    max_collapses: int = 1000,
    preserve_boundary: bool = True,
    preserve_sharp: bool = True,
    sharp_angle_degrees: float = 45.0,
    max_normal_deviation_degrees: float = 35.0,
) -> list[Mesh]:
    """Build progressively lighter meshes while retaining topology/feature guards.

    Level zero is the original mesh. Requested levels that cannot be reduced
    safely are omitted; the source mesh is never modified.
    """
    if not isinstance(mesh, Mesh):
        raise TypeError("build_lod_chain expects a HallsForge Mesh.")
    if int(min_face_count) != min_face_count or min_face_count < 1:
        raise GeometryError("min_face_count must be a positive integer.")
    if int(max_collapses) != max_collapses or max_collapses < 0:
        raise GeometryError("max_collapses must be a non-negative integer.")
    try:
        levels = tuple(float(value) for value in ratios)
    except (TypeError, ValueError) as exc:
        raise GeometryError("ratios must be a sequence of values in (0, 1).") from exc
    if any(not math.isfinite(value) or not 0.0 < value < 1.0 for value in levels):
        raise GeometryError("Every LOD ratio must be finite and in (0, 1).")
    if any(levels[index] >= levels[index - 1] for index in range(1, len(levels))):
        raise GeometryError("LOD ratios must be strictly descending.")

    chain = [mesh]
    original_triangles = len(mesh.triangulated_faces())
    if original_triangles <= int(min_face_count):
        return chain
    previous = mesh
    for ratio in levels:
        target = max(int(min_face_count), int(math.ceil(original_triangles * ratio)))
        target = min(target, original_triangles - 1)
        if target >= len(previous.triangulated_faces()):
            continue
        candidate = simplify_mesh(
            previous, target,
            max_collapses=int(max_collapses),
            preserve_boundary=preserve_boundary,
            preserve_sharp=preserve_sharp,
            sharp_angle_degrees=sharp_angle_degrees,
            max_normal_deviation_degrees=max_normal_deviation_degrees,
            method="quadric",
        )
        if len(candidate.triangulated_faces()) >= len(previous.triangulated_faces()):
            break
        report = topology_report(candidate)
        if not report["is_manifold"] or not report["is_consistently_oriented"]:
            raise GeometryError("LOD simplification produced invalid topology; refusing the level.")
        chain.append(candidate)
        previous = candidate
    return chain


__all__ = ["build_lod_chain", "mesh_storage_report"]
