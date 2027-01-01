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

    UV seams are kept split by accumulating on geometric-vertex/UV pairs.
    """
    if mesh.corner_uvs is None and mesh.uvs is None:
        raise GeometryError("Tangent generation requires vertex or corner UV coordinates.")
    corner_normals=(compute_corner_normals(mesh,split_angle_degrees=180.0)
                    if normals is None else np.asarray(normals,dtype=float))
    if corner_normals.shape==(mesh.vertex_count,3):
        corner_normals=corner_normals[np.asarray([v for f in mesh.faces for v in f])]
    if corner_normals.shape!=(mesh.corner_count,3) or not np.isfinite(corner_normals).all():
        raise GeometryError(f"Normals must have shape ({mesh.corner_count}, 3) or ({mesh.vertex_count}, 3).")
    corner_uv=(mesh.corner_uvs if mesh.corner_uvs is not None else
               np.vstack([mesh.uvs[np.asarray(face)] for face in mesh.faces]))
    triangles=mesh.triangulated_faces()
    loop_triangles=mesh.triangulated_corner_indices()
    tangent_sum={}
    bitangent_sum={}
    corner_vertices=np.asarray([v for face in mesh.faces for v in face],dtype=int)
    for triangle,loops in zip(triangles,loop_triangles):
        p0,p1,p2=mesh.vertices[triangle]
        uv0,uv1,uv2=corner_uv[loops]
        edge1,edge2=p1-p0,p2-p0
        delta1,delta2=uv1-uv0,uv2-uv0
        determinant=float(delta1[0]*delta2[1]-delta1[1]*delta2[0])
        if abs(determinant)<1e-12:
            continue
        reciprocal=1.0/determinant
        tangent=(edge1*delta2[1]-edge2*delta1[1])*reciprocal
        bitangent=(edge2*delta1[0]-edge1*delta2[0])*reciprocal
        for loop in loops:
            vertex=int(corner_vertices[loop])
            uv=corner_uv[loop]
            key=(vertex,round(float(uv[0]),9),round(float(uv[1]),9))
            tangent_sum[key]=tangent_sum.get(key,np.zeros(3))+tangent
            bitangent_sum[key]=bitangent_sum.get(key,np.zeros(3))+bitangent
    output=np.zeros((mesh.corner_count,4),dtype=float)
    for loop,(vertex,uv,normal) in enumerate(zip(corner_vertices,corner_uv,corner_normals)):
        key=(int(vertex),round(float(uv[0]),9),round(float(uv[1]),9))
        tangent=tangent_sum.get(key)
        bitangent=bitangent_sum.get(key)
        if tangent is None or np.linalg.norm(tangent)<1e-12:
            reference=np.eye(3)[int(np.argmin(np.abs(normal)))]
            tangent=np.cross(reference,normal)
        tangent=tangent-normal*np.dot(normal,tangent)
        length=np.linalg.norm(tangent)
        if length<1e-12:
            raise GeometryError("Could not construct a stable tangent frame.")
        tangent/=length
        handedness=1.0 if bitangent is None or np.dot(np.cross(normal,tangent),bitangent)>=0 else -1.0
        output[loop,:3]=tangent
        output[loop,3]=handedness
    return output
