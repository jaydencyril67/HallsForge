"""Nearest-surface barycentric transfer for mesh domains and UV seams."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh


def _sample_surface(source: Mesh,points,max_distance=None):
    if not isinstance(source,Mesh):
        raise TypeError("Source must be a HallsForge Mesh.")
    query=np.asarray(points,dtype=float)
    if query.ndim!=2 or query.shape[1]!=3 or not np.isfinite(query).all():
        raise GeometryError("Transfer sample points must be a finite (N, 3) array.")
    triangles=source.triangulated_faces()
    if len(triangles)==0:
        raise GeometryError("Cannot transfer data from a mesh without triangles.")
    try:
        import trimesh
        surface=trimesh.Trimesh(vertices=source.vertices,faces=triangles,process=False)
        closest,distances,triangle_ids=trimesh.proximity.closest_point_naive(surface,query)
    except Exception as exc:
        raise GeometryError(f"Nearest-surface lookup failed: {exc}") from exc
    if max_distance is not None:
        if not np.isfinite(max_distance) or max_distance<0:
            raise GeometryError("max_distance must be finite and non-negative.")
        if np.any(distances>max_distance):
            worst=float(np.max(distances))
            raise GeometryError(f"At least one target sample is {worst:g} units from the source surface.")
    tri_vertices=triangles[triangle_ids]
    a,b,c=(source.vertices[tri_vertices[:,i]] for i in range(3))
    v0=b-a
    v1=c-a
    v2=closest-a
    d00=np.einsum("ij,ij->i",v0,v0)
    d01=np.einsum("ij,ij->i",v0,v1)
    d11=np.einsum("ij,ij->i",v1,v1)
    d20=np.einsum("ij,ij->i",v2,v0)
    d21=np.einsum("ij,ij->i",v2,v1)
    denominator=d00*d11-d01*d01
    safe=np.abs(denominator)>1e-18
    v=np.zeros(len(query),dtype=float)
    w=np.zeros(len(query),dtype=float)
    v[safe]=(d11[safe]*d20[safe]-d01[safe]*d21[safe])/denominator[safe]
    w[safe]=(d00[safe]*d21[safe]-d01[safe]*d20[safe])/denominator[safe]
    weights=np.column_stack((1.0-v-w,v,w))
    weights=np.maximum(weights,0.0)
    totals=weights.sum(axis=1)
    weights/=np.maximum(totals[:,None],1e-15)
    return np.asarray(triangle_ids,dtype=np.int64),tri_vertices,weights


def _interpolate(values,indices,weights):
    data=np.asarray(values)
    samples=data[indices]
    if data.dtype.kind in "biuUS":
        return samples[np.arange(len(samples)),np.argmax(weights,axis=1)]
    return np.einsum("ni,ni...->n...",weights,samples)


def transfer_mesh_attributes(source: Mesh,target: Mesh,*,max_distance=None,
                              include_uvs=True,include_vertex_attributes=True,
                              include_face_attributes=True,
                              include_corner_attributes=True,
                              preserve_target_attributes=False):
    """Transfer source vertex/face/corner domains and UVs onto target topology.

    Vertex values use barycentric interpolation from the closest source triangle.
    Face-domain values use the closest source triangle at each target face centroid.
    Corner data is sampled independently at every target loop, preserving source
    UV discontinuities when the nearest source triangle identifies either side.
    Categorical arrays select the largest barycentric contributor.
    """
    if not isinstance(source,Mesh) or not isinstance(target,Mesh):
        raise TypeError("transfer_mesh_attributes expects source and target Mesh instances.")
    target_triangles=target.triangulated_faces()
    source_triangles=source.triangulated_faces()
    source_face_ids=np.repeat(np.arange(source.face_count),
                              [len(face)-2 for face in source.faces])
    source_loop_triangles=source.triangulated_corner_indices()

    vertex_tri_ids,vertex_indices,vertex_weights=_sample_surface(
        source,target.vertices,max_distance)
    vertex_uvs=None
    if include_uvs and source.uvs is not None:
        vertex_uvs=_interpolate(source.uvs,vertex_indices,vertex_weights)
    vertex_attributes={}
    if include_vertex_attributes:
        vertex_attributes={
            name:_interpolate(values,vertex_indices,vertex_weights)
            for name,values in source.vertex_attributes.items()
        }

    centers=np.asarray([
        np.mean(target.vertices[np.asarray(face)],axis=0)
        for face in target.faces
    ])
    face_tri_ids,_,_=_sample_surface(source,centers,max_distance)
    face_attributes={}
    if include_face_attributes:
        parent_faces=source_face_ids[face_tri_ids]
        face_attributes={
            name:np.asarray(values)[parent_faces]
            for name,values in source.face_attributes.items()
        }

    offsets=np.cumsum([0]+[len(face) for face in target.faces[:-1]]).tolist()
    target_corner_points=np.vstack([
        target.vertices[np.asarray(face)] for face in target.faces
    ])
    corner_tri_ids,_,corner_weights=_sample_surface(
        source,target_corner_points,max_distance)
    corner_ids=source_loop_triangles[corner_tri_ids]
    corner_uvs=None
    if include_uvs and source.corner_uvs is not None:
        corner_uvs=_interpolate(source.corner_uvs,corner_ids,corner_weights)
    corner_attributes={}
    if include_corner_attributes:
        corner_attributes={
            name:_interpolate(values,corner_ids,corner_weights)
            for name,values in source.corner_attributes.items()
        }

    if preserve_target_attributes:
        vertex_attributes={**target.vertex_attributes,**vertex_attributes}
        face_attributes={**target.face_attributes,**face_attributes}
        corner_attributes={**target.corner_attributes,**corner_attributes}
        if vertex_uvs is None:
            vertex_uvs=target.uvs
        if corner_uvs is None:
            corner_uvs=target.corner_uvs
    return Mesh(target.vertices,target.faces,vertex_uvs,corner_uvs,
                vertex_attributes,face_attributes,corner_attributes)
