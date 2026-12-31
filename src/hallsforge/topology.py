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
    """Map sorted vertex-pair edges to the face indices that reference them."""
    adjacency={}
    for face_index,face in enumerate(mesh.faces):
        for a,b in zip(face,face[1:]+face[:1]):
            adjacency.setdefault((min(a,b),max(a,b)),[]).append(face_index)
    return adjacency


def triangulate_mesh(mesh: Mesh):
    return Mesh(mesh.vertices,mesh.triangulated_faces(),mesh.uvs)


def merge_vertices(mesh: Mesh, tolerance=1e-8):
    """Weld vertices sharing a quantized tolerance cell; discard collapsed faces."""
    if not np.isfinite(tolerance) or tolerance<=0: raise GeometryError("Weld tolerance must be positive and finite.")
    buckets={}; remap=np.empty(mesh.vertex_count,dtype=np.int64); points=[]; uv_groups=[]
    for i,point in enumerate(mesh.vertices):
        key=tuple(np.floor(point/tolerance+0.5).astype(np.int64))
        if key not in buckets:
            buckets[key]=len(points); points.append(point.copy()); uv_groups.append([])
        remap[i]=buckets[key]
        if mesh.uvs is not None: uv_groups[remap[i]].append(mesh.uvs[i])
    faces=[]
    for face in mesh.faces:
        mapped=tuple(int(remap[i]) for i in face)
        if len(set(mapped))>=3: faces.append(mapped)
    if not faces: raise GeometryError("Welding collapsed every face in the mesh.")
    uvs=None if mesh.uvs is None else np.asarray([np.mean(group,axis=0) for group in uv_groups])
    return Mesh(np.asarray(points),faces,uvs)


def remove_degenerate_faces(mesh: Mesh, area_epsilon=1e-12):
    if not np.isfinite(area_epsilon) or area_epsilon<0: raise GeometryError("Area epsilon must be finite and non-negative.")
    kept=[]
    for face in mesh.faces:
        try:
            points=mesh.vertices[np.asarray(face)]
            area=0.5*np.linalg.norm(np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0))
        except GeometryError:
            continue
        if area>area_epsilon: kept.append(face)
    if not kept: raise GeometryError("No non-degenerate faces remain.")
    return Mesh(mesh.vertices,kept,mesh.uvs)


def extrude_face(mesh: Mesh, face_index: int, distance: float):
    """Extrude a polygon face along its normal, replacing its old cap to keep a shell."""
    if int(face_index)!=face_index or not 0<=face_index<mesh.face_count:
        raise GeometryError("Face index is outside the mesh.")
    if not np.isfinite(distance) or abs(distance)<1e-12:
        raise GeometryError("Extrusion distance must be finite and non-zero.")
    face=mesh.faces[int(face_index)]; selected=mesh.vertices[np.asarray(face)]
    normal=_face_normal(selected)
    offset=normal/np.linalg.norm(normal)*float(distance)
    new_vertices=np.vstack((mesh.vertices,selected+offset))
    new_ids=list(range(mesh.vertex_count,mesh.vertex_count+len(face)))
    new_faces=[f for i,f in enumerate(mesh.faces) if i!=face_index]
    new_faces.append(tuple(new_ids))
    for i in range(len(face)):
        j=(i+1)%len(face)
        new_faces.append((face[i],face[j],new_ids[j],new_ids[i]))
    return Mesh(new_vertices,new_faces)
