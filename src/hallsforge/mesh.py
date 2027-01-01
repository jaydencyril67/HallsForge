"""Polygon mesh data, topology queries, and triangulation."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Sequence, Mapping
import numpy as np
from .errors import GeometryError


def _cross2(a,b,c):
    ab,ac=b-a,c-a
    return float(ab[0]*ac[1]-ab[1]*ac[0])


def _triangulate(vertices,face):
    if len(face)==3: return [face]
    points=vertices[np.asarray(face)]
    normal=sum((np.cross(a,b) for a,b in zip(points,np.roll(points,-1,axis=0))),np.zeros(3))
    axis=int(np.argmax(np.abs(normal)))
    if np.linalg.norm(normal)<1e-12: raise GeometryError("Cannot triangulate a degenerate polygon.")
    p=np.delete(points,axis,axis=1)
    area=sum(p[i,0]*p[(i+1)%len(p),1]-p[(i+1)%len(p),0]*p[i,1] for i in range(len(p)))
    if abs(float(area))<1e-12: raise GeometryError("Cannot triangulate a zero-area polygon.")
    orient,remaining,triangles=(1.0 if area>0 else -1.0),list(range(len(face))),[]
    eps,guard=1e-12,len(face)*len(face)

    # Convex n-gons do not need iterative ear clipping. A winding-preserving
    # fan is valid for every strictly convex projected polygon and avoids the
    # repeated candidate/point-in-triangle scans used by the general path.
    previous=np.roll(p,1,axis=0)
    following=np.roll(p,-1,axis=0)
    turns=np.asarray([
        _cross2(previous[i],p[i],following[i])
        for i in range(len(face))
    ],dtype=float)
    strictly_convex = bool(np.all(orient * turns > eps))
    if strictly_convex:
        # Also verify the global half-plane condition. Consistent local turns
        # alone can misclassify a self-intersecting star polygon as convex.
        for index in range(len(face)):
            edge = p[(index + 1) % len(face)] - p[index]
            relative = p - p[index]
            sides = edge[0] * relative[:, 1] - edge[1] * relative[:, 0]
            if np.any(orient * sides < -eps):
                strictly_convex = False
                break
    if strictly_convex:
        return [
            (face[0],face[index],face[index+1])
            for index in range(1,len(face)-1)
        ]

    while len(remaining)>3 and guard:
        guard-=1; found=False
        for pos,cur in enumerate(remaining):
            prev,nxt=remaining[pos-1],remaining[(pos+1)%len(remaining)]
            a,b,c=p[prev],p[cur],p[nxt]
            if orient*_cross2(a,b,c)<=eps: continue
            inside=False
            for candidate in remaining:
                if candidate in (prev,cur,nxt): continue
                q=p[candidate]
                tests=(orient*_cross2(a,b,q),orient*_cross2(b,c,q),orient*_cross2(c,a,q))
                if min(tests)>=-eps: inside=True; break
            if inside: continue
            triangles.append((face[prev],face[cur],face[nxt]))
            del remaining[pos]; found=True; break
        if not found: raise GeometryError("Polygon triangulation failed; check for self-intersection or non-planarity.")
    if len(remaining)!=3: raise GeometryError("Polygon triangulation did not converge.")
    triangles.append(tuple(face[i] for i in remaining))
    return triangles


def _attribute_map(values,expected,domain):
    result={}
    if values is None: return result
    if not isinstance(values,Mapping): raise GeometryError(f"{domain} attributes must be a mapping.")
    for name,data in values.items():
        if not isinstance(name,str) or not name.strip(): raise GeometryError("Attribute names must be non-empty strings.")
        array=np.asarray(data)
        if array.ndim<1 or array.shape[0]!=expected or array.dtype.kind=="O":
            raise GeometryError(f"{domain} attribute {name!r} must have first dimension {expected} and no object dtype.")
        if array.dtype.kind in "fc" and not np.isfinite(array).all():
            raise GeometryError(f"{domain} attribute {name!r} contains non-finite values.")
        result[name]=array.copy()
    return result


@dataclass(slots=True)
class Mesh:
    """Polygon mesh with per-vertex, per-face and per-corner data.

    uvs is legacy per-vertex UV data. corner_uvs stores a separate UV for every
    polygon loop and supports UV seams without duplicating geometric vertices.
    """
    vertices: np.ndarray
    faces: Sequence[Sequence[int]]
    uvs: np.ndarray | None = None
    corner_uvs: np.ndarray | None = None
    vertex_attributes: Mapping[str,np.ndarray] = field(default_factory=dict)
    face_attributes: Mapping[str,np.ndarray] = field(default_factory=dict)
    corner_attributes: Mapping[str,np.ndarray] = field(default_factory=dict)

    def __post_init__(self):
        v=np.asarray(self.vertices,dtype=np.float64)
        if v.ndim!=2 or v.shape[1]!=3 or len(v)<3 or not np.isfinite(v).all():
            raise GeometryError("Vertices must be a finite (N, 3) array with N >= 3.")
        self.vertices=v.copy()
        normalized=[]
        for raw in self.faces:
            face=[]
            for value in raw:
                integer=int(value)
                if integer!=value or integer<0 or integer>=len(v): raise GeometryError("Face indices must be valid integers.")
                face.append(integer)
            if len(face)<3 or len(set(face))<3: raise GeometryError("Each face needs at least three distinct vertices.")
            normalized.append(tuple(face))
        if not normalized: raise GeometryError("A mesh must contain at least one face.")
        self.faces=tuple(normalized)
        corners=sum(map(len,self.faces))
        if self.uvs is not None:
            uv=np.asarray(self.uvs,dtype=np.float64)
            if uv.shape!=(len(v),2) or not np.isfinite(uv).all(): raise GeometryError("UVs must be a finite (N, 2) per-vertex array.")
            self.uvs=uv.copy()
        if self.corner_uvs is not None:
            uv=np.asarray(self.corner_uvs,dtype=np.float64)
            if uv.shape!=(corners,2) or not np.isfinite(uv).all(): raise GeometryError(f"Corner UVs must be a finite ({corners}, 2) array.")
            self.corner_uvs=uv.copy()
        self.vertex_attributes=_attribute_map(self.vertex_attributes,len(v),"Vertex")
        self.face_attributes=_attribute_map(self.face_attributes,len(self.faces),"Face")
        self.corner_attributes=_attribute_map(self.corner_attributes,corners,"Corner")

    @property
    def vertex_count(self): return len(self.vertices)
    @property
    def face_count(self): return len(self.faces)
    @property
    def corner_count(self): return sum(map(len,self.faces))

    @property
    def edges(self):
        """Return sorted unique undirected edges using vectorized face-loop assembly."""
        directed=np.concatenate([
            np.column_stack((
                np.asarray(face,dtype=np.int64),
                np.roll(np.asarray(face,dtype=np.int64),-1),
            ))
            for face in self.faces
        ],axis=0)
        return np.unique(np.sort(directed,axis=1),axis=0)

    @property
    def bounds(self): return self.vertices.min(axis=0),self.vertices.max(axis=0)

    def triangulated_faces(self):
        tris=[tri for face in self.faces for tri in _triangulate(self.vertices,face)]
        return np.asarray(tris,dtype=np.int64).reshape((-1,3))

    def triangulated_corner_indices(self):
        result=[]; offset=0
        for face in self.faces:
            by_vertex={vertex:offset+i for i,vertex in enumerate(face)}
            result.extend(tuple(by_vertex[v] for v in tri) for tri in _triangulate(self.vertices,face))
            offset+=len(face)
        return np.asarray(result,dtype=np.int64).reshape((-1,3))

    @property
    def surface_area(self):
        f=self.triangulated_faces()
        a,b,c=(self.vertices[f[:,i]] for i in range(3))
        return float(0.5*np.linalg.norm(np.cross(b-a,c-a),axis=1).sum())

    @classmethod
    def cube(cls,size: float | Sequence[float]=1.0,center: Sequence[float]=(0,0,0)):
        dims=np.asarray(size,dtype=float)
        if dims.ndim==0: dims=np.repeat(dims,3)
        center=np.asarray(center,dtype=float)
        if dims.shape!=(3,) or center.shape!=(3,) or not np.isfinite(dims).all() or not np.isfinite(center).all() or np.any(dims<=0):
            raise GeometryError("Cube size must be positive and size/center must be finite 3D values.")
        lo,hi=center-dims/2,center+dims/2
        x0,y0,z0=lo; x1,y1,z1=hi
        v=[[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],
           [x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]]
        f=[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
        return cls(np.asarray(v),f)
