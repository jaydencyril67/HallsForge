"""Mesh component selections, proportional transforms and snapping."""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency, edge_loop, edge_ring
from .transforms import compose_transform


def _index_list(values, limit: int, label: str) -> tuple[int, ...]:
    raw = [values] if np.isscalar(values) else list(values)
    if not raw or any(int(value) != value for value in raw):
        raise GeometryError(f"{label} selection must contain integer indices.")
    result = tuple(sorted(set(int(value) for value in raw)))
    if len(result) != len(raw) or any(value < 0 or value >= limit for value in result):
        raise GeometryError(f"{label} selection contains duplicates or invalid indices.")
    return result


@dataclass(frozen=True, slots=True)
class MeshSelection:
    """Validated selection; topology changes invalidate its indices."""
    mode: str
    vertices: tuple[int, ...]
    edges: tuple[tuple[int, int], ...]
    faces: tuple[int, ...]

    def __post_init__(self):
        if self.mode not in ("vertex", "edge", "face"):
            raise GeometryError("Selection mode must be vertex, edge or face.")
        if not self.vertices:
            raise GeometryError("A mesh selection must contain at least one vertex.")


def select_vertices(mesh: Mesh, indices) -> MeshSelection:
    if not isinstance(mesh, Mesh):
        raise TypeError("select_vertices expects a HallsForge Mesh.")
    vertices = _index_list(indices, mesh.vertex_count, "Vertex")
    selected = set(vertices)
    adjacency = face_adjacency(mesh)
    edges = tuple(edge for edge in sorted(adjacency) if set(edge) <= selected)
    faces = tuple(i for i, face in enumerate(mesh.faces) if set(face) <= selected)
    return MeshSelection("vertex", vertices, edges, faces)


def select_edges(mesh: Mesh, edges) -> MeshSelection:
    if not isinstance(mesh, Mesh):
        raise TypeError("select_edges expects a HallsForge Mesh.")
    adjacency = face_adjacency(mesh)
    chosen = set()
    for raw in edges:
        if len(raw) != 2 or any(int(value) != value for value in raw):
            raise GeometryError("Each selected edge must contain two integer vertex indices.")
        edge = tuple(sorted((int(raw[0]), int(raw[1]))))
        if edge[0] == edge[1] or edge not in adjacency:
            raise GeometryError(f"Selected edge {edge} is not part of the mesh.")
        chosen.add(edge)
    if not chosen:
        raise GeometryError("At least one edge must be selected.")
    ordered = tuple(sorted(chosen))
    vertices = tuple(sorted({v for edge in ordered for v in edge}))
    faces = tuple(i for i, face in enumerate(mesh.faces)
                  if all(tuple(sorted((a, b))) in chosen
                         for a, b in zip(face, face[1:] + face[:1])))
    return MeshSelection("edge", vertices, ordered, faces)


def select_faces(mesh: Mesh, indices) -> MeshSelection:
    if not isinstance(mesh, Mesh):
        raise TypeError("select_faces expects a HallsForge Mesh.")
    faces = _index_list(indices, mesh.face_count, "Face")
    selected_edges, selected_vertices = set(), set()
    for index in faces:
        face = mesh.faces[index]
        selected_vertices.update(face)
        selected_edges.update(tuple(sorted((a, b))) for a, b in zip(face, face[1:] + face[:1]))
    return MeshSelection("face", tuple(sorted(selected_vertices)),
                         tuple(sorted(selected_edges)), faces)


def select_edge_loop(mesh: Mesh, edge) -> MeshSelection:
    """Select the ordered quad edge loop passing through a seed edge."""
    if not isinstance(mesh, Mesh):
        raise TypeError("select_edge_loop expects a HallsForge Mesh.")
    return select_edges(mesh, edge_loop(mesh, edge))


def select_edge_ring(mesh: Mesh, edge) -> MeshSelection:
    """Select opposite edges across the quad faces connected to a seed edge."""
    if not isinstance(mesh, Mesh):
        raise TypeError("select_edge_ring expects a HallsForge Mesh.")
    return select_edges(mesh, edge_ring(mesh, edge))


def transform_gizmo(mesh: Mesh, selection: MeshSelection) -> dict:
    """Describe transform gizmo origin, bounds, axes and available handles."""
    if not isinstance(mesh, Mesh) or not isinstance(selection, MeshSelection):
        raise TypeError("transform_gizmo expects a Mesh and MeshSelection.")
    points = mesh.vertices[np.asarray(selection.vertices, dtype=int)]
    return {
        "mode": selection.mode, "pivot": points.mean(axis=0).tolist(),
        "bounds_min": points.min(axis=0).tolist(), "bounds_max": points.max(axis=0).tolist(),
        "axes": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        "handles": ["translate_x", "translate_y", "translate_z",
                    "rotate_x", "rotate_y", "rotate_z",
                    "scale_x", "scale_y", "scale_z"],
    }


def transform_selection(mesh: Mesh, selection: MeshSelection, *,
                        translation=(0, 0, 0), rotation=(0, 0, 0),
                        scale=(1, 1, 1), pivot=None,
                        proportional_radius: float = 0.0, falloff: str = "smooth") -> Mesh:
    """Transform selected vertices with optional smooth/linear/constant falloff.

    Euler rotation values are in radians. Proportional influence is measured from
    the nearest selected vertex.
    """
    if not isinstance(mesh, Mesh) or not isinstance(selection, MeshSelection):
        raise TypeError("transform_selection expects a Mesh and MeshSelection.")
    if not np.isfinite(proportional_radius) or proportional_radius < 0:
        raise GeometryError("proportional_radius must be finite and non-negative.")
    if falloff not in ("smooth", "linear", "constant"):
        raise GeometryError("falloff must be smooth, linear or constant.")
    ids = np.asarray(selection.vertices, dtype=int)
    origin = mesh.vertices[ids].mean(axis=0) if pivot is None else np.asarray(pivot, dtype=float)
    if origin.shape != (3,) or not np.isfinite(origin).all():
        raise GeometryError("Transform pivot must be a finite 3D point.")
    matrix = compose_transform(translation=translation, rotation=rotation, scale=scale)
    homogeneous = np.column_stack((mesh.vertices - origin, np.ones(mesh.vertex_count)))
    target = (matrix @ homogeneous.T).T[:, :3] + origin
    weights = np.zeros(mesh.vertex_count)
    weights[ids] = 1.0
    if proportional_radius > 0:
        distances = np.linalg.norm(mesh.vertices[:, None, :] -
                                   mesh.vertices[ids][None, :, :], axis=2).min(axis=1)
        t = np.clip(distances / float(proportional_radius), 0.0, 1.0)
        influence = (1.0 - (3*t**2 - 2*t**3) if falloff == "smooth" else
                     1.0 - t if falloff == "linear" else
                     (distances <= proportional_radius).astype(float))
        weights = np.maximum(weights, influence)
    points = mesh.vertices + (target - mesh.vertices) * weights[:, None]
    return Mesh(points, mesh.faces, mesh.uvs, mesh.corner_uvs,
                mesh.vertex_attributes, mesh.face_attributes, mesh.corner_attributes)


def snap_selection(mesh: Mesh, selection: MeshSelection, *, mode="grid",
                   grid_size: float = 1.0, targets=None,
                   max_distance: float | None = None) -> Mesh:
    """Snap selected vertices to a grid or nearest target vertex."""
    if not isinstance(mesh, Mesh) or not isinstance(selection, MeshSelection):
        raise TypeError("snap_selection expects a Mesh and MeshSelection.")
    points = mesh.vertices.copy()
    ids = np.asarray(selection.vertices, dtype=int)
    if mode == "grid":
        if not np.isfinite(grid_size) or grid_size <= 0:
            raise GeometryError("grid_size must be positive and finite.")
        points[ids] = np.round(points[ids] / float(grid_size)) * float(grid_size)
    elif mode == "vertex":
        if targets is None:
            raise GeometryError("Vertex snapping requires target vertices or a target Mesh.")
        candidates = targets.vertices if isinstance(targets, Mesh) else np.asarray(targets, dtype=float)
        if candidates.ndim != 2 or candidates.shape[1] != 3 or len(candidates) == 0 or not np.isfinite(candidates).all():
            raise GeometryError("Snap targets must be a non-empty finite (N, 3) array or Mesh.")
        if max_distance is not None and (not np.isfinite(max_distance) or max_distance < 0):
            raise GeometryError("max_distance must be finite and non-negative.")
        for index in ids:
            distances = np.linalg.norm(candidates - points[index], axis=1)
            nearest = int(np.argmin(distances))
            if max_distance is not None and distances[nearest] > max_distance:
                raise GeometryError(f"Vertex {index} is farther than max_distance from every target.")
            points[index] = candidates[nearest]
    else:
        raise GeometryError("Snap mode must be grid or vertex.")
    return Mesh(points, mesh.faces, mesh.uvs, mesh.corner_uvs,
                mesh.vertex_attributes, mesh.face_attributes, mesh.corner_attributes)


__all__ = ["MeshSelection", "select_vertices", "select_edges", "select_faces",\n           "select_edge_loop", "select_edge_ring",
           "transform_gizmo", "transform_selection", "snap_selection"]
