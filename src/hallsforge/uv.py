"""Seam-aware connected UV charts, conformal unwrapping and island packing."""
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


def _corner_edge_records(mesh):
    offsets=_corner_offsets(mesh)
    records={}
    for fi,face in enumerate(mesh.faces):
        for i,a in enumerate(face):
            b=face[(i+1)%len(face)]
            edge=(min(a,b),max(a,b))
            records.setdefault(edge,[]).append(
                (fi,i,(i+1)%len(face),a,b,offsets[fi]+i,
                 offsets[fi]+(i+1)%len(face)))
    return records


def _copy(mesh, *, corner_uvs=None, corner_attributes=None):
    return Mesh(mesh.vertices,mesh.faces,mesh.uvs,
                mesh.corner_uvs if corner_uvs is None else corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,
                mesh.corner_attributes if corner_attributes is None else corner_attributes)


def _seam_flags(mesh):
    value=mesh.corner_attributes.get(_SEAM_ATTRIBUTE)
    if value is None:
        return np.zeros(mesh.corner_count,dtype=bool)
    return np.asarray(value,dtype=bool)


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
    flags=_seam_flags(mesh).copy()
    for records in _corner_edge_records(mesh).values():
        if records and (min(records[0][3],records[0][4]),
                        max(records[0][3],records[0][4])) in selected:
            for record in records:
                flags[record[5]]=True
    attributes=dict(mesh.corner_attributes)
    attributes[_SEAM_ATTRIBUTE]=flags
    return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,attributes)


def clear_uv_seams(mesh: Mesh, edges=None):
    """Clear all seam tags, or only the supplied edge tags."""
    if _SEAM_ATTRIBUTE not in mesh.corner_attributes:
        return mesh
    flags=_seam_flags(mesh).copy()
    if edges is None:
        flags[:]=False
    else:
        selected={tuple(sorted(map(int,e))) for e in edges}
        for records in _corner_edge_records(mesh).values():
            if records:
                edge=(min(records[0][3],records[0][4]),
                      max(records[0][3],records[0][4]))
                if edge in selected:
                    for record in records:
                        flags[record[5]]=False
    attributes=dict(mesh.corner_attributes)
    attributes[_SEAM_ATTRIBUTE]=flags
    return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                mesh.vertex_attributes,mesh.face_attributes,attributes)


def _uv_at(mesh,face_index,local_index):
    offsets=_corner_offsets(mesh)
    vertex=mesh.faces[face_index][local_index]
    if mesh.corner_uvs is not None:
        return mesh.corner_uvs[offsets[face_index]+local_index]
    if mesh.uvs is not None:
        return mesh.uvs[vertex]
    return None


def _face_components(mesh, *, respect_uv=True):
    adjacency=face_adjacency(mesh)
    flags=_seam_flags(mesh)
    records=_corner_edge_records(mesh)
    offsets=_corner_offsets(mesh)
    graph=[set() for _ in mesh.faces]
    for edge,incident in adjacency.items():
        if len(incident)>2:
            raise GeometryError(f"UV processing cannot cross non-manifold edge {edge}.")
        if len(incident)!=2:
            continue
        left,right=incident
        left_record=next(r for r in records[edge] if r[0]==left)
        right_record=next(r for r in records[edge] if r[0]==right)
        if flags[left_record[5]] or flags[right_record[5]]:
            continue
        continuous=True
        if respect_uv and (mesh.corner_uvs is not None or mesh.uvs is not None):
            lmap={left_record[3]:_uv_at(mesh,left,left_record[1]),
                  left_record[4]:_uv_at(mesh,left,left_record[2])}
            rmap={right_record[3]:_uv_at(mesh,right,right_record[1]),
                  right_record[4]:_uv_at(mesh,right,right_record[2])}
            for vertex in edge:
                if not np.allclose(lmap[vertex],rmap[vertex],atol=1e-6,rtol=0):
                    continuous=False
                    break
        if continuous:
            graph[left].add(right)
            graph[right].add(left)
    groups=[]
    unseen=set(range(mesh.face_count))
    while unseen:
        seed=min(unseen)
        unseen.remove(seed)
        stack=[seed]
        group=[]
        while stack:
            face=stack.pop()
            group.append(face)
            for neighbor in graph[face]:
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    stack.append(neighbor)
        groups.append(tuple(sorted(group)))
    return tuple(groups)


def uv_islands(mesh: Mesh,tolerance=1e-6):
    """Return face-index components connected across uncut, UV-continuous edges."""
    if not np.isfinite(tolerance) or tolerance<0:
        raise GeometryError("UV island tolerance must be finite and non-negative.")
    # Use the requested tolerance for UV continuity rather than the default.
    adjacency=face_adjacency(mesh)
    flags=_seam_flags(mesh)
    records=_corner_edge_records(mesh)
    graph=[set() for _ in mesh.faces]
    for edge,incident in adjacency.items():
        if len(incident)>2:
            raise GeometryError(f"UV island detection found non-manifold edge {edge}.")
        if len(incident)!=2:
            continue
        left,right=incident
        lr=next(r for r in records[edge] if r[0]==left)
        rr=next(r for r in records[edge] if r[0]==right)
        if flags[lr[5]] or flags[rr[5]]:
            continue
        continuous=True
        if mesh.corner_uvs is not None or mesh.uvs is not None:
            lmap={lr[3]:_uv_at(mesh,left,lr[1]),lr[4]:_uv_at(mesh,left,lr[2])}
            rmap={rr[3]:_uv_at(mesh,right,rr[1]),rr[4]:_uv_at(mesh,right,rr[2])}
            for vertex in edge:
                if not np.allclose(lmap[vertex],rmap[vertex],atol=tolerance,rtol=0):
                    continuous=False
                    break
        if continuous:
            graph[left].add(right)
            graph[right].add(left)
    groups=[]
    unseen=set(range(mesh.face_count))
    while unseen:
        seed=min(unseen)
        unseen.remove(seed)
        stack=[seed]
        group=[]
        while stack:
            face=stack.pop()
            group.append(face)
            for neighbor in graph[face]:
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    stack.append(neighbor)
        groups.append(tuple(sorted(group)))
    return tuple(groups)


class _DisjointSet:
    def __init__(self,count):
        self.parent=list(range(count))
        self.rank=[0]*count

    def find(self,value):
        while self.parent[value]!=value:
            self.parent[value]=self.parent[self.parent[value]]
            value=self.parent[value]
        return value

    def union(self,a,b):
        root_a,root_b=self.find(a),self.find(b)
        if root_a==root_b:
            return
        if self.rank[root_a]<self.rank[root_b]:
            root_a,root_b=root_b,root_a
        self.parent[root_b]=root_a
        if self.rank[root_a]==self.rank[root_b]:
            self.rank[root_a]+=1


def suggest_uv_seams(mesh: Mesh,*,sharp_angle_degrees=45.0):
    """Suggest seam cuts along sharp manifold folds and all mesh boundary edges."""
    if not np.isfinite(sharp_angle_degrees) or not 0<=sharp_angle_degrees<=180:
        raise GeometryError("sharp_angle_degrees must be in [0, 180].")
    adjacency=face_adjacency(mesh)
    face_normals=[]
    for fi,face in enumerate(mesh.faces):
        points=mesh.vertices[np.asarray(face)]
        normal=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
        length=np.linalg.norm(normal)
        if length<1e-12:
            raise GeometryError(f"Cannot suggest UV seams from degenerate face {fi}.")
        face_normals.append(normal/length)
    threshold=np.cos(np.deg2rad(sharp_angle_degrees))
    selected=[]
    for edge,incident in adjacency.items():
        if len(incident)==1:
            selected.append(edge)
        elif len(incident)==2:
            cosine=float(np.clip(np.dot(face_normals[incident[0]],
                                        face_normals[incident[1]]),-1.0,1.0))
            if cosine<=threshold:
                selected.append(edge)
        else:
            raise GeometryError(f"UV seam suggestion found non-manifold edge {edge}.")
    return tuple(sorted(selected))


def _automatic_closed_seams(mesh):
    """Choose a primal spanning forest as a cut for closed genus-zero components."""
    adjacency=face_adjacency(mesh)
    edges=list(adjacency)
    vertex_graph=[set() for _ in range(mesh.vertex_count)]
    for a,b in edges:
        vertex_graph[a].add(b)
        vertex_graph[b].add(a)
    visited=set()
    seams=[]
    for seed in range(mesh.vertex_count):
        if seed in visited or not vertex_graph[seed]:
            continue
        component=[]
        stack=[seed]
        visited.add(seed)
        while stack:
            vertex=stack.pop()
            component.append(vertex)
            for neighbor in vertex_graph[vertex]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    stack.append(neighbor)
        component_edges=[edge for edge in edges if edge[0] in set(component)]
        if any(len(adjacency[edge])==1 for edge in component_edges):
            continue
        tree_seen={seed}
        pending=[seed]
        while pending:
            vertex=pending.pop()
            for neighbor in sorted(vertex_graph[vertex]):
                if neighbor not in tree_seen:
                    tree_seen.add(neighbor)
                    pending.append(neighbor)
                    seams.append((min(vertex,neighbor),max(vertex,neighbor)))
    return seams


def _chart_corner_vertices(mesh,faces):
    offsets=_corner_offsets(mesh)
    corner_ids=[corner for fi in faces
                for corner in range(offsets[fi],offsets[fi]+len(mesh.faces[fi]))]
    corner_set=set(corner_ids)
    dsu=_DisjointSet(mesh.corner_count)
    adjacency=face_adjacency(mesh)
    records=_corner_edge_records(mesh)
    flags=_seam_flags(mesh)
    for edge,incident in adjacency.items():
        if len(incident)!=2 or any(fi not in faces for fi in incident):
            continue
        left,right=incident
        lr=next(r for r in records[edge] if r[0]==left)
        rr=next(r for r in records[edge] if r[0]==right)
        if flags[lr[5]] or flags[rr[5]]:
            continue
        left_map={lr[3]:lr[5],lr[4]:lr[6]}
        right_map={rr[3]:rr[5],rr[4]:rr[6]}
        for vertex in edge:
            dsu.union(left_map[vertex],right_map[vertex])
    roots=sorted({dsu.find(corner) for corner in corner_ids})
    root_to_index={root:i for i,root in enumerate(roots)}
    corner_to_index={corner:root_to_index[dsu.find(corner)] for corner in corner_ids}
    chart_positions=np.zeros((len(roots),3),dtype=float)
    counts=np.zeros(len(roots),dtype=int)
    for fi in faces:
        face=mesh.faces[fi]
        for local,vertex in enumerate(face):
            index=corner_to_index[offsets[fi]+local]
            chart_positions[index]+=mesh.vertices[vertex]
            counts[index]+=1
    chart_positions/=counts[:,None]
    return corner_to_index,chart_positions,corner_ids,offsets


def _boundary_loop(mesh,faces,corner_to_index,offsets):
    adjacency=face_adjacency(mesh)
    records=_corner_edge_records(mesh)
    flags=_seam_flags(mesh)
    selected=set(faces)
    boundary_edges=[]
    for edge,incident in adjacency.items():
        inside=[fi for fi in incident if fi in selected]
        if not inside:
            continue
        if len(incident)>2:
            raise GeometryError(f"UV chart contains non-manifold edge {edge}.")
        seam=any(flags[r[5]] for r in records[edge] if r[0] in selected)
        if len(inside)==1:
            record=next(r for r in records[edge] if r[0]==inside[0])
            boundary_edges.append((corner_to_index[record[5]],
                                   corner_to_index[record[6]]))
        elif seam:
            # A cut edge has two boundary copies: one for each incident face side.
            for record in records[edge]:
                if record[0] in selected:
                    boundary_edges.append((corner_to_index[record[5]],
                                           corner_to_index[record[6]]))
    graph={}
    for a,b in boundary_edges:
        if a==b:
            raise GeometryError("UV chart boundary contains a collapsed edge.")
        graph.setdefault(a,set()).add(b)
        graph.setdefault(b,set()).add(a)
    if not graph or any(len(neighbors)!=2 for neighbors in graph.values()):
        raise GeometryError("Each connected UV chart must have a simple boundary loop; add seams to split handles or holes.")
    start=min(graph)
    first=min(graph[start])
    ordered=[start]
    previous,current=start,first
    guard=len(graph)+1
    while current!=start and guard:
        ordered.append(current)
        candidates=graph[current]-{previous}
        if len(candidates)!=1:
            raise GeometryError("UV chart boundary is branching or disconnected.")
        previous,current=current,next(iter(candidates))
        guard-=1
    if current!=start or len(ordered)!=len(graph):
        raise GeometryError("UV chart must have exactly one boundary loop; add more seams.")
    return ordered


def _lscm_chart(mesh,faces,corner_to_index,chart_positions,offsets,padding):
    boundary=_boundary_loop(mesh,faces,corner_to_index,offsets)
    perimeter=0.0
    edge_lengths=[]
    for i,vertex in enumerate(boundary):
        nxt=boundary[(i+1)%len(boundary)]
        length=float(np.linalg.norm(chart_positions[nxt]-chart_positions[vertex]))
        if length<1e-12:
            raise GeometryError("UV chart boundary contains a zero-length edge.")
        edge_lengths.append(length)
        perimeter+=length
    if perimeter<1e-12:
        raise GeometryError("UV chart boundary has zero perimeter.")
    boundary_uv=np.zeros((len(chart_positions),2),dtype=float)
    cursor=0.0
    for index,vertex in enumerate(boundary):
        angle=2*np.pi*cursor/perimeter
        boundary_uv[vertex]=[np.cos(angle),np.sin(angle)]
        cursor+=edge_lengths[index]
    boundary_set=set(boundary)
    free_vertices=[i for i in range(len(chart_positions)) if i not in boundary_set]
    if free_vertices:
        try:
            from scipy.sparse import coo_matrix
            from scipy.sparse.linalg import lsqr
        except ImportError as exc:
            raise GeometryError("Connected conformal UV unwrap requires SciPy; install scipy>=1.11.") from exc
        triangles=mesh.triangulated_faces()
        loop_triangles=mesh.triangulated_corner_indices()
        face_sources=np.repeat(np.arange(mesh.face_count),
                               [len(face)-2 for face in mesh.faces])
        chart_set=set(faces)
        selected=np.isin(face_sources,list(chart_set))
        triangles=triangles[selected]
        loop_triangles=loop_triangles[selected]
        rows=[]
        cols=[]
        values=[]
        equation=0
        vertex_count=len(chart_positions)
        for loops in loop_triangles:
            local=[corner_to_index[int(corner)] for corner in loops]
            p0,p1,p2=chart_positions[np.asarray(local)]
            e1=p1-p0
            length=np.linalg.norm(e1)
            cross=np.linalg.norm(np.cross(e1,p2-p0))
            if length<1e-12 or cross<1e-12:
                raise GeometryError("LSCM encountered a degenerate triangle.")
            x1=length
            x2=float(np.dot(p2-p0,e1/x1))
            y2=cross/x1
            area=0.5*x1*y2
            gradients=np.asarray([
                [-y2,x2-x1],
                [y2,-x2],
                [0.0,x1],
            ])/(2.0*area)
            weight=np.sqrt(area)
            # Cauchy-Riemann: du/dx - dv/dy = 0.
            for index,gradient in zip(local,gradients):
                rows.extend((equation,equation))
                cols.extend((index,vertex_count+index))
                values.extend((weight*gradient[0],-weight*gradient[1]))
            equation+=1
            # Cauchy-Riemann: du/dy + dv/dx = 0.
            for index,gradient in zip(local,gradients):
                rows.extend((equation,equation))
                cols.extend((index,vertex_count+index))
                values.extend((weight*gradient[1],weight*gradient[0]))
            equation+=1
        matrix=coo_matrix((values,(rows,cols)),
                          shape=(equation,2*vertex_count)).tocsr()
        fixed=np.asarray(boundary+ [vertex_count+i for i in boundary],dtype=int)
        fixed_values=np.concatenate((boundary_uv[boundary,0],
                                     boundary_uv[boundary,1]))
        free=np.asarray(free_vertices+[vertex_count+i for i in free_vertices],dtype=int)
        rhs=-(matrix[:,fixed] @ fixed_values)
        solution=lsqr(matrix[:,free],rhs,atol=1e-11,btol=1e-11,
                      iter_lim=max(1000,20*len(free)))[0]
        values_all=np.zeros(2*vertex_count,dtype=float)
        values_all[fixed]=fixed_values
        values_all[free]=solution
        boundary_uv[:,0]=values_all[:vertex_count]
        boundary_uv[:,1]=values_all[vertex_count:]
    uv=boundary_uv
    low,high=uv.min(axis=0),uv.max(axis=0)
    extent=high-low
    scale=float(np.max(extent))
    if scale<1e-12:
        raise GeometryError("LSCM produced a collapsed UV chart.")
    # Keep one uniform chart scale. Per-axis normalization would silently
    # stretch every non-square chart before the packer even sees it.
    return (uv-low)/scale


def _chart_groups(mesh):
    return _face_components(mesh,respect_uv=False)


def unwrap_uv(mesh: Mesh, *, seams=None, padding=0.02):
    """Unwrap connected mesh charts with least-squares conformal mapping (LSCM).

    UV connectivity is per-corner, so seam cuts duplicate chart vertices but never
    duplicate the underlying mesh positions. For closed components without an
    explicit seam, a spanning-tree cut is generated automatically. Charts with
    multiple boundary loops or handles require additional explicit seams.
    """
    if not np.isfinite(padding) or not 0<=padding<0.25:
        raise GeometryError("UV padding must be in [0, 0.25).")
    result=mesh
    if seams is not None:
        result=mark_uv_seams(result,seams)
    elif not np.any(_seam_flags(result)):
        result=mark_uv_seams(result,_automatic_closed_seams(result))
    # Drop old UVs while chart topology is being built: unwrap is recomputing them.
    result=Mesh(result.vertices,result.faces,None,None,result.vertex_attributes,
                result.face_attributes,result.corner_attributes)
    groups=_chart_groups(result)
    output=np.zeros((result.corner_count,2),dtype=float)
    for faces in groups:
        corner_map,positions,corner_ids,offsets=_chart_corner_vertices(result,faces)
        chart_uv=_lscm_chart(result,faces,corner_map,positions,offsets,padding)
        for corner in corner_ids:
            output[corner]=chart_uv[corner_map[corner]]
    result=_copy(result,corner_uvs=output)
    return pack_uv_islands(result,padding=padding)


def pack_uv_islands(mesh: Mesh,padding=0.02,columns=None,*,rotate=True):
    """Pack UV islands with rotation-aware MaxRects or an explicit grid.

    The automatic packer searches for a high-occupancy layout, preserves each
    island's aspect ratio, and reserves padding on every side of every island.
    Supplying columns retains deterministic grid placement.
    """
    if mesh.corner_uvs is None:
        raise GeometryError("UV packing requires per-corner UV coordinates.")
    if not np.isfinite(padding) or not 0<=padding<0.25:
        raise GeometryError("UV padding must be in [0, 0.25).")
    islands=uv_islands(mesh)
    count=len(islands)
    if count==0:
        raise GeometryError("There are no UV islands to pack.")
    offsets=_corner_offsets(mesh)
    records=[]
    for index,faces in enumerate(islands):
        corner_ids=np.concatenate([
            np.arange(offsets[fi],offsets[fi]+len(mesh.faces[fi])) for fi in faces
        ])
        values=mesh.corner_uvs[corner_ids]
        low,high=values.min(axis=0),values.max(axis=0)
        extent=high-low
        if np.any(extent<1e-12):
            raise GeometryError("A UV island has zero area and cannot be packed.")
        records.append({"index":index,"corner_ids":corner_ids,
                        "values":values,"low":low,"extent":extent})
    packed=mesh.corner_uvs.copy()
    usable=1.0-2.0*padding
    if columns is not None:
        if int(columns)!=columns or columns<1:
            raise GeometryError("UV packing columns must be a positive integer.")
        column_count=min(int(columns),count)
        row_count=int(np.ceil(count/column_count))
        cell_w=usable/column_count
        cell_h=usable/row_count
        for record in records:
            w,h=record["extent"]
            options=[(w,h,False),(h,w,True)] if rotate else [(w,h,False)]
            choices=[]
            for oriented_w,oriented_h,turned in options:
                scale=min(cell_w/oriented_w,cell_h/oriented_h)
                choices.append((scale,oriented_w*scale,oriented_h*scale,turned))
            scale,rw,rh,turned=max(choices,key=lambda item:item[0])
            index=record["index"]
            col=index%column_count
            row=index//column_count
            x=padding+col*cell_w+(cell_w-rw)*0.5
            y=padding+row*cell_h+(cell_h-rh)*0.5
            values=record["values"]-record["low"]
            if turned:
                values=np.column_stack((values[:,1],record["extent"][0]-values[:,0]))
            packed[record["corner_ids"]]=np.array([x,y])+values*scale
        return _copy(mesh,corner_uvs=packed)

    ordered=sorted(records,key=lambda item:(
        -float(np.prod(item["extent"])),
        -float(np.max(item["extent"])),
        -float(np.min(item["extent"])),
        item["index"],
    ))

    # MaxRects best-short-side-fit. Each island is packed inside its own
    # expanded rectangle, so padding becomes a real UV gutter.
    def prune_free_rectangles(rectangles):
        kept=[]
        for i,rect in enumerate(rectangles):
            x,y,w,h=rect
            if w<=1e-12 or h<=1e-12:
                continue
            contained=False
            for j,other in enumerate(rectangles):
                if i==j:
                    continue
                ox,oy,ow,oh=other
                inside=(x>=ox-1e-12 and y>=oy-1e-12 and
                        x+w<=ox+ow+1e-12 and y+h<=oy+oh+1e-12)
                if inside and ((ow*oh>w*h+1e-12) or j<i):
                    contained=True
                    break
            if not contained:
                kept.append(rect)
        return kept

    def attempt(scale):
        free=[(0.0,0.0,1.0,1.0)]
        placements=[]
        gutter=float(padding)
        for record in ordered:
            width,height=map(float,record["extent"]*scale)
            orientations=[(width+2*gutter,height+2*gutter,False)]
            if rotate and abs(width-height)>1e-12:
                orientations.append((height+2*gutter,width+2*gutter,True))
            choices=[]
            for fx,fy,fw,fh in free:
                for packed_w,packed_h,turned in orientations:
                    if packed_w<=fw+1e-12 and packed_h<=fh+1e-12:
                        leftover_w=fw-packed_w
                        leftover_h=fh-packed_h
                        short_side=min(leftover_w,leftover_h)
                        long_side=max(leftover_w,leftover_h)
                        choices.append((
                            short_side,long_side,fy,fx,
                            1 if turned else 0,
                            packed_w,packed_h,turned,
                        ))
            if not choices:
                return None
            choice=min(choices)
            _,_,py,px,_,packed_w,packed_h,turned=choice
            placements.append((record,px+gutter,py+gutter,turned))

            split=[]
            for fx,fy,fw,fh in free:
                if (px>=fx+fw-1e-12 or px+packed_w<=fx+1e-12 or
                    py>=fy+fh-1e-12 or py+packed_h<=fy+1e-12):
                    split.append((fx,fy,fw,fh))
                    continue
                if px>fx+1e-12:
                    split.append((fx,fy,px-fx,fh))
                if px+packed_w<fx+fw-1e-12:
                    split.append((px+packed_w,fy,
                                  fx+fw-(px+packed_w),fh))
                if py>fy+1e-12:
                    split.append((fx,fy,fw,py-fy))
                if py+packed_h<fy+fh-1e-12:
                    split.append((fx,py+packed_h,fw,
                                  fy+fh-(py+packed_h)))
            free=prune_free_rectangles(split)
        return placements

    high=min(
        (1.0-2.0*padding)/max(float(np.max(record["extent"])),1e-12)
        for record in records
    )
    low=0.0
    best=attempt(low)
    if best is None:
        raise GeometryError("UV padding is too large for the number of islands.")
    for _ in range(48):
        middle=(low+high)*0.5
        candidate=attempt(middle)
        if candidate is None:
            high=middle
        else:
            low=middle
            best=candidate
    for record,x,y,turned in best:
        values=record["values"]-record["low"]
        if turned:
            values=np.column_stack((values[:,1],
                                    record["extent"][0]-values[:,0]))
        packed[record["corner_ids"]]=np.array([x,y])+values*low
    return _copy(mesh,corner_uvs=packed)


def _signed_area_2d(points):
    points=np.asarray(points,dtype=float)
    if len(points)<3:
        return 0.0
    return 0.5*float(np.sum(
        points[:,0]*np.roll(points[:,1],-1)-
        points[:,1]*np.roll(points[:,0],-1)
    ))


def _clip_polygon_to_triangle(subject,clip,tolerance):
    """Return the subject polygon clipped to a convex 2D triangle."""
    polygon=[np.asarray(point,dtype=float) for point in subject]
    clip=np.asarray(clip,dtype=float)
    orientation=1.0 if _signed_area_2d(clip)>=0 else -1.0
    for edge_index in range(3):
        a=clip[edge_index]
        b=clip[(edge_index+1)%3]
        edge=b-a
        if not polygon:
            break
        output=[]
        previous=polygon[-1]
        previous_side=orientation*float(
            edge[0]*(previous[1]-a[1])-edge[1]*(previous[0]-a[0])
        )
        for current in polygon:
            current_side=orientation*float(
                edge[0]*(current[1]-a[1])-edge[1]*(current[0]-a[0])
            )
            previous_inside=previous_side>=-tolerance
            current_inside=current_side>=-tolerance
            if current_inside:
                if not previous_inside:
                    denominator=previous_side-current_side
                    if abs(denominator)>1e-20:
                        t=previous_side/denominator
                        output.append(previous+t*(current-previous))
                output.append(current)
            elif previous_inside:
                denominator=previous_side-current_side
                if abs(denominator)>1e-20:
                    t=previous_side/denominator
                    output.append(previous+t*(current-previous))
            previous=current
            previous_side=current_side
        polygon=output
    return np.asarray(polygon,dtype=float).reshape((-1,2))


def _triangle_intersection_area(first,second,tolerance):
    if (abs(_signed_area_2d(first))<=tolerance or
        abs(_signed_area_2d(second))<=tolerance):
        return 0.0
    intersection=_clip_polygon_to_triangle(first,second,tolerance)
    return abs(_signed_area_2d(intersection))


def uv_quality_report(mesh: Mesh, *, check_overlaps=False,
                      overlap_tolerance=1e-10,
                      uv_area_tolerance=1e-14,
                      max_overlap_tests=250000,
                      max_overlap_pairs=10000):
    """Measure UV coverage, triangle distortion and optional island overlap.

    Overlap detection sweeps UV-space triangle bounds, then uses exact convex
    triangle clipping. It is opt-in because dense meshes can contain many
    triangles and intentionally stacked UVs are valid.
    """
    if mesh.corner_uvs is None and mesh.uvs is None:
        raise GeometryError("UV quality analysis requires UV coordinates.")
    if not np.isfinite(overlap_tolerance) or overlap_tolerance<0:
        raise GeometryError("UV overlap tolerance must be finite and non-negative.")
    if not np.isfinite(uv_area_tolerance) or uv_area_tolerance<0:
        raise GeometryError("UV area tolerance must be finite and non-negative.")
    if (int(max_overlap_tests)!=max_overlap_tests or max_overlap_tests<1 or
        int(max_overlap_pairs)!=max_overlap_pairs or max_overlap_pairs<1):
        raise GeometryError("UV overlap limits must be positive integers.")

    triangles=mesh.triangulated_faces()
    corner_ids=mesh.triangulated_corner_indices()
    uv=(mesh.corner_uvs[corner_ids] if mesh.corner_uvs is not None
        else mesh.uvs[triangles])
    points=mesh.vertices[triangles]
    triangle_count=len(triangles)
    uv_min=uv.reshape((-1,2)).min(axis=0)
    uv_max=uv.reshape((-1,2)).max(axis=0)
    stretch_values=[]
    surface_area=0.0
    uv_area=0.0
    degenerate_uv=0
    degenerate_surface=0
    flipped=0

    for xyz,coords in zip(points,uv):
        e1=xyz[1]-xyz[0]
        e2=xyz[2]-xyz[0]
        length=float(np.linalg.norm(e1))
        cross=float(np.linalg.norm(np.cross(e1,e2)))
        # UV coordinates are 2D. NumPy 2.0+ no longer accepts
        # 2-component vectors in np.cross, so compute the scalar 2D
        # determinant explicitly to preserve signed area and flip detection.
        uv_edge_1=coords[1]-coords[0]
        uv_edge_2=coords[2]-coords[0]
        signed_uv=float(
            uv_edge_1[0]*uv_edge_2[1]-uv_edge_1[1]*uv_edge_2[0]
        )
        area_uv=0.5*abs(signed_uv)
        uv_area+=area_uv
        if signed_uv< -uv_area_tolerance:
            flipped+=1
        if area_uv<=uv_area_tolerance:
            degenerate_uv+=1
        if length<=1e-12 or cross<=1e-12:
            degenerate_surface+=1
            continue
        area_3d=0.5*cross
        surface_area+=area_3d
        normal=np.cross(e1,e2)/cross
        axis_x=e1/length
        axis_y=np.cross(normal,axis_x)
        x2=float(np.dot(e2,axis_x))
        y2=float(np.dot(e2,axis_y))
        if y2<=1e-12:
            degenerate_surface+=1
            continue
        physical_basis=np.asarray([[length,x2],[0.0,y2]],dtype=float)
        uv_basis=np.column_stack((coords[1]-coords[0],
                                  coords[2]-coords[0]))
        jacobian=uv_basis @ np.linalg.inv(physical_basis)
        singular=np.linalg.svd(jacobian,compute_uv=False)
        smallest=float(singular[-1])
        largest=float(singular[0])
        if smallest>1e-12 and np.isfinite(singular).all():
            stretch_values.append(largest/smallest)

    overlap_pairs=[]
    overlap_tests=0
    overlap_truncated=False
    if check_overlaps:
        bounds_min=uv.min(axis=1)
        bounds_max=uv.max(axis=1)
        order=np.argsort(bounds_min[:,0],kind="stable")
        active=[]
        stop=False
        for current in order:
            min_x=bounds_min[current,0]
            active=[other for other in active
                    if bounds_max[other,0]>=min_x-overlap_tolerance]
            for other in active:
                if (bounds_max[other,1]<bounds_min[current,1]-overlap_tolerance or
                    bounds_max[current,1]<bounds_min[other,1]-overlap_tolerance):
                    continue
                overlap_tests+=1
                if overlap_tests>max_overlap_tests:
                    overlap_truncated=True
                    stop=True
                    break
                area=_triangle_intersection_area(
                    uv[other],uv[current],overlap_tolerance
                )
                if area>overlap_tolerance:
                    overlap_pairs.append((int(other),int(current)))
                    if len(overlap_pairs)>=max_overlap_pairs:
                        overlap_truncated=True
                        stop=True
                        break
            if stop:
                break
            active.append(int(current))

    stretch=np.asarray(stretch_values,dtype=float)
    return {
        "triangle_count":int(triangle_count),
        "island_count":int(len(uv_islands(mesh))),
        "uv_bounds":(float(uv_min[0]),float(uv_min[1]),
                     float(uv_max[0]),float(uv_max[1])),
        "inside_unit_square":bool(
            np.all(uv_min>=-1e-8) and np.all(uv_max<=1.0+1e-8)
        ),
        "uv_area":float(uv_area),
        "surface_area":float(surface_area),
        "uv_to_surface_area_ratio":(
            float(uv_area/surface_area) if surface_area>1e-12 else None
        ),
        "degenerate_uv_triangles":int(degenerate_uv),
        "degenerate_surface_triangles":int(degenerate_surface),
        "flipped_triangles":int(flipped),
        "stretch_ratio_min":(
            float(stretch.min()) if len(stretch) else None
        ),
        "stretch_ratio_median":(
            float(np.median(stretch)) if len(stretch) else None
        ),
        "stretch_ratio_p95":(
            float(np.percentile(stretch,95)) if len(stretch) else None
        ),
        "stretch_ratio_max":(
            float(stretch.max()) if len(stretch) else None
        ),
        "overlap_check_performed":bool(check_overlaps),
        "overlap_pair_count":int(len(overlap_pairs)),
        "overlap_pairs":tuple(overlap_pairs),
        "overlap_tests":int(overlap_tests),
        "overlap_check_truncated":bool(overlap_truncated),
    }


def validate_uv(mesh: Mesh, *, check_overlaps=False,
                require_unit_square=False, allow_overlaps=False,
                max_degenerate_ratio=0.0, max_stretch_ratio=None,
                overlap_tolerance=1e-10, uv_area_tolerance=1e-14):
    """Validate a UV layout and return its quality report.

    Stacked/mirrored islands remain supported by default. Callers can opt into
    overlap rejection and unit-square bounds when preparing a texture atlas.
    """
    if (not np.isfinite(max_degenerate_ratio) or
        not 0.0<=max_degenerate_ratio<=1.0):
        raise GeometryError("Maximum degenerate UV ratio must be in [0, 1].")
    if max_stretch_ratio is not None and (
        not np.isfinite(max_stretch_ratio) or max_stretch_ratio<1.0
    ):
        raise GeometryError("Maximum UV stretch ratio must be finite and >= 1.")
    report=uv_quality_report(
        mesh,check_overlaps=check_overlaps,
        overlap_tolerance=overlap_tolerance,
        uv_area_tolerance=uv_area_tolerance,
    )
    count=max(report["triangle_count"],1)
    degenerate_ratio=report["degenerate_uv_triangles"]/count
    if degenerate_ratio>max_degenerate_ratio+1e-12:
        raise GeometryError(
            f"UV layout contains {report['degenerate_uv_triangles']} "
            "degenerate UV triangle(s)."
        )
    if require_unit_square and not report["inside_unit_square"]:
        raise GeometryError("UV coordinates extend outside the unit square.")
    if check_overlaps and not allow_overlaps:
        if report["overlap_check_truncated"]:
            raise GeometryError("UV overlap validation reached its safety limit.")
        if report["overlap_pair_count"]:
            raise GeometryError(
                f"UV layout contains {report['overlap_pair_count']} "
                "overlapping triangle pair(s)."
            )
    measured=report["stretch_ratio_p95"]
    if (max_stretch_ratio is not None and measured is not None and
        measured>max_stretch_ratio):
        raise GeometryError(
            f"UV stretch p95 {measured:.4g} exceeds "
            f"the allowed ratio {max_stretch_ratio:.4g}."
        )
    return report
