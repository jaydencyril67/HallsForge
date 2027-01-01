"""Uniform and adaptive surface remeshing with optional attribute transfer."""
import math

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency
from .transfer import transfer_mesh_attributes


def remesh_voxel(mesh: Mesh,pitch,*,max_voxels=2_000_000,
                 transfer_attributes=True,max_transfer_distance=None):
    """Rebuild a closed solid on a uniform voxel grid and extract an isosurface.

    Voxel remeshing creates new topology. By default, source UVs and mesh domains
    are transferred from the nearest source surface triangles onto the result.
    """
    if not isinstance(mesh,Mesh):
        raise TypeError("remesh_voxel expects a HallsForge Mesh.")
    if not np.isfinite(pitch) or pitch<=0:
        raise GeometryError("Voxel remesh pitch must be positive and finite.")
    if int(max_voxels)!=max_voxels or max_voxels<1000:
        raise GeometryError("max_voxels must be an integer of at least 1000.")
    bounds=np.asarray(mesh.bounds,dtype=float)
    raw_dimensions=np.ceil((bounds[1]-bounds[0])/float(pitch))
    if not np.isfinite(raw_dimensions).all() or np.any(raw_dimensions>int(max_voxels)):
        raise GeometryError("Requested voxel remesh exceeds max_voxels; increase pitch or raise the limit.")
    dimensions=[int(value)+4 for value in raw_dimensions]
    if math.prod(dimensions)>int(max_voxels):
        raise GeometryError("Requested voxel remesh exceeds max_voxels; increase pitch or raise the limit.")
    try:
        import trimesh
        source=trimesh.Trimesh(vertices=mesh.vertices,
                               faces=mesh.triangulated_faces(),process=False)
        if not source.is_watertight or not source.is_volume:
            raise GeometryError("Voxel remesh currently requires a closed, consistently oriented positive-volume solid.")
        grid=source.voxelized(float(pitch)).fill()
        if math.prod(int(value) for value in grid.shape)>int(max_voxels):
            raise GeometryError("Filled voxel grid exceeds max_voxels; increase pitch.")
        surface=grid.marching_cubes
        if surface is None or len(surface.vertices)<4 or len(surface.faces)<4:
            raise GeometryError("Voxel remesh did not produce a valid surface.")
        if not surface.is_watertight:
            raise GeometryError("Voxel remesh produced a non-watertight surface.")
        result=Mesh(np.asarray(surface.vertices,dtype=float),
                    np.asarray(surface.faces,dtype=np.int64))
        if transfer_attributes:
            result=transfer_mesh_attributes(mesh,result,max_distance=max_transfer_distance)
        return result
    except GeometryError:
        raise
    except Exception as exc:
        raise GeometryError(f"Voxel remesh failed: {exc}") from exc


def _split_triangle(triangle,midpoints):
    a,b,c=triangle
    ab=(min(a,b),max(a,b)) in midpoints
    bc=(min(b,c),max(b,c)) in midpoints
    ca=(min(c,a),max(c,a)) in midpoints
    count=int(ab)+int(bc)+int(ca)
    if count==0:
        return [tuple(triangle)]
    mab=midpoints.get((min(a,b),max(a,b)))
    mbc=midpoints.get((min(b,c),max(b,c)))
    mca=midpoints.get((min(c,a),max(c,a)))
    if count==1:
        if ab:
            return [(a,mab,c),(mab,b,c)]
        if bc:
            return [(b,mbc,a),(mbc,c,a)]
        return [(c,mca,b),(mca,a,b)]
    if count==2:
        if ab and bc:
            return [(b,mbc,mab),(a,mab,c),(mab,mbc,c)]
        if bc and ca:
            return [(c,mca,mbc),(b,mbc,a),(mbc,mca,a)]
        return [(a,mab,mca),(c,mca,b),(mca,mab,b)]
    return [(a,mab,mca),(mab,b,mbc),(mca,mbc,c),(mab,mbc,mca)]


def _laplacian_smooth(vertices,faces,iterations,factor,preserve_boundary):
    """Smooth with vectorized edge accumulation and optional fixed boundaries."""
    if iterations==0:
        return vertices
    topology = Mesh(vertices, faces)
    edges = topology.edges
    source_ids = np.concatenate((edges[:, 1], edges[:, 0]))
    target_ids = np.concatenate((edges[:, 0], edges[:, 1]))
    degree = np.bincount(target_ids, minlength=topology.vertex_count)
    boundary_vertices = np.zeros(topology.vertex_count, dtype=bool)
    if preserve_boundary:
        adjacency = face_adjacency(topology)
        boundary_edges = np.asarray(
            [edge for edge, incident in adjacency.items() if len(incident) == 1],
            dtype=np.int64,
        )
        if boundary_edges.size:
            boundary_vertices[np.unique(boundary_edges)] = True
    movable = (degree > 0) & ~boundary_vertices
    result = np.asarray(vertices, dtype=float).copy()
    for _ in range(iterations):
        sums = np.column_stack([
            np.bincount(
                target_ids, weights=result[source_ids, axis],
                minlength=topology.vertex_count,
            )
            for axis in range(3)
        ])
        averages = np.zeros_like(result)
        np.divide(sums, degree[:, None], out=averages, where=degree[:, None] > 0)
        updated = result.copy()
        updated[movable] = (
            result[movable] * (1.0 - factor) + averages[movable] * factor
        )
        result = updated
    return result


def remesh_adaptive(mesh: Mesh,target_edge_length,*,max_iterations=6,
                    max_vertices=1_000_000,smooth_iterations=0,
                    smooth_factor=0.25,preserve_boundary=True,
                    transfer_attributes=True,max_transfer_distance=None):
    """Adaptively split overlong triangle edges and optionally smooth the result.

    This is a conforming refinement remesher: it splits long edges, including
    shared edges only once, and preserves the input boundary unless smoothing is
    explicitly allowed to move it. It does not yet perform edge collapse or
    curvature-driven coarsening.
    """
    if not isinstance(mesh,Mesh):
        raise TypeError("remesh_adaptive expects a HallsForge Mesh.")
    if not np.isfinite(target_edge_length) or target_edge_length<=0:
        raise GeometryError("target_edge_length must be positive and finite.")
    for value,name,minimum,maximum in (
        (max_iterations,"max_iterations",1,10),
        (max_vertices,"max_vertices",4,10_000_000),
        (smooth_iterations,"smooth_iterations",0,20),
    ):
        if int(value)!=value or not minimum<=value<=maximum:
            raise GeometryError(f"{name} must be an integer from {minimum} to {maximum}.")
    if not np.isfinite(smooth_factor) or not 0<=smooth_factor<=1:
        raise GeometryError("smooth_factor must be in [0, 1].")
    points = np.asarray(mesh.vertices, dtype=float).copy()
    faces = np.asarray(mesh.triangulated_faces(), dtype=np.int64)
    for _ in range(int(max_iterations)):
        triangle_edges = np.concatenate((
            faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]],
        ), axis=0)
        unique_edges = np.unique(np.sort(triangle_edges, axis=1), axis=0)
        edge_lengths = np.linalg.norm(
            points[unique_edges[:, 0]] - points[unique_edges[:, 1]], axis=1
        )
        split_edges = unique_edges[edge_lengths > float(target_edge_length)]
        if not len(split_edges):
            break
        projected_count = len(points) + len(split_edges)
        if projected_count > max_vertices:
            raise GeometryError(
                "Adaptive remesh exceeds max_vertices; increase target_edge_length or the vertex budget."
            )
        midpoint_start = len(points)
        midpoint_ids = np.arange(
            midpoint_start, midpoint_start + len(split_edges), dtype=np.int64
        )
        midpoint_points = 0.5 * (
            points[split_edges[:, 0]] + points[split_edges[:, 1]]
        )
        midpoints = {
            tuple(map(int, edge)): int(index)
            for edge, index in zip(split_edges, midpoint_ids)
        }
        points = np.concatenate((points, midpoint_points), axis=0)
        next_faces = []
        for face in faces:
            next_faces.extend(_split_triangle(tuple(map(int, face)), midpoints))
        faces = np.asarray(next_faces, dtype=np.int64)
    else:
        triangle_edges = np.concatenate((
            faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]],
        ), axis=0)
        unique_edges = np.unique(np.sort(triangle_edges, axis=1), axis=0)
        remaining = np.linalg.norm(
            points[unique_edges[:, 0]] - points[unique_edges[:, 1]], axis=1
        ).max(initial=0.0)
        if remaining > target_edge_length * (1.0 + 1e-9):
            raise GeometryError(
                "Adaptive remesh reached max_iterations before meeting target_edge_length."
            )
    if smooth_iterations:
        points = _laplacian_smooth(
            points, faces, int(smooth_iterations),
            float(smooth_factor), bool(preserve_boundary),
        )
    result=Mesh(points,faces.tolist())
    if transfer_attributes:
        result=transfer_mesh_attributes(mesh,result,max_distance=max_transfer_distance)
    return result


def remesh_quads(mesh: Mesh, pitch, *, max_voxels=2_000_000,
                 max_vertices=1_000_000, transfer_attributes=True,
                 max_transfer_distance=None):
    """Generate an all-quad surface-net remesh from a closed solid.

    The filled voxel occupancy is sampled as a binary scalar field. One dual
    vertex is placed in each grid cell crossed by the surface, and every
    sign-changing grid edge emits a quad joining its four surrounding dual
    cells. This produces a new all-quad surface without a hand-authored target.
    """
    if not isinstance(mesh, Mesh):
        raise TypeError("remesh_quads expects a HallsForge Mesh.")
    if not np.isfinite(pitch) or pitch <= 0:
        raise GeometryError("Quad remesh pitch must be positive and finite.")
    if int(max_voxels) != max_voxels or max_voxels < 1000:
        raise GeometryError("max_voxels must be an integer of at least 1000.")
    if int(max_vertices) != max_vertices or max_vertices < 4:
        raise GeometryError("max_vertices must be an integer of at least 4.")

    try:
        import trimesh
        source = trimesh.Trimesh(
            vertices=mesh.vertices, faces=mesh.triangulated_faces(), process=False
        )
        if not source.is_watertight or not source.is_volume:
            raise GeometryError(
                "Automatic quad remeshing currently requires a closed, "
                "consistently oriented positive-volume solid."
            )
        grid = source.voxelized(float(pitch)).fill()
        occupancy = np.asarray(grid.matrix, dtype=bool)
        if occupancy.ndim != 3 or not occupancy.any():
            raise GeometryError("Voxelization produced an empty surface field.")
        if int(occupancy.size) > int(max_voxels):
            raise GeometryError(
                "Quad remesh exceeds max_voxels; increase pitch or raise the limit."
            )

        # The outside samples close the sign field around the complete object.
        field = np.pad(occupancy, 1, mode="constant", constant_values=False)
        transform = np.asarray(grid.transform, dtype=float)

        def sample_position(index):
            original_index = np.asarray(index, dtype=float) - 1.0
            return transform[:3, :3] @ original_index + transform[:3, 3]

        corner_offsets = (
            (0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
            (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1),
        )
        cube_edges = (
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        )

        cell_shape = tuple(int(value) - 1 for value in field.shape)
        dual_vertices = []
        dual_ids = {}
        for i in range(cell_shape[0]):
            for j in range(cell_shape[1]):
                for k in range(cell_shape[2]):
                    base = (i, j, k)
                    values = [bool(field[i + dx, j + dy, k + dz])
                              for dx, dy, dz in corner_offsets]
                    if all(values) or not any(values):
                        continue
                    intersections = []
                    for left, right in cube_edges:
                        if values[left] == values[right]:
                            continue
                        a = np.asarray(base, dtype=float) + corner_offsets[left]
                        b = np.asarray(base, dtype=float) + corner_offsets[right]
                        intersections.append(
                            0.5 * (sample_position(a) + sample_position(b))
                        )
                    if not intersections:
                        continue
                    if len(dual_vertices) >= int(max_vertices):
                        raise GeometryError(
                            "Quad remesh exceeds max_vertices; increase pitch or raise the limit."
                        )
                    dual_ids[base] = len(dual_vertices)
                    dual_vertices.append(np.mean(intersections, axis=0))

        if len(dual_vertices) < 4:
            raise GeometryError("Quad remesh did not produce enough surface cells.")

        quads = []

        def emit_quad(cells, inside_to_outside):
            if any(cell not in dual_ids for cell in cells):
                return
            face = [dual_ids[cell] for cell in cells]
            if len(set(face)) != 4:
                return
            if not inside_to_outside:
                face.reverse()
            quads.append(tuple(face))

        sx, sy, sz = field.shape
        # Cyclic dual-cell order yields outward +X for inside-to-outside edges.
        for i in range(sx - 1):
            for j in range(1, sy - 1):
                for k in range(1, sz - 1):
                    left, right = bool(field[i, j, k]), bool(field[i + 1, j, k])
                    if left != right:
                        emit_quad(((i, j - 1, k - 1), (i, j, k - 1),
                                   (i, j, k), (i, j - 1, k)), left)
        # Cyclic dual-cell order yields outward +Y for inside-to-outside edges.
        for i in range(1, sx - 1):
            for j in range(sy - 1):
                for k in range(1, sz - 1):
                    lower, upper = bool(field[i, j, k]), bool(field[i, j + 1, k])
                    if lower != upper:
                        emit_quad(((i - 1, j, k - 1), (i - 1, j, k),
                                   (i, j, k), (i, j, k - 1)), lower)
        # Cyclic dual-cell order yields outward +Z for inside-to-outside edges.
        for i in range(1, sx - 1):
            for j in range(1, sy - 1):
                for k in range(sz - 1):
                    lower, upper = bool(field[i, j, k]), bool(field[i, j, k + 1])
                    if lower != upper:
                        emit_quad(((i - 1, j - 1, k), (i, j - 1, k),
                                   (i, j, k), (i - 1, j, k)), lower)

        if not quads:
            raise GeometryError("Quad remesh did not create any surface faces.")
        result = Mesh(np.asarray(dual_vertices, dtype=float), quads)

        from .topology import topology_report
        report = topology_report(result)
        if (not report["is_manifold"] or not report["is_consistently_oriented"]
                or report["boundary_edge_count"]):
            raise GeometryError(
                "Quad remesh produced ambiguous/non-manifold voxel topology. "
                "Use a finer pitch or repair the source solid."
            )
        if transfer_attributes:
            result = transfer_mesh_attributes(
                mesh, result, max_distance=max_transfer_distance
            )
        return result
    except GeometryError:
        raise
    except Exception as exc:
        raise GeometryError(f"Quad remesh failed: {exc}") from exc
