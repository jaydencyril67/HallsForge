"""Geometric normals and UV-derived tangent frames for polygon meshes."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency


def compute_face_normals(mesh: Mesh):
    """Return one normalized, winding-aware normal for each polygon face."""
    normals=[]
    for index,face in enumerate(mesh.faces):
        points=mesh.vertices[np.asarray(face)]
        area_vector=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
        length=np.linalg.norm(area_vector)
        if length<1e-12:
            raise GeometryError(f"Face {index} is degenerate and has no stable normal.")
        normals.append(area_vector/length)
    return np.asarray(normals,dtype=float)


def compute_vertex_normals(mesh: Mesh):
    """Return area-weighted smooth normals, one per geometric vertex."""
    accum=np.zeros((mesh.vertex_count,3),dtype=float)
    for face in mesh.faces:
        points=mesh.vertices[np.asarray(face)]
        area_vector=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
        for vertex in face:
            accum[vertex]+=area_vector
    lengths=np.linalg.norm(accum,axis=1)
    if np.any(lengths<1e-12):
        raise GeometryError("At least one vertex has no stable accumulated normal.")
    return accum/lengths[:,None]


def compute_corner_normals(mesh: Mesh, *, sharp_edges=None, split_angle_degrees=60.0):
    """Return per-corner normals, splitting smoothing across sharp edges/angles."""
    if not np.isfinite(split_angle_degrees) or not 0<=split_angle_degrees<=180:
        raise GeometryError("Normal split angle must be in [0, 180] degrees.")
    face_normals=compute_face_normals(mesh)
    adjacency=face_adjacency(mesh)
    sharp=set() if sharp_edges is None else {tuple(sorted(map(int,e))) for e in sharp_edges}
    for edge in sharp:
        if edge not in adjacency:
            raise GeometryError(f"Sharp edge {edge} is not part of the mesh.")
    threshold=np.cos(np.deg2rad(split_angle_degrees))
    incident=[[] for _ in range(mesh.vertex_count)]
    for fi,face in enumerate(mesh.faces):
        for vertex in face:
            incident[vertex].append(fi)
    result=np.zeros((mesh.corner_count,3),dtype=float)
    offset=0
    for fi,face in enumerate(mesh.faces):
        for local,vertex in enumerate(face):
            candidates=set(incident[vertex])
            stack=[fi]
            visited={fi}
            while stack:
                current=stack.pop()
                current_face=mesh.faces[current]
                for a,b in zip(current_face,current_face[1:]+current_face[:1]):
                    if vertex not in (a,b):
                        continue
                    edge=(min(a,b),max(a,b))
                    if edge in sharp:
                        continue
                    for neighbor in adjacency[edge]:
                        if (neighbor in candidates and neighbor not in visited and
                                float(np.dot(face_normals[current],face_normals[neighbor]))>=threshold-1e-10):
                            visited.add(neighbor)
                            stack.append(neighbor)
            weighted=np.zeros(3,dtype=float)
            for source in visited:
                points=mesh.vertices[np.asarray(mesh.faces[source])]
                weighted+=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
            length=np.linalg.norm(weighted)
            if length<1e-12:
                raise GeometryError("Could not compute a stable corner normal.")
            result[offset+local]=weighted/length
        offset+=len(face)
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
