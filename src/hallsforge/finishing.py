"""Topology-aware geometry finishing for clean, polished hard-surface assets."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .modifiers import bevel_edges
from .normals import compute_face_normals
from .topology import face_adjacency, topology_report


def polish_mesh(
    mesh: Mesh,
    *,
    bevel_width: float | None = None,
    bevel_ratio: float = 0.012,
    segments: int = 3,
    sharp_angle_degrees: float = 35.0,
    profile: float = 0.5,
    edges=None,
    method: str = "auto",
) -> Mesh:
    """Add controlled multi-segment edge highlights to a polygon mesh.

    The default bevel width is scale-aware. Only two-face manifold creases are
    polished automatically; open boundaries and non-manifold edges are kept
    intact. Smooth curved surfaces remain untouched. The input mesh is never
    mutated.
    """
    if not isinstance(mesh, Mesh):
        raise TypeError("polish_mesh expects a HallsForge Mesh.")
    if not np.isfinite(bevel_ratio) or not 0.0 < bevel_ratio <= 0.1:
        raise GeometryError("bevel_ratio must be finite and in (0, 0.1].")
    if int(segments) != segments or not 1 <= segments <= 32:
        raise GeometryError("segments must be an integer from 1 to 32.")
    if not np.isfinite(sharp_angle_degrees) or not 0.0 <= sharp_angle_degrees <= 180.0:
        raise GeometryError("sharp_angle_degrees must be in [0, 180].")
    if not np.isfinite(profile) or not 0.0 <= profile <= 1.0:
        raise GeometryError("profile must be in [0, 1].")
    if method not in ("auto", "clip", "local"):
        raise GeometryError("method must be 'auto', 'clip', or 'local'.")

    adjacency = face_adjacency(mesh)
    face_normals = compute_face_normals(mesh)
    if edges is None:
        threshold = float(np.cos(np.deg2rad(sharp_angle_degrees)))
        selected = [
            edge for edge, incident in adjacency.items()
            if len(incident) == 2
            and float(np.dot(face_normals[incident[0]], face_normals[incident[1]]))
            < threshold - 1e-10
        ]
    else:
        try:
            selected = sorted({tuple(sorted(map(int, edge))) for edge in edges})
        except (TypeError, ValueError) as exc:
            raise GeometryError("edges must contain pairs of mesh vertex indices.") from exc
        for edge in selected:
            if len(edge) != 2 or edge not in adjacency:
                raise GeometryError(f"Selected polish edge {edge} is not part of the mesh.")
            if len(adjacency[edge]) != 2:
                raise GeometryError(
                    f"Selected polish edge {edge} must have exactly two incident faces; "
                    "open boundaries and non-manifold edges are preserved."
                )

    if not selected:
        return Mesh(
            mesh.vertices, mesh.faces, mesh.uvs, mesh.corner_uvs,
            mesh.vertex_attributes, mesh.face_attributes, mesh.corner_attributes,
        )

    edge_array = np.asarray(selected, dtype=np.int64)
    lengths = np.linalg.norm(
        mesh.vertices[edge_array[:, 0]] - mesh.vertices[edge_array[:, 1]], axis=1
    )
    shortest = float(lengths.min())
    diagonal = float(np.linalg.norm(mesh.bounds[1] - mesh.bounds[0]))
    if shortest <= 1e-12 or diagonal <= 1e-12:
        raise GeometryError("Cannot polish a mesh with zero-length edges or zero bounds.")
    if bevel_width is None:
        width = min(diagonal * float(bevel_ratio), shortest * 0.2)
    else:
        width = float(bevel_width)
        if not np.isfinite(width) or width <= 0.0:
            raise GeometryError("bevel_width must be positive and finite.")
        if width >= shortest * 0.24:
            raise GeometryError(
                "bevel_width must be less than 24% of the shortest selected edge."
            )

    source_report = topology_report(mesh)
    result = bevel_edges(
        mesh, width, edges=selected, segments=int(segments),
        profile=float(profile), method=method,
    )
    result_report = topology_report(result)
    if source_report["is_manifold"] and not result_report["is_manifold"]:
        raise GeometryError(
            "Polishing would create non-manifold geometry; the source mesh was left unchanged."
        )
    if (
        source_report["is_consistently_oriented"]
        and not result_report["is_consistently_oriented"]
    ):
        raise GeometryError(
            "Polishing would break face orientation; the source mesh was left unchanged."
        )
    return result


__all__ = ["polish_mesh"]
