"""Topology editing operations with interpolated mesh attributes."""
import numpy as np
from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency


def _cross2(a,b): return float(a[0]*b[1]-a[1]*b[0])
def _edge_key(a,b): return (min(int(a),int(b)),max(int(a),int(b)))


def _rebuild(mesh,vertices,faces,vertex_sources,face_sources,corner_sources):
    def interpolate(array,sources):
        if array is None: return None
        return np.asarray([array[a]*(1-t)+array[b]*t for a,b,t in sources])
    vertices=np.asarray(vertices,dtype=float)
    uvs=interpolate(mesh.uvs,vertex_sources)
    vattrs={k:interpolate(v,vertex_sources) for k,v in mesh.vertex_attributes.items()}
    fattrs={k:np.asarray(v)[np.asarray(face_sources)] for k,v in mesh.face_attributes.items()}
    cuvs=interpolate(mesh.corner_uvs,corner_sources)
    cattrs={k:interpolate(v,corner_sources) for k,v in mesh.corner_attributes.items()}
    return Mesh(vertices,faces,uvs,cuvs,vattrs,fattrs,cattrs)


def _original_sources(mesh):
    return ([(i,i,0.0) for i in range(mesh.vertex_count)],
            [(i,i,0.0) for i in range(mesh.corner_count)])


def _edge_parameter(value,edge):
    if isinstance(value,dict): value=value.get(edge,0.5)
    if not np.isfinite(value) or not 0.0<float(value)<1.0:
        raise GeometryError("Edge split parameters must be strictly between 0 and 1.")
    return float(value)


def move_vertices(mesh: Mesh,indices,offset):
    ids=np.asarray([indices] if np.isscalar(indices) else list(indices),dtype=int)
    if ids.ndim!=1 or len(ids)==0 or np.any(ids<0) or np.any(ids>=mesh.vertex_count):
        raise GeometryError("Vertex selection contains invalid indices or is empty.")
    if len(set(ids.tolist()))!=len(ids): raise GeometryError("Vertex selection contains duplicates.")
    delta=np.asarray(offset,dtype=float)
    if delta.shape!=(3,) or not np.isfinite(delta).all(): raise GeometryError("Vertex offset must be a finite 3D vector.")
    vertices=mesh.vertices.copy(); vertices[ids]+=delta
    return Mesh(vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)


def set_vertex_positions(mesh: Mesh,positions):
    if not isinstance(positions,dict) or not positions:
        raise GeometryError("Vertex positions must be a non-empty index-to-position mapping.")
    vertices=mesh.vertices.copy()
    for index,position in positions.items():
        if int(index)!=index or not 0<=int(index)<mesh.vertex_count: raise GeometryError(f"Invalid vertex index: {index}.")
        point=np.asarray(position,dtype=float)
        if point.shape!=(3,) or not np.isfinite(point).all(): raise GeometryError("Every vertex position must be a finite 3D vector.")
        vertices[int(index)]=point
    return Mesh(vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)


def split_edges(mesh: Mesh,edges,t=0.5):
    adjacency=face_adjacency(mesh); selected={}
    for raw in edges:
        if len(raw)!=2: raise GeometryError("Each selected edge must contain two vertex indices.")
        edge=_edge_key(*raw)
        if edge not in adjacency: raise GeometryError(f"Selected edge {edge} is not part of the mesh.")
        if edge not in selected: selected[edge]=_edge_parameter(t,edge)
    if not selected: raise GeometryError("At least one edge must be selected.")
    vertices=list(mesh.vertices.copy()); vertex_sources,_=_original_sources(mesh); edge_ids={}
    for edge,param in selected.items():
        a,b=edge; edge_ids[edge]=len(vertices)
        vertices.append(mesh.vertices[a]*(1-param)+mesh.vertices[b]*param)
        vertex_sources.append((a,b,param))
    faces=[]; face_sources=[]; corner_sources=[]; corner_offset=0
    for fi,face in enumerate(mesh.faces):
        out=[]
        for i,a in enumerate(face):
            j=(i+1)%len(face); b=face[j]
            cid,cid_next=corner_offset+i,corner_offset+j
            out.append(a); corner_sources.append((cid,cid,0.0))
            edge=_edge_key(a,b)
            if edge in edge_ids:
                local=selected[edge] if (a,b)==edge else 1-selected[edge]
                out.append(edge_ids[edge]); corner_sources.append((cid,cid_next,local))
        faces.append(tuple(out)); face_sources.append(fi); corner_offset+=len(face)
    return _rebuild(mesh,vertices,faces,vertex_sources,face_sources,corner_sources)


def loop_cut(mesh: Mesh,edge,t=0.5,face_index=None):
    """Cut a continuous quad strip across opposite edges, stopping at a boundary."""
    adjacency=face_adjacency(mesh); start=_edge_key(*edge)
    if start not in adjacency: raise GeometryError(f"Start edge {start} is not part of the mesh.")
    if len(adjacency[start])>2: raise GeometryError("Loop cut cannot cross non-manifold edges.")
    if face_index is None: current=adjacency[start][0]
    else:
        if face_index not in adjacency[start]: raise GeometryError("face_index must be incident to the start edge.")
        current=int(face_index)
    start_t=_edge_parameter(t,start)
    edge_params={start:start_t}; visited={}; entry=start; entry_canonical=start_t
    while True:
        if current in visited: raise GeometryError("Loop cut encountered a branching or self-intersecting quad strip.")
        face=mesh.faces[current]
        if len(face)!=4: raise GeometryError(f"Loop cut reached non-quad face {current}.")
        pos=next((i for i in range(4) if _edge_key(face[i],face[(i+1)%4])==entry),None)
        if pos is None: raise GeometryError("Loop cut strip lost its shared entry edge.")
        a,b,c,d=(face[(pos+k)%4] for k in range(4))
        local_t=entry_canonical if (a,b)==entry else 1-entry_canonical
        exit_edge=_edge_key(c,d); exit_local=1-local_t
        exit_canonical=exit_local if (c,d)==exit_edge else 1-exit_local
        if exit_edge in edge_params and abs(edge_params[exit_edge]-exit_canonical)>1e-8:
            raise GeometryError("Loop cut reached an edge with an incompatible split parameter.")
        edge_params[exit_edge]=exit_canonical
        visited[current]=(a,b,c,d,local_t,exit_local,entry,exit_edge)
        if exit_edge==start: break
        neighbors=adjacency[exit_edge]
        if len(neighbors)==1: break
        if len(neighbors)!=2: raise GeometryError("Loop cut reached a non-manifold edge.")
        nxt=neighbors[0] if neighbors[1]==current else neighbors[1]
        if nxt in visited: raise GeometryError("Loop cut strip closed through an unexpected face.")
        current,entry,entry_canonical=nxt,exit_edge,exit_canonical
    vertices=list(mesh.vertices.copy()); vertex_sources,_=_original_sources(mesh); edge_ids={}
    for edge_key,param in edge_params.items():
        a,b=edge_key; edge_ids[edge_key]=len(vertices)
        vertices.append(mesh.vertices[a]*(1-param)+mesh.vertices[b]*param)
        vertex_sources.append((a,b,param))
    faces=[]; face_sources=[]; corner_sources=[]; offset=0
    for fi,face in enumerate(mesh.faces):
        if fi not in visited:
            faces.append(face); face_sources.append(fi)
            corner_sources.extend((offset+i,offset+i,0.0) for i in range(len(face)))
        else:
            a,b,c,d,lt,rt,entry_edge,exit_edge=visited[fi]
            pentry,pexit=edge_ids[entry_edge],edge_ids[exit_edge]
            ca,cb,cc,cd=(offset+face.index(v) for v in (a,b,c,d))
            ce,cx=(ca,cb,lt),(cc,cd,rt)
            faces.extend(((a,pentry,pexit,d),(pentry,b,c,pexit)))
            face_sources.extend((fi,fi))
            corner_sources.extend(((ca,ca,0.0),ce,cx,(cd,cd,0.0),
                                   ce,(cb,cb,0.0),(cc,cc,0.0),cx))
        offset+=len(face)
    return _rebuild(mesh,vertices,faces,vertex_sources,face_sources,corner_sources)


def inset_faces(mesh: Mesh,face_indices,thickness: float,depth: float=0.0):
    """Inset selected planar polygon faces; positive depth recesses along -normal."""
    if not np.isfinite(thickness) or thickness<=0: raise GeometryError("Inset thickness must be positive and finite.")
    if not np.isfinite(depth) or depth<0: raise GeometryError("Inset depth must be finite and non-negative.")
    raw=[face_indices] if np.isscalar(face_indices) else list(face_indices)
    ids=[int(x) for x in raw]
    if not ids or len(set(ids))!=len(ids) or any(x<0 or x>=mesh.face_count for x in ids):
        raise GeometryError("Inset face selection is empty, duplicated, or invalid.")
    selected=set(ids); vertices=list(mesh.vertices.copy()); vertex_sources,_=_original_sources(mesh)
    faces=[]; face_sources=[]; corner_sources=[]; offset=0
    for fi,face in enumerate(mesh.faces):
        if fi not in selected:
            faces.append(face); face_sources.append(fi)
            corner_sources.extend((offset+i,offset+i,0.0) for i in range(len(face)))
            offset+=len(face); continue
        points=mesh.vertices[np.asarray(face)]
        normal=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0); norm=np.linalg.norm(normal)
        if norm<1e-12: raise GeometryError(f"Cannot inset degenerate face {fi}.")
        normal/=norm
        u=points[1]-points[0]; u/=np.linalg.norm(u); v=np.cross(normal,u)
        projected=np.column_stack(((points-points[0])@u,(points-points[0])@v))
        area=sum(_cross2(projected[i],projected[(i+1)%len(face)]) for i in range(len(face)))
        if abs(area)<1e-12: raise GeometryError(f"Cannot inset zero-area face {fi}.")
        orient=1.0 if area>0 else -1.0; shifted=[]; directions=[]
        for i in range(len(face)):
            a,b=projected[i],projected[(i+1)%len(face)]; direction=b-a; length=np.linalg.norm(direction)
            if length<1e-12: raise GeometryError(f"Face {fi} contains a zero-length edge.")
            inward=orient*np.array([-direction[1],direction[0]])/length
            shifted.append(a+thickness*inward); directions.append(direction)
        inset_2d=[]
        for i in range(len(face)):
            prev=(i-1)%len(face); p,r=shifted[prev],directions[prev]; q,s=shifted[i],directions[i]
            denom=_cross2(r,s)
            if abs(denom)<1e-10: raise GeometryError("Inset encountered parallel adjacent edges.")
            inset_2d.append(p+(_cross2(q-p,s)/denom)*r)
        inset_2d=np.asarray(inset_2d)
        if np.any(np.linalg.norm(inset_2d-projected,axis=1)>10*max(np.ptp(projected,axis=0))):
            raise GeometryError("Inset thickness is too large for the selected face.")
        inner_points=points[0]+inset_2d[:,0,None]*u+inset_2d[:,1,None]*v-depth*normal
        first=len(vertices); vertices.extend(inner_points)
        vertex_sources.extend((vid,vid,0.0) for vid in face)
        inner=tuple(range(first,first+len(face)))
        for i in range(len(face)):
            j=(i+1)%len(face)
            faces.append((face[i],face[j],inner[j],inner[i])); face_sources.append(fi)
            corner_sources.extend(((offset+i,offset+j,0.0),(offset+j,offset+j,0.0),
                                   (offset+j,offset+j,0.0),(offset+i,offset+i,0.0)))
        faces.append(inner); face_sources.append(fi)
        corner_sources.extend((offset+i,offset+i,0.0) for i in range(len(face)))
        offset+=len(face)
    return _rebuild(mesh,vertices,faces,vertex_sources,face_sources,corner_sources)
