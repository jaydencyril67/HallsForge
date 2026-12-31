"""Affine transform helpers and mesh transformation."""
import numpy as np
from .errors import GeometryError
from .mesh import Mesh


def _vector3(value,label):
    v=np.asarray(value,dtype=float)
    if v.shape!=(3,) or not np.isfinite(v).all(): raise GeometryError(f"{label} must be a finite 3D vector.")
    return v

def identity_matrix(): return np.eye(4,dtype=float)

def translation_matrix(offset):
    m=identity_matrix(); m[:3,3]=_vector3(offset,"Translation"); return m

def scale_matrix(scale):
    s=np.asarray(scale,dtype=float)
    if s.ndim==0: s=np.repeat(s,3)
    if s.shape!=(3,) or not np.isfinite(s).all() or np.any(np.abs(s)<1e-12):
        raise GeometryError("Scale must be a finite non-zero scalar or 3D vector.")
    m=identity_matrix(); m[0,0],m[1,1],m[2,2]=s; return m

def rotation_matrix(axis,angle):
    a=_vector3(axis,"Rotation axis"); length=np.linalg.norm(a)
    if length<1e-12 or not np.isfinite(angle): raise GeometryError("Rotation axis and angle are invalid.")
    x,y,z=a/length; c,s=np.cos(angle),np.sin(angle); C=1-c
    m=identity_matrix(); m[:3,:3]=[[c+x*x*C,x*y*C-z*s,x*z*C+y*s],
        [y*x*C+z*s,c+y*y*C,y*z*C-x*s],[z*x*C-y*s,z*y*C+x*s,c+z*z*C]]
    return m

def compose_transform(translation=(0,0,0),rotation=(0,0,0),scale=(1,1,1)):
    """Compose T @ Rz @ Ry @ Rx @ S; Euler rotations are radians."""
    t=_vector3(translation,"Translation"); r=_vector3(rotation,"Euler rotation")
    return translation_matrix(t) @ rotation_matrix((0,0,1),r[2]) @ rotation_matrix((0,1,0),r[1]) @ rotation_matrix((1,0,0),r[0]) @ scale_matrix(scale)

def validate_transform(matrix):
    m=np.asarray(matrix,dtype=float)
    if m.shape!=(4,4) or not np.isfinite(m).all() or not np.allclose(m[3],[0,0,0,1],atol=1e-10):
        raise GeometryError("Transform must be a finite affine 4x4 matrix.")
    if abs(np.linalg.det(m[:3,:3]))<1e-12: raise GeometryError("Transform must be invertible.")
    return m.copy()

def transform_mesh(mesh: Mesh,matrix):
    if not isinstance(mesh,Mesh): raise TypeError("transform_mesh expects a HallsForge Mesh.")
    m=validate_transform(matrix); points=np.column_stack((mesh.vertices,np.ones(mesh.vertex_count)))
    vertices=(m@points.T).T[:,:3]; faces=mesh.faces
    corner_uvs=mesh.corner_uvs; corner_attributes=dict(mesh.corner_attributes)
    if np.linalg.det(m[:3,:3])<0:
        faces=tuple(tuple(reversed(face)) for face in faces)
        offsets=np.cumsum([0]+[len(face) for face in mesh.faces])
        order=np.concatenate([np.arange(offsets[i+1]-1,offsets[i]-1,-1) for i in range(mesh.face_count)])
        if corner_uvs is not None: corner_uvs=corner_uvs[order]
        corner_attributes={k:v[order] for k,v in corner_attributes.items()}
    return Mesh(vertices,faces,mesh.uvs,corner_uvs,mesh.vertex_attributes,mesh.face_attributes,corner_attributes)
