"""Polygon topology inspection and non-destructive edit operations."""
import numpy as np
from .errors import GeometryError
from .mesh import Mesh


def _face_normal(points):
    points=np.asarray(points,dtype=float)
    normal=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
    length=np.linalg.norm(normal)
    if not np.isfinite(length) or length<1e-12: raise GeometryError("Face has no stable normal.")
    return normal/length


def face_adjacency(mesh: Mesh):
    adjacency={}
    for face_index,face in enumerate(mesh.faces):
        for a,b in zip(face,face[1:]+face[:1]):
            adjacency.setdefault((min(a,b),max(a,b)),[]).append(face_index)
    return adjacency


def triangulate_mesh(mesh: Mesh):
    triangles=mesh.triangulated_faces(); corner_ids=mesh.triangulated_corner_indices()
    face_sources=np.repeat(np.arange(mesh.face_count),[len(face)-2 for face in mesh.faces])
    corner_attrs={k:v[corner_ids.reshape(-1)] for k,v in mesh.corner_attributes.items()}
    corner_uvs=None if mesh.corner_uvs is None else mesh.corner_uvs[corner_ids.reshape(-1)]
    return Mesh(mesh.vertices,triangles,mesh.uvs,corner_uvs,mesh.vertex_attributes,
                {k:v[face_sources] for k,v in mesh.face_attributes.items()},corner_attrs)


def merge_vertices(mesh: Mesh,tolerance=1e-8):
    if not np.isfinite(tolerance) or tolerance<=0: raise GeometryError("Weld tolerance must be positive and finite.")
    buckets={}; remap=np.empty(mesh.vertex_count,dtype=np.int64); points=[]; groups=[]
    for i,point in enumerate(mesh.vertices):
        key=tuple(np.floor(point/tolerance+0.5).astype(np.int64))
        if key not in buckets: buckets[key]=len(points); points.append(point.copy()); groups.append([])
        remap[i]=buckets[key]; groups[remap[i]].append(i)
    faces=[]
    for face in mesh.faces:
        mapped=tuple(int(remap[i]) for i in face)
        if len(set(mapped))>=3: faces.append(mapped)
    if not faces: raise GeometryError("Welding collapsed every face in the mesh.")
    vertex_attrs={k:np.asarray([np.mean(v[g],axis=0) for g in groups]) for k,v in mesh.vertex_attributes.items()}
    uvs=None if mesh.uvs is None else np.asarray([np.mean(mesh.uvs[g],axis=0) for g in groups])
    return Mesh(np.asarray(points),faces,uvs,mesh.corner_uvs,vertex_attrs,
                mesh.face_attributes,mesh.corner_attributes)


def remove_degenerate_faces(mesh: Mesh,area_epsilon=1e-12):
    if not np.isfinite(area_epsilon) or area_epsilon<0: raise GeometryError("Area epsilon must be finite and non-negative.")
    kept=[]
    for index,face in enumerate(mesh.faces):
        points=mesh.vertices[np.asarray(face)]
        area=0.5*np.linalg.norm(np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0))
        if area>area_epsilon: kept.append(index)
    if not kept: raise GeometryError("No non-degenerate faces remain.")
    faces=[mesh.faces[i] for i in kept]
    corner_ids=np.concatenate([np.arange(sum(len(f) for f in mesh.faces[:i]),sum(len(f) for f in mesh.faces[:i+1])) for i in kept])
    corner_uvs=None if mesh.corner_uvs is None else mesh.corner_uvs[corner_ids]
    return Mesh(mesh.vertices,faces,mesh.uvs,corner_uvs,mesh.vertex_attributes,
                {k:v[kept] for k,v in mesh.face_attributes.items()},
                {k:v[corner_ids] for k,v in mesh.corner_attributes.items()})


def extrude_face(mesh: Mesh,face_index: int,distance: float):
    if int(face_index)!=face_index or not 0<=face_index<mesh.face_count:
        raise GeometryError("Face index is outside the mesh.")
    if not np.isfinite(distance) or abs(distance)<1e-12: raise GeometryError("Extrusion distance must be finite and non-zero.")
    face=mesh.faces[int(face_index)]; selected=mesh.vertices[np.asarray(face)]
    normal=_face_normal(selected); offset=normal*float(distance)
    new_vertices=np.vstack((mesh.vertices,selected+offset)); new_ids=list(range(mesh.vertex_count,mesh.vertex_count+len(face)))
    new_faces=[f for i,f in enumerate(mesh.faces) if i!=face_index]; new_faces.append(tuple(new_ids))
    for i in range(len(face)):
        j=(i+1)%len(face); new_faces.append((face[i],face[j],new_ids[j],new_ids[i]))
    return Mesh(new_vertices,new_faces)
