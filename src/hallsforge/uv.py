"""UV seam tagging, face-chart unwrapping, island discovery and packing."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency

_SEAM_ATTRIBUTE = "__hallsforge_uv_seam__"


def _corner_offsets(mesh):
    offsets=[]
    cursor=0
    for face in mesh.faces:
        offsets.append(cursor)
        cursor += len(face)
    return offsets


def _copy(mesh, *, corner_uvs=None, corner_attributes=None):
    return Mesh(mesh.vertices, mesh.faces, mesh.uvs,
                mesh.corner_uvs if corner_uvs is None else corner_uvs,
                mesh.vertex_attributes, mesh.face_attributes,
                mesh.corner_attributes if corner_attributes is None else corner_attributes)


def mark_uv_seams(mesh: Mesh, edges):
    """Mark undirected mesh edges as UV cuts without splitting geometric vertices."""
    adjacency=face_adjacency(mesh)
    selected=set()
    for raw in edges:
        if len(raw)!=2:
            raise GeometryError("Each UV seam must contain two vertex indices.")
        edge=tuple(sorted(map(int,raw)))
        if edge not in adjacency:
            raise GeometryError(f"UV seam edge {edge} is not part of the mesh.")
        selected.add(edge)
    flags=np.asarray(mesh.corner_attributes.get(_SEAM_ATTRIBUTE,
                       np.zeros(mesh.corner_count,dtype=bool)),dtype=bool).copy()
    offsets=_corner_offsets(mesh)
    for fi,face in enumerate(mesh.faces):
        for i,a in enumerate(face):
            b=face[(i+1)%len(face)]
            if (min(a,b),max(a,b)) in selected:
                flags[offsets[fi]+i]=True
    attributes=dict(mesh.corner_attributes)
    attributes[_SEAM_ATTRIBUTE]=flags
    return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,attributes)


def clear_uv_seams(mesh: Mesh, edges=None):
    """Clear all seam tags, or only the supplied edge tags."""
    if _SEAM_ATTRIBUTE not in mesh.corner_attributes:
        return mesh
    flags=np.asarray(mesh.corner_attributes[_SEAM_ATTRIBUTE],dtype=bool).copy()
    if edges is None:
        flags[:]=False
    else:
        selected={tuple(sorted(map(int,e))) for e in edges}
        offsets=_corner_offsets(mesh)
        for fi,face in enumerate(mesh.faces):
            for i,a in enumerate(face):
                b=face[(i+1)%len(face)]
                if (min(a,b),max(a,b)) in selected:
                    flags[offsets[fi]+i]=False
    attributes=dict(mesh.corner_attributes)
    attributes[_SEAM_ATTRIBUTE]=flags
    return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,attributes)


def _uv_at(mesh, face_index, local_index):
    offset=sum(len(f) for f in mesh.faces[:face_index])
    vertex=mesh.faces[face_index][local_index]
    if mesh.corner_uvs is not None:
        return mesh.corner_uvs[offset+local_index]
    if mesh.uvs is not None:
        return mesh.uvs[vertex]
    return None


def uv_islands(mesh: Mesh, tolerance=1e-6):
    """Return face-index components connected across uncut, UV-continuous edges."""
    if not np.isfinite(tolerance) or tolerance<0:
        raise GeometryError("UV island tolerance must be finite and non-negative.")
    adjacency=face_adjacency(mesh)
    flags=np.asarray(mesh.corner_attributes.get(_SEAM_ATTRIBUTE,
                       np.zeros(mesh.corner_count,dtype=bool)),dtype=bool)
    offsets=_corner_offsets(mesh)
    records={}
    for fi,face in enumerate(mesh.faces):
        for i,a in enumerate(face):
            b=face[(i+1)%len(face)]
            edge=(min(a,b),max(a,b))
            records.setdefault(edge,[]).append((fi,i,(i+1)%len(face),a,b,offsets[fi]+i))
    graph=[set() for _ in mesh.faces]
    for edge,faces in records.items():
        if len(faces)!=2:
            continue
        left,right=faces
        if flags[left[5]] or flags[right[5]]:
            continue
        continuous=True
        if mesh.corner_uvs is not None or mesh.uvs is not None:
            lmap={left[3]:_uv_at(mesh,left[0],left[1]),left[4]:_uv_at(mesh,left[0],left[2])}
            rmap={right[3]:_uv_at(mesh,right[0],right[1]),right[4]:_uv_at(mesh,right[0],right[2])}
            for vertex in edge:
                if not np.allclose(lmap[vertex],rmap[vertex],atol=tolerance,rtol=0):
                    continuous=False
                    break
        if continuous:
            graph[left[0]].add(right[0])
            graph[right[0]].add(left[0])
    groups=[]
    unseen=set(range(mesh.face_count))
    while unseen:
        seed=min(unseen)
        stack=[seed]; unseen.remove(seed); group=[]
        while stack:
            face=stack.pop(); group.append(face)
            for neighbor in graph[face]:
                if neighbor in unseen:
                    unseen.remove(neighbor); stack.append(neighbor)
        groups.append(tuple(sorted(group)))
    return tuple(groups)


def _project_face(points):
    points=np.asarray(points,dtype=float)
    centered=points-points.mean(axis=0)
    try:
        _,_,basis=np.linalg.svd(centered,full_matrices=False)
    except np.linalg.LinAlgError as exc:
        raise GeometryError("Could not compute a stable UV projection for a face.") from exc
    projected=centered @ basis[:2].T
    low,high=projected.min(axis=0),projected.max(axis=0)
    extent=high-low
    if np.any(extent<1e-12):
        raise GeometryError("Cannot unwrap a degenerate face.")
    return (projected-low)/extent


def unwrap_uv(mesh: Mesh, *, seams=None, padding=0.02):
    """Create independent planar face charts, then pack them into the unit UV square.

    This deterministic starter unwrap is intentionally face-based: it avoids
    distortion from pretending arbitrary curved surfaces are developable.
    Explicit seam tags are retained for later connected-chart unwrap methods.
    """
    if not np.isfinite(padding) or not 0<=padding<0.25:
        raise GeometryError("UV padding must be in [0, 0.25).")
    result=mesh if seams is None else mark_uv_seams(mesh,seams)
    result=mark_uv_seams(result,result.edges)
    chunks=[]
    for face in result.faces:
        chunks.append(_project_face(result.vertices[np.asarray(face)]))
    uv=np.vstack(chunks)
    result=_copy(result,corner_uvs=uv)
    return pack_uv_islands(result,padding=padding)


def pack_uv_islands(mesh: Mesh, padding=0.02, columns=None):
    """Pack existing UV islands into a non-overlapping regular grid in [0, 1]^2."""
    if mesh.corner_uvs is None:
        raise GeometryError("UV packing requires per-corner UV coordinates.")
    if not np.isfinite(padding) or not 0<=padding<0.25:
        raise GeometryError("UV padding must be in [0, 0.25).")
    islands=uv_islands(mesh)
    count=len(islands)
    if count==0:
        raise GeometryError("There are no UV islands to pack.")
    if columns is None:
        columns=int(np.ceil(np.sqrt(count)))
    if int(columns)!=columns or columns<1:
        raise GeometryError("UV packing columns must be a positive integer.")
    columns=min(int(columns),count)
    rows=int(np.ceil(count/columns))
    usable=1.0-2.0*padding
    cell_w=usable/columns
    cell_h=usable/rows
    offsets=_corner_offsets(mesh)
    packed=mesh.corner_uvs.copy()
    for index,faces in enumerate(islands):
        corner_ids=np.concatenate([np.arange(offsets[fi],offsets[fi]+len(mesh.faces[fi])) for fi in faces])
        values=packed[corner_ids]
        low,high=values.min(axis=0),values.max(axis=0)
        extent=high-low
        if np.any(extent<1e-12):
            raise GeometryError("A UV island has zero area and cannot be packed.")
        scale=min((cell_w-2*padding*cell_w)/extent[0],
                  (cell_h-2*padding*cell_h)/extent[1])
        col=index%columns
        row=index//columns
        origin=np.array([padding+col*cell_w+padding*cell_w,
                         padding+row*cell_h+padding*cell_h])
        used=extent*scale
        origin += (np.array([cell_w-2*padding*cell_w,
                             cell_h-2*padding*cell_h])-used)*0.5
        packed[corner_ids]=(values-low)*scale+origin
    return _copy(mesh,corner_uvs=packed)
