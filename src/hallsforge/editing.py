"""Topology editing operations with interpolated mesh attributes."""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency


def _cross2(a,b):
    return float(a[0]*b[1]-a[1]*b[0])


def _edge_key(a,b):
    return (min(int(a),int(b)),max(int(a),int(b)))


def _blend(array,a,b,t):
    if array.dtype.kind in "biuUS":
        return array[a] if t<0.5 else array[b]
    return array[a]*(1.0-t)+array[b]*t


def _interpolate(array,sources):
    if array is None:
        return None
    return np.asarray([_blend(array,a,b,t) for a,b,t in sources])


def _rebuild(mesh,vertices,faces,vertex_sources,face_sources,corner_sources):
    vertices=np.asarray(vertices,dtype=float)
    uvs=_interpolate(mesh.uvs,vertex_sources)
    vattrs={k:_interpolate(v,vertex_sources) for k,v in mesh.vertex_attributes.items()}
    fattrs={k:np.asarray(v)[np.asarray(face_sources)] for k,v in mesh.face_attributes.items()}
    cuvs=_interpolate(mesh.corner_uvs,corner_sources)
    cattrs={k:_interpolate(v,corner_sources) for k,v in mesh.corner_attributes.items()}
    return Mesh(vertices,faces,uvs,cuvs,vattrs,fattrs,cattrs)


def _original_sources(mesh):
    return ([(i,i,0.0) for i in range(mesh.vertex_count)],
            [(i,i,0.0) for i in range(mesh.corner_count)])


def _edge_parameter(value,edge):
    if isinstance(value,dict):
        value=value.get(edge,0.5)
    if not np.isfinite(value) or not 0.0<float(value)<1.0:
        raise GeometryError("Edge split parameters must be strictly between 0 and 1.")
    return float(value)


def move_vertices(mesh: Mesh,indices,offset):
    raw=[indices] if np.isscalar(indices) else list(indices)
    if any(int(i)!=i for i in raw):
        raise GeometryError("Vertex selection indices must be integers.")
    ids=np.asarray(raw,dtype=int)
    if ids.ndim!=1 or len(ids)==0 or np.any(ids<0) or np.any(ids>=mesh.vertex_count):
        raise GeometryError("Vertex selection contains invalid indices or is empty.")
    if len(set(ids.tolist()))!=len(ids):
        raise GeometryError("Vertex selection contains duplicates.")
    delta=np.asarray(offset,dtype=float)
    if delta.shape!=(3,) or not np.isfinite(delta).all():
        raise GeometryError("Vertex offset must be a finite 3D vector.")
    vertices=mesh.vertices.copy()
    vertices[ids]+=delta
    return Mesh(vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)


def set_vertex_positions(mesh: Mesh,positions):
    if not isinstance(positions,dict) or not positions:
        raise GeometryError("Vertex positions must be a non-empty index-to-position mapping.")
    vertices=mesh.vertices.copy()
    for index,position in positions.items():
        if int(index)!=index or not 0<=int(index)<mesh.vertex_count:
            raise GeometryError(f"Invalid vertex index: {index}.")
        point=np.asarray(position,dtype=float)
        if point.shape!=(3,) or not np.isfinite(point).all():
            raise GeometryError("Every vertex position must be a finite 3D vector.")
        vertices[int(index)]=point
    return Mesh(vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)


def snap_vertices(mesh: Mesh,indices,targets,max_distance=None):
    """Snap selected vertices to their nearest point in another mesh or point array."""
    raw=[indices] if np.isscalar(indices) else list(indices)
    if any(int(i)!=i for i in raw):
        raise GeometryError("Vertex selection indices must be integers.")
    ids=np.asarray(raw,dtype=int)
    if ids.ndim!=1 or len(ids)==0 or np.any(ids<0) or np.any(ids>=mesh.vertex_count):
        raise GeometryError("Vertex selection contains invalid indices or is empty.")
    if len(set(ids.tolist()))!=len(ids):
        raise GeometryError("Vertex selection contains duplicates.")
    points=targets.vertices if isinstance(targets,Mesh) else np.asarray(targets,dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)==0 or not np.isfinite(points).all():
        raise GeometryError("Snap targets must be a non-empty finite (N, 3) point array or Mesh.")
    if max_distance is not None and (not np.isfinite(max_distance) or max_distance<0):
        raise GeometryError("Maximum snap distance must be finite and non-negative.")
    vertices=mesh.vertices.copy()
    for index in ids:
        distances=np.linalg.norm(points-vertices[index],axis=1)
        target=int(np.argmin(distances))
        if max_distance is not None and distances[target]>max_distance:
            raise GeometryError(f"Vertex {index} is farther than max_distance from every snap target.")
        vertices[index]=points[target]
    return Mesh(vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)


def split_edges(mesh: Mesh,edges,t=0.5):
    adjacency=face_adjacency(mesh)
    selected={}
    for raw in edges:
        if len(raw)!=2:
            raise GeometryError("Each selected edge must contain two vertex indices.")
        edge=_edge_key(*raw)
        if edge not in adjacency:
            raise GeometryError(f"Selected edge {edge} is not part of the mesh.")
        if edge not in selected:
            selected[edge]=_edge_parameter(t,edge)
    if not selected:
        raise GeometryError("At least one edge must be selected.")
    vertices=list(mesh.vertices.copy())
    vertex_sources,_=_original_sources(mesh)
    edge_ids={}
    for edge,param in selected.items():
        a,b=edge
        edge_ids[edge]=len(vertices)
        vertices.append(mesh.vertices[a]*(1-param)+mesh.vertices[b]*param)
        vertex_sources.append((a,b,param))
    faces=[]
    face_sources=[]
    corner_sources=[]
    corner_offset=0
    for fi,face in enumerate(mesh.faces):
        out=[]
        for i,a in enumerate(face):
            j=(i+1)%len(face)
            b=face[j]
            cid,cid_next=corner_offset+i,corner_offset+j
            out.append(a)
            corner_sources.append((cid,cid,0.0))
            edge=_edge_key(a,b)
            if edge in edge_ids:
                local=selected[edge] if (a,b)==edge else 1-selected[edge]
                out.append(edge_ids[edge])
                corner_sources.append((cid,cid_next,local))
        faces.append(tuple(out))
        face_sources.append(fi)
        corner_offset+=len(face)
    return _rebuild(mesh,vertices,faces,vertex_sources,face_sources,corner_sources)


def loop_cut(mesh: Mesh,edge,t=0.5,face_index=None):
    """Cut a continuous quad strip across opposite edges, stopping at a boundary."""
    adjacency=face_adjacency(mesh)
    start=_edge_key(*edge)
    if start not in adjacency:
        raise GeometryError(f"Start edge {start} is not part of the mesh.")
    if len(adjacency[start])>2:
        raise GeometryError("Loop cut cannot cross non-manifold edges.")
    if face_index is None:
        current=adjacency[start][0]
    else:
        if face_index not in adjacency[start]:
            raise GeometryError("face_index must be incident to the start edge.")
        current=int(face_index)
    start_t=_edge_parameter(t,start)
    edge_params={start:start_t}
    visited={}
    entry=start
    entry_canonical=start_t
    while True:
        if current in visited:
            raise GeometryError("Loop cut encountered a branching or self-intersecting quad strip.")
        face=mesh.faces[current]
        if len(face)!=4:
            raise GeometryError(f"Loop cut reached non-quad face {current}.")
        pos=next((i for i in range(4) if _edge_key(face[i],face[(i+1)%4])==entry),None)
        if pos is None:
            raise GeometryError("Loop cut strip lost its shared entry edge.")
        a,b,c,d=(face[(pos+k)%4] for k in range(4))
        local_t=entry_canonical if (a,b)==entry else 1-entry_canonical
        exit_edge=_edge_key(c,d)
        exit_local=1-local_t
        exit_canonical=exit_local if (c,d)==exit_edge else 1-exit_local
        if exit_edge in edge_params and abs(edge_params[exit_edge]-exit_canonical)>1e-8:
            raise GeometryError("Loop cut reached an edge with an incompatible split parameter.")
        edge_params[exit_edge]=exit_canonical
        visited[current]=(a,b,c,d,local_t,exit_local,entry,exit_edge)
        if exit_edge==start:
            break
        neighbors=adjacency[exit_edge]
        if len(neighbors)==1:
            break
        if len(neighbors)!=2:
            raise GeometryError("Loop cut reached a non-manifold edge.")
        nxt=neighbors[0] if neighbors[1]==current else neighbors[1]
        if nxt in visited:
            raise GeometryError("Loop cut strip closed through an unexpected face.")
        current,entry,entry_canonical=nxt,exit_edge,exit_canonical
    vertices=list(mesh.vertices.copy())
    vertex_sources,_=_original_sources(mesh)
    edge_ids={}
    for edge_key,param in edge_params.items():
        a,b=edge_key
        edge_ids[edge_key]=len(vertices)
        vertices.append(mesh.vertices[a]*(1-param)+mesh.vertices[b]*param)
        vertex_sources.append((a,b,param))
    faces=[]
    face_sources=[]
    corner_sources=[]
    offset=0
    for fi,face in enumerate(mesh.faces):
        if fi not in visited:
            faces.append(face)
            face_sources.append(fi)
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


def _cross_segments(a,b,c,d,epsilon=1e-10):
    def orient(p,q,r):
        return _cross2(q-p,r-p)
    o1,o2,o3,o4=orient(a,b,c),orient(a,b,d),orient(c,d,a),orient(c,d,b)
    return (o1*o2 < -epsilon and o3*o4 < -epsilon)


def _simple_polygon(points):
    count=len(points)
    for i in range(count):
        a,b=points[i],points[(i+1)%count]
        for j in range(i+1,count):
            if j in (i,(i+1)%count) or (j+1)%count in (i,(i+1)%count):
                continue
            c,d=points[j],points[(j+1)%count]
            if _cross_segments(a,b,c,d):
                return False
    return True


def _inside_polygon(point,polygon):
    x,y=point
    inside=False
    for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
        if ((a[1]>y)!=(b[1]>y)):
            cross=a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1])
            if x<cross:
                inside=not inside
    return inside

def _point_segment_distance(point,a,b):
    direction=b-a
    denominator=float(np.dot(direction,direction))
    if denominator<1e-20:
        return float(np.linalg.norm(point-a))
    t=float(np.clip(np.dot(point-a,direction)/denominator,0.0,1.0))
    return float(np.linalg.norm(point-(a+t*direction)))


def inset_faces(mesh: Mesh,face_indices,thickness: float,depth: float=0.0):
    """Inset selected planar simple polygons, including concave n-gons."""
    if not np.isfinite(thickness) or thickness<=0:
        raise GeometryError("Inset thickness must be positive and finite.")
    if not np.isfinite(depth) or depth<0:
        raise GeometryError("Inset depth must be finite and non-negative.")
    raw=[face_indices] if np.isscalar(face_indices) else list(face_indices)
    if any(int(x)!=x for x in raw):
        raise GeometryError("Inset face indices must be integers.")
    ids=[int(x) for x in raw]
    if not ids or len(set(ids))!=len(ids) or any(x<0 or x>=mesh.face_count for x in ids):
        raise GeometryError("Inset face selection is empty, duplicated, or invalid.")
    selected=set(ids)
    vertices=list(mesh.vertices.copy())
    vertex_sources,_=_original_sources(mesh)
    faces=[]
    face_sources=[]
    corner_sources=[]
    offset=0
    for fi,face in enumerate(mesh.faces):
        if fi not in selected:
            faces.append(face)
            face_sources.append(fi)
            corner_sources.extend((offset+i,offset+i,0.0) for i in range(len(face)))
            offset+=len(face)
            continue
        points=mesh.vertices[np.asarray(face)]
        normal=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
        norm=np.linalg.norm(normal)
        if norm<1e-12:
            raise GeometryError(f"Cannot inset degenerate face {fi}.")
        normal/=norm
        scale=max(float(np.ptp(points,axis=0).max()),1.0)
        if np.max(np.abs((points-points[0])@normal))>1e-7*scale:
            raise GeometryError(f"Face {fi} is not planar enough to inset.")
        u=points[1]-points[0]
        u_length=np.linalg.norm(u)
        if u_length<1e-12:
            raise GeometryError(f"Face {fi} contains a zero-length edge.")
        u/=u_length
        v=np.cross(normal,u)
        projected=np.column_stack(((points-points[0])@u,(points-points[0])@v))
        if not _simple_polygon(projected):
            raise GeometryError(f"Face {fi} is self-intersecting and cannot be inset.")
        area=sum(_cross2(projected[i],projected[(i+1)%len(face)]) for i in range(len(face)))
        if abs(area)<1e-12:
            raise GeometryError(f"Face {fi} has zero projected area.")
        orient=1.0 if area>0 else -1.0
        shifted=[]
        directions=[]
        for i in range(len(face)):
            a,b=projected[i],projected[(i+1)%len(face)]
            direction=b-a
            length=np.linalg.norm(direction)
            if length<1e-12:
                raise GeometryError(f"Face {fi} contains a zero-length edge.")
            inward=orient*np.array([-direction[1],direction[0]])/length
            shifted.append(a+thickness*inward)
            directions.append(direction)
        inset_2d=[]
        for i in range(len(face)):
            previous=(i-1)%len(face)
            p,r=shifted[previous],directions[previous]
            q,s=shifted[i],directions[i]
            denominator=_cross2(r,s)
            if abs(denominator)<1e-10:
                raise GeometryError(f"Inset encountered parallel adjacent edges on face {fi}.")
            inset_2d.append(p+(_cross2(q-p,s)/denominator)*r)
        inset_2d=np.asarray(inset_2d)
        if not _simple_polygon(inset_2d):
            raise GeometryError(f"Inset thickness collapses or self-intersects face {fi}.")
        inset_area=sum(_cross2(inset_2d[i],inset_2d[(i+1)%len(face)]) for i in range(len(face)))
        if inset_area*area<=0 or abs(inset_area)<1e-12 or any(not _inside_polygon(p,projected) for p in inset_2d):
            raise GeometryError(f"Inset thickness is too large for face {fi}.")
        for point in inset_2d:
            nearest=min(_point_segment_distance(point,projected[i],projected[(i+1)%len(face)])
                        for i in range(len(face)))
            if nearest < thickness-1e-7*scale:
                raise GeometryError(f"Inset thickness collapses face {fi} against an opposite boundary.")
        inner_points=points[0]+inset_2d[:,0,None]*u+inset_2d[:,1,None]*v-depth*normal
        first=len(vertices)
        vertices.extend(inner_points)
        vertex_sources.extend((vid,vid,0.0) for vid in face)
        inner=tuple(range(first,first+len(face)))
        for i in range(len(face)):
            j=(i+1)%len(face)
            faces.append((face[i],face[j],inner[j],inner[i]))
            face_sources.append(fi)
            corner_sources.extend(((offset+i,offset+j,0.0),(offset+j,offset+j,0.0),
                                   (offset+j,offset+j,0.0),(offset+i,offset+i,0.0)))
        faces.append(inner)
        face_sources.append(fi)
        corner_sources.extend((offset+i,offset+i,0.0) for i in range(len(face)))
        offset+=len(face)
    return _rebuild(mesh,vertices,faces,vertex_sources,face_sources,corner_sources)


def bridge_loops(mesh: Mesh,loop_a,loop_b,*,segments=1,twist=0):
    """Bridge two ordered boundary loops with interpolated rings and mesh data."""
    a=[int(v) for v in loop_a]
    b=[int(v) for v in loop_b]
    if len(a)<3 or len(a)!=len(b):
        raise GeometryError("Bridge loops must have the same number of at least three vertices.")
    if len(set(a))!=len(a) or len(set(b))!=len(b) or set(a)&set(b):
        raise GeometryError("Bridge loops must contain unique, non-overlapping vertices.")
    if any(v<0 or v>=mesh.vertex_count for v in a+b):
        raise GeometryError("Bridge loop contains an invalid vertex index.")
    if int(segments)!=segments or not 1<=segments<=64:
        raise GeometryError("Bridge segments must be an integer from 1 to 64.")
    if int(twist)!=twist:
        raise GeometryError("Bridge twist must be an integer vertex offset.")
    b=[b[(i+int(twist))%len(b)] for i in range(len(b))]
    adjacency=face_adjacency(mesh)
    def edge_sources(loop):
        corner_by_vertex=[]
        face_by_edge=[]
        offsets=np.cumsum([0]+[len(f) for f in mesh.faces[:-1]]).tolist()
        for i,start in enumerate(loop):
            end=loop[(i+1)%len(loop)]
            key=_edge_key(start,end)
            if key not in adjacency or len(adjacency[key])!=1:
                raise GeometryError(f"Bridge boundary edge {key} must have exactly one incident face.")
            fi=adjacency[key][0]
            face=mesh.faces[fi]
            pos=next(k for k in range(len(face)) if _edge_key(face[k],face[(k+1)%len(face)])==key)
            next_pos=(pos+1)%len(face)
            by_vertex={face[pos]:offsets[fi]+pos,face[next_pos]:offsets[fi]+next_pos}
            corner_by_vertex.append((by_vertex[start],by_vertex[end]))
            face_by_edge.append(fi)
        return corner_by_vertex,face_by_edge
    ca,fa=edge_sources(a)
    cb,fb=edge_sources(b)
    vertices=list(mesh.vertices.copy())
    vertex_sources,_=_original_sources(mesh)
    ring_ids=[a]
    for layer in range(1,int(segments)):
        t=layer/int(segments)
        ring=[]
        for va,vb in zip(a,b):
            ring.append(len(vertices))
            vertices.append(mesh.vertices[va]*(1-t)+mesh.vertices[vb]*t)
            vertex_sources.append((va,vb,t))
        ring_ids.append(ring)
    ring_ids.append(b)
    faces=list(mesh.faces)
    face_sources=list(range(mesh.face_count))
    corner_sources=[(i,i,0.0) for i in range(mesh.corner_count)]
    generated_corner_uvs=[]
    generated_face_attr_sources=[]
    generated_corner_attr_sources=[]
    for layer in range(int(segments)):
        t0,t1=layer/int(segments),(layer+1)/int(segments)
        for i in range(len(a)):
            j=(i+1)%len(a)
            faces.append((ring_ids[layer][i],ring_ids[layer][j],
                          ring_ids[layer+1][j],ring_ids[layer+1][i]))
            source_pairs=(ca[i][0],ca[i][1],cb[i][1],cb[i][0])
            for source in source_pairs:
                generated_corner_attr_sources.append((source,source,0.0))
            # New loop data is interpolated between corresponding boundary corners.
            generated_corner_attr_sources[-4:]=[
                (ca[i][0],cb[i][0],t0),(ca[i][1],cb[i][1],t0),
                (ca[i][1],cb[i][1],t1),(ca[i][0],cb[i][0],t1)]
            generated_face_attr_sources.append((fa[i],fb[i],(t0+t1)*0.5))
            if mesh.corner_uvs is not None:
                generated_corner_uvs.extend([
                    mesh.corner_uvs[ca[i][0]]*(1-t0)+mesh.corner_uvs[cb[i][0]]*t0,
                    mesh.corner_uvs[ca[i][1]]*(1-t0)+mesh.corner_uvs[cb[i][1]]*t0,
                    mesh.corner_uvs[ca[i][1]]*(1-t1)+mesh.corner_uvs[cb[i][1]]*t1,
                    mesh.corner_uvs[ca[i][0]]*(1-t1)+mesh.corner_uvs[cb[i][0]]*t1])
    vattrs={k:_interpolate(v,vertex_sources) for k,v in mesh.vertex_attributes.items()}
    new_fattrs={}
    for name,values in mesh.face_attributes.items():
        additions=[_blend(values,fa_idx,fb_idx,t) for fa_idx,fb_idx,t in generated_face_attr_sources]
        new_fattrs[name]=np.concatenate((values,np.asarray(additions)),axis=0)
    cuvs=None
    if mesh.corner_uvs is not None:
        cuvs=np.concatenate((mesh.corner_uvs,np.asarray(generated_corner_uvs)),axis=0)
    cattrs={}
    for name,values in mesh.corner_attributes.items():
        additions=[_blend(values,x,y,t) for x,y,t in generated_corner_attr_sources]
        cattrs[name]=np.concatenate((values,np.asarray(additions)),axis=0)
    return Mesh(np.asarray(vertices),faces,_interpolate(mesh.uvs,vertex_sources),cuvs,
                vattrs,new_fattrs,cattrs)
