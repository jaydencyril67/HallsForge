"""Per-domain mesh attribute and UV editing helpers."""
import numpy as np
from .errors import GeometryError
from .mesh import Mesh


def set_attribute(mesh: Mesh,name,values,domain="vertex"):
    if not isinstance(name,str) or not name.strip(): raise GeometryError("Attribute name must be non-empty.")
    domains={"vertex":"vertex_attributes","face":"face_attributes","corner":"corner_attributes"}
    if domain not in domains: raise GeometryError("Attribute domain must be vertex, face, or corner.")
    mapping=dict(getattr(mesh,domains[domain])); mapping[name]=np.asarray(values)
    return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mapping if domain=="vertex" else mesh.vertex_attributes,
                mapping if domain=="face" else mesh.face_attributes,
                mapping if domain=="corner" else mesh.corner_attributes)


def get_attribute(mesh: Mesh,name,domain="vertex"):
    domains={"vertex":"vertex_attributes","face":"face_attributes","corner":"corner_attributes"}
    if domain not in domains: raise GeometryError("Attribute domain must be vertex, face, or corner.")
    try: return getattr(mesh,domains[domain])[name].copy()
    except KeyError as exc: raise GeometryError(f"No {domain} attribute named {name!r}.") from exc


def remove_attribute(mesh: Mesh,name,domain="vertex"):
    domains={"vertex":"vertex_attributes","face":"face_attributes","corner":"corner_attributes"}
    if domain not in domains: raise GeometryError("Attribute domain must be vertex, face, or corner.")
    mapping=dict(getattr(mesh,domains[domain]))
    if name not in mapping: raise GeometryError(f"No {domain} attribute named {name!r}.")
    del mapping[name]
    return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mapping if domain=="vertex" else mesh.vertex_attributes,
                mapping if domain=="face" else mesh.face_attributes,
                mapping if domain=="corner" else mesh.corner_attributes)


def set_vertex_uvs(mesh: Mesh,uvs):
    uv=np.asarray(uvs,dtype=float)
    if uv.shape!=(mesh.vertex_count,2) or not np.isfinite(uv).all():
        raise GeometryError(f"Vertex UV array must have shape ({mesh.vertex_count}, 2).")
    return Mesh(mesh.vertices,mesh.faces,uv,mesh.corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)


def set_corner_uvs(mesh: Mesh,uvs):
    uv=np.asarray(uvs,dtype=float)
    if uv.shape!=(mesh.corner_count,2) or not np.isfinite(uv).all():
        raise GeometryError(f"Corner UV array must have shape ({mesh.corner_count}, 2).")
    return Mesh(mesh.vertices,mesh.faces,mesh.uvs,uv,
                mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)


def planar_uv_map(mesh: Mesh,axes=(0,1),per_face=False):
    """Create corner UVs by planar projection, optionally normalizing each face."""
    if not per_face:
        if len(axes)!=2 or any(int(a)!=a or a not in (0,1,2) for a in axes) or axes[0]==axes[1]:
            raise GeometryError("Projection axes must be two distinct coordinate axes in {0,1,2}.")
        points=mesh.vertices[:,list(axes)]; low,high=points.min(axis=0),points.max(axis=0)
        scale=np.where(high-low>1e-12,high-low,1.0)
        return set_corner_uvs(mesh,np.vstack([(mesh.vertices[np.asarray(face)][:,list(axes)]-low)/scale for face in mesh.faces]))
    chunks=[]
    for face in mesh.faces:
        p=mesh.vertices[np.asarray(face)]
        normal=np.sum(np.cross(p,np.roll(p,-1,axis=0)),axis=0)
        axis=int(np.argmax(np.abs(normal))); projected=np.delete(p,axis,axis=1)
        low,high=projected.min(axis=0),projected.max(axis=0); scale=np.where(high-low>1e-12,high-low,1.0)
        chunks.append((projected-low)/scale)
    return set_corner_uvs(mesh,np.vstack(chunks))
