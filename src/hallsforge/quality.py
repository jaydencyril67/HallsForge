"""Advanced mesh quality diagnostics, topology-safe simplification and smoothing."""
from __future__ import annotations
import numpy as np
from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency, topology_report, triangulate_mesh


def _unit_face_normals(mesh: Mesh) -> np.ndarray:
    normals = []
    for face_index, face in enumerate(mesh.faces):
        points = mesh.vertices[np.asarray(face, dtype=int)]
        area_vector = np.sum(np.cross(points, np.roll(points, -1, axis=0)), axis=0)
        length = float(np.linalg.norm(area_vector))
        if not np.isfinite(length) or length < 1e-12:
            raise GeometryError(f"Face {face_index} has no stable normal.")
        normals.append(area_vector / length)
    return np.asarray(normals, dtype=float)


def _sharp_edges(mesh: Mesh, angle_degrees: float) -> set[tuple[int, int]]:
    if not np.isfinite(angle_degrees) or not 0.0 <= angle_degrees <= 180.0:
        raise GeometryError("sharp_angle_degrees must be in [0, 180].")
    adjacency = face_adjacency(mesh)
    normals = _unit_face_normals(mesh)
    threshold = float(np.cos(np.deg2rad(angle_degrees)))
    return {
        edge for edge, incident in adjacency.items()
        if len(incident) == 2 and
        float(np.dot(normals[incident[0]], normals[incident[1]])) < threshold - 1e-10
    }


def mesh_quality_report(mesh: Mesh) -> dict:
    """Measure topology, triangle shape, edge lengths, and surface area."""
    if not isinstance(mesh, Mesh):
        raise TypeError("mesh_quality_report expects a HallsForge Mesh.")
    topology = topology_report(mesh)
    edges = mesh.edges
    if len(edges):
        edge_lengths = np.linalg.norm(mesh.vertices[edges[:, 0]] - mesh.vertices[edges[:, 1]], axis=1)
        edge_min, edge_mean, edge_max = (
            float(edge_lengths.min()), float(edge_lengths.mean()), float(edge_lengths.max())
        )
    else:
        edge_min = edge_mean = edge_max = 0.0
    triangles = mesh.triangulated_faces()
    points = mesh.vertices[triangles]
    cross = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    side_a = np.linalg.norm(points[:, 1] - points[:, 2], axis=1)
    side_b = np.linalg.norm(points[:, 2] - points[:, 0], axis=1)
    side_c = np.linalg.norm(points[:, 0] - points[:, 1], axis=1)
    denominator = 4.0 * np.sqrt(3.0) * areas
    aspect = np.divide(
        np.maximum.reduce((side_a, side_b, side_c)) ** 2, denominator,
        out=np.full_like(areas, np.inf), where=denominator > 1e-15,
    )
    safe_a = np.maximum(2.0 * side_b * side_c, 1e-15)
    safe_b = np.maximum(2.0 * side_c * side_a, 1e-15)
    safe_c = np.maximum(2.0 * side_a * side_b, 1e-15)
    angle_a = np.rad2deg(np.arccos(np.clip((side_b**2 + side_c**2 - side_a**2) / safe_a, -1, 1)))
    angle_b = np.rad2deg(np.arccos(np.clip((side_c**2 + side_a**2 - side_b**2) / safe_b, -1, 1)))
    angle_c = np.rad2deg(np.arccos(np.clip((side_a**2 + side_b**2 - side_c**2) / safe_c, -1, 1)))
    minimum_angles = np.minimum.reduce((angle_a, angle_b, angle_c))
    return {
        "vertex_count": mesh.vertex_count, "edge_count": len(edges),
        "face_count": mesh.face_count, "triangle_count": len(triangles),
        "surface_area": float(areas.sum()),
        "edge_length_min": edge_min, "edge_length_mean": edge_mean, "edge_length_max": edge_max,
        "triangle_area_min": float(areas.min()), "triangle_area_mean": float(areas.mean()),
        "triangle_area_max": float(areas.max()),
        "triangle_aspect_ratio_min": float(aspect.min()),
        "triangle_aspect_ratio_mean": float(aspect.mean()),
        "triangle_aspect_ratio_max": float(aspect.max()),
        "minimum_triangle_angle_degrees": float(minimum_angles.min()),
        "degenerate_triangle_count": int(np.count_nonzero(areas <= 1e-15)),
        "boundary_edge_count": topology["boundary_edge_count"],
        "non_manifold_edge_count": topology["non_manifold_edge_count"],
        "orientation_conflict_count": topology["orientation_conflict_count"],
        "face_component_count": topology["face_component_count"],
        "euler_characteristic": topology["euler_characteristic"],
        "is_manifold": topology["is_manifold"],
        "is_consistently_oriented": topology["is_consistently_oriented"],
    }


def smooth_mesh(
    mesh: Mesh, *, iterations: int = 1, factor: float = 0.5,
    method: str = "taubin", mu: float = -0.53,
    preserve_boundary: bool = True, preserve_sharp: bool = True,
    sharp_angle_degrees: float = 45.0,
) -> Mesh:
    """Apply constrained Laplacian or shrinkage-compensated Taubin smoothing."""
    if not isinstance(mesh, Mesh):
        raise TypeError("smooth_mesh expects a HallsForge Mesh.")
    if int(iterations) != iterations or not 1 <= iterations <= 100:
        raise GeometryError("iterations must be an integer from 1 to 100.")
    if not np.isfinite(factor) or not 0.0 < factor <= 1.0:
        raise GeometryError("factor must be in (0, 1].")
    if method not in ("laplacian", "taubin"):
        raise GeometryError("method must be 'laplacian' or 'taubin'.")
    if not np.isfinite(mu) or not -1.0 <= mu < 0.0:
        raise GeometryError("Taubin mu must be in [-1, 0).")
    adjacency = face_adjacency(mesh)
    if any(len(incident) > 2 for incident in adjacency.values()):
        raise GeometryError("Smoothing requires a manifold surface without non-manifold edges.")
    if not topology_report(mesh)["is_consistently_oriented"]:
        raise GeometryError("Smoothing requires consistently oriented faces.")
    neighbors = [set() for _ in range(mesh.vertex_count)]
    boundary = set()
    for (a, b), incident in adjacency.items():
        neighbors[a].add(b)
        neighbors[b].add(a)
        if len(incident) == 1:
            boundary.update((a, b))
    locked = set(boundary) if preserve_boundary else set()
    if preserve_sharp:
        for a, b in _sharp_edges(mesh, sharp_angle_degrees):
            locked.update((a, b))

    def smooth_pass(points, amount):
        updated = points.copy()
        for vertex, connected in enumerate(neighbors):
            if vertex in locked or not connected:
                continue
            indices = np.fromiter(sorted(connected), dtype=int)
            updated[vertex] = points[vertex] + amount * (np.mean(points[indices], axis=0) - points[vertex])
        return updated

    old_normals = _unit_face_normals(mesh)
    points = mesh.vertices.copy()
    for _ in range(int(iterations)):
        points = smooth_pass(points, float(factor))
        if method == "taubin":
            points = smooth_pass(points, float(mu))
    if not np.isfinite(points).all():
        raise GeometryError("Smoothing produced non-finite vertex positions.")
    result = Mesh(points, mesh.faces, mesh.uvs, mesh.corner_uvs,
                  mesh.vertex_attributes, mesh.face_attributes, mesh.corner_attributes)
    new_normals = _unit_face_normals(result)
    if np.any(np.einsum("ij,ij->i", old_normals, new_normals) <= 1e-6):
        raise GeometryError("Smoothing would invert or collapse one or more faces.")
    return result


def collapse_edge(
    mesh: Mesh, edge, *, position=None, preserve_boundary: bool = True,
    preserve_sharp: bool = False, sharp_angle_degrees: float = 45.0,
    max_normal_deviation_degrees: float = 85.0,
) -> Mesh:
    """Collapse one edge using triangle link, manifold, winding and normal guards.

    Polygon input is triangulated first. Float vertex data is averaged, discrete
    data keeps the surviving endpoint, and surviving corner data retains UV seams.
    """
    if not isinstance(mesh, Mesh):
        raise TypeError("collapse_edge expects a HallsForge Mesh.")
    if len(edge) != 2:
        raise GeometryError("An edge must contain exactly two vertex indices.")
    a, b = sorted(map(int, edge))
    if a == b or a < 0 or b >= mesh.vertex_count:
        raise GeometryError("Collapse edge contains invalid vertex indices.")
    if not np.isfinite(max_normal_deviation_degrees) or not 0.0 < max_normal_deviation_degrees < 90.0:
        raise GeometryError("max_normal_deviation_degrees must be in (0, 90).")
    result = triangulate_mesh(mesh)
    adjacency = face_adjacency(result)
    edge_key = (a, b)
    if edge_key not in adjacency:
        raise GeometryError(f"Edge {edge_key} is not part of this mesh.")
    incident_faces = adjacency[edge_key]
    if len(incident_faces) not in (1, 2):
        raise GeometryError("Edge collapse requires a boundary or two-face manifold edge.")
    source_report = topology_report(result)
    if not source_report["is_manifold"] or not source_report["is_consistently_oriented"]:
        raise GeometryError("Edge collapse requires a manifold, consistently oriented input mesh.")
    boundary_vertices = {
        vertex for candidate, incident in adjacency.items() if len(incident) == 1
        for vertex in candidate
    }
    if preserve_boundary and (a in boundary_vertices or b in boundary_vertices):
        raise GeometryError("Edge collapse is blocked to preserve the mesh boundary.")
    if preserve_sharp:
        feature_vertices = {v for candidate in _sharp_edges(result, sharp_angle_degrees) for v in candidate}
        if a in feature_vertices or b in feature_vertices:
            raise GeometryError("Edge collapse is blocked to preserve a sharp-feature vertex.")
    neighbors_a, neighbors_b = set(), set()
    for first, second in result.edges:
        first, second = int(first), int(second)
        if first == a:
            neighbors_a.add(second)
        elif second == a:
            neighbors_a.add(first)
        if first == b:
            neighbors_b.add(second)
        elif second == b:
            neighbors_b.add(first)
    common = (neighbors_a - {b}) & (neighbors_b - {a})
    opposite = {
        next(vertex for vertex in result.faces[fi] if vertex not in edge_key)
        for fi in incident_faces
    }
    if common != opposite:
        raise GeometryError("Edge collapse violates the triangle link condition.")
    target = ((result.vertices[a] + result.vertices[b]) * 0.5
              if position is None else np.asarray(position, dtype=float))
    if target.shape != (3,) or not np.isfinite(target).all():
        raise GeometryError("Collapse position must be a finite 3D point.")

    old_normals = _unit_face_normals(result)
    cosine_limit = float(np.cos(np.deg2rad(max_normal_deviation_degrees)))
    new_faces, face_sources, corner_sources = [], [], []
    offsets = np.cumsum([0] + [len(face) for face in result.faces[:-1]]).tolist()
    seen_faces = set()
    new_vertices = result.vertices.copy()
    new_vertices[a] = target
    for fi, face in enumerate(result.faces):
        if fi in incident_faces:
            continue
        mapped_old = tuple(a if vertex == b else vertex for vertex in face)
        if len(set(mapped_old)) != 3:
            raise GeometryError("Edge collapse would create a degenerate face.")
        key = tuple(sorted(mapped_old))
        if key in seen_faces:
            raise GeometryError("Edge collapse would create duplicate faces.")
        seen_faces.add(key)
        mapped = tuple(vertex - 1 if vertex > b else vertex for vertex in mapped_old)
        points = np.asarray([target if vertex == a else result.vertices[vertex] for vertex in mapped_old])
        normal = np.cross(points[1] - points[0], points[2] - points[0])
        length = float(np.linalg.norm(normal))
        if length < 1e-12:
            raise GeometryError("Edge collapse would create a zero-area face.")
        normal /= length
        if float(np.dot(normal, old_normals[fi])) < cosine_limit:
            raise GeometryError("Edge collapse would exceed the allowed face-normal deviation.")
        new_faces.append(mapped)
        face_sources.append(fi)
        corner_sources.extend(range(offsets[fi], offsets[fi] + len(face)))
    if not new_faces:
        raise GeometryError("Edge collapse would remove every face.")

    def merge_vertex_domain(values):
        merged = np.asarray(values).copy()
        if merged.dtype.kind in "fc":
            merged[a] = (merged[a] + merged[b]) * 0.5
        return np.delete(merged, b, axis=0)

    new_vertices = np.delete(new_vertices, b, axis=0)
    corner_ids = np.asarray(corner_sources, dtype=int)
    candidate = Mesh(
        new_vertices, new_faces,
        None if result.uvs is None else merge_vertex_domain(result.uvs),
        None if result.corner_uvs is None else result.corner_uvs[corner_ids],
        {name: merge_vertex_domain(values) for name, values in result.vertex_attributes.items()},
        {name: values[np.asarray(face_sources, dtype=int)] for name, values in result.face_attributes.items()},
        {name: values[corner_ids] for name, values in result.corner_attributes.items()},
    )
    final_report = topology_report(candidate)
    if not final_report["is_manifold"] or not final_report["is_consistently_oriented"]:
        raise GeometryError("Edge collapse would produce non-manifold or inconsistently oriented topology.")
    return candidate


def _vertex_quadrics(mesh: Mesh) -> np.ndarray:
    """Accumulate area-weighted plane quadrics at each mesh vertex."""
    quadrics = np.zeros((mesh.vertex_count, 4, 4), dtype=float)
    for face in mesh.faces:
        indices = np.asarray(face, dtype=int)
        points = mesh.vertices[indices]
        cross = np.cross(points[1] - points[0], points[2] - points[0])
        length = float(np.linalg.norm(cross))
        if length <= 1e-15:
            continue
        normal = cross / length
        plane = np.append(normal, -float(np.dot(normal, points[0])))
        quadric = np.outer(plane, plane) * (0.5 * length)
        for vertex in indices:
            quadrics[vertex] += quadric
    return quadrics


def _optimal_quadric_collapse(quadric, a, b):
    """Return the lowest-error local candidate position for a vertex pair."""
    candidates = [
        0.5 * (a + b),
        np.asarray(a, dtype=float),
        np.asarray(b, dtype=float),
    ]
    matrix = quadric[:3, :3]
    rhs = -quadric[:3, 3]
    try:
        if abs(float(np.linalg.det(matrix))) > 1e-12:
            solved = np.linalg.solve(matrix, rhs)
            if np.isfinite(solved).all():
                candidates.insert(0, solved)
    except np.linalg.LinAlgError:
        pass
    scored = []
    for position in candidates:
        homogeneous = np.append(position, 1.0)
        error = float(homogeneous @ quadric @ homogeneous)
        if np.isfinite(error):
            scored.append((max(0.0, error), position))
    if not scored:
        return 0.5 * (a + b), float("inf")
    best = min(scored, key=lambda item: item[0])
    return best[1], best[0]


def simplify_mesh(
    mesh: Mesh, target_face_count: int, *, max_collapses: int = 1000,
    preserve_boundary: bool = True, preserve_sharp: bool = True,
    sharp_angle_degrees: float = 45.0,
    max_normal_deviation_degrees: float = 85.0,
    method: str = "quadric",
) -> Mesh:
    """Reduce triangle count with quadric-error or shortest-edge collapse.

    Quadric mode chooses each collapse position from accumulated face-plane
    error and validates the result with link, manifold, winding and normal
    guards. The legacy shortest-edge strategy remains available explicitly.
    The result is triangulated and can remain above target when no legal
    collapse remains or the collapse budget is exhausted.
    """
    if not isinstance(mesh, Mesh):
        raise TypeError("simplify_mesh expects a HallsForge Mesh.")
    if int(target_face_count) != target_face_count or target_face_count < 1:
        raise GeometryError("target_face_count must be a positive integer.")
    if int(max_collapses) != max_collapses or not 0 <= max_collapses <= 100000:
        raise GeometryError("max_collapses must be an integer from 0 to 100000.")
    if method not in ("quadric", "shortest"):
        raise GeometryError("method must be 'quadric' or 'shortest'.")

    result = triangulate_mesh(mesh)
    for _ in range(int(max_collapses)):
        if result.face_count <= target_face_count:
            break
        edges = result.edges
        if method == "shortest":
            lengths = np.linalg.norm(
                result.vertices[edges[:, 0]] - result.vertices[edges[:, 1]], axis=1
            )
            candidates = [
                (float(lengths[index]), tuple(map(int, edges[index])),
                 0.5 * (result.vertices[edges[index, 0]] + result.vertices[edges[index, 1]]))
                for index in range(len(edges))
            ]
        else:
            quadrics = _vertex_quadrics(result)
            candidates = []
            for edge in edges:
                a, b = map(int, edge)
                combined = quadrics[a] + quadrics[b]
                position, error = _optimal_quadric_collapse(
                    combined, result.vertices[a], result.vertices[b]
                )
                candidates.append((float(error), (a, b), position))
        candidates.sort(key=lambda item: (item[0], item[1]))
        collapsed = False
        for _, edge, position in candidates:
            try:
                candidate = collapse_edge(
                    result, edge, position=position,
                    preserve_boundary=preserve_boundary,
                    preserve_sharp=preserve_sharp,
                    sharp_angle_degrees=sharp_angle_degrees,
                    max_normal_deviation_degrees=max_normal_deviation_degrees,
                )
            except GeometryError:
                continue
            if candidate.face_count < result.face_count:
                result = candidate
                collapsed = True
                break
        if not collapsed:
            break
    return result

__all__ = ["collapse_edge", "mesh_quality_report", "simplify_mesh", "smooth_mesh"]
