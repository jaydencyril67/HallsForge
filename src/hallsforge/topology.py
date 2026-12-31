"""Polygon topology inspection and attribute-aware mesh operations."""
import numpy as np

from .errors import GeometryError
from .mesh import Mesh


def _face_normal(points):
    points=np.asarray(points,dtype=float)
    normal=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
    length=np.linalg.norm(normal)
    if not np.isfinite(length) or length<1e-12:
        raise GeometryError("Face has no stable normal.")
    return normal/length


def face_adjacency(mesh: Mesh):
    adjacency={}
    for face_index,face in enumerate(mesh.faces):
        for a,b in zip(face,face[1:]+face[:1]):
            adjacency.setdefault((min(a,b),max(a,b)),[]).append(face_index)
    return adjacency


def topology_report(mesh: Mesh):
    """Summarize boundary, manifold, orientation and connected-component topology."""
    adjacency=face_adjacency(mesh)
    records={}
    offsets=np.cumsum([0]+[len(face) for face in mesh.faces[:-1]]).tolist()
    for fi,face in enumerate(mesh.faces):
        for local,a in enumerate(face):
            b=face[(local+1)%len(face)]
            edge=(min(a,b),max(a,b))
            direction=1 if (a,b)==edge else -1
            records.setdefault(edge,[]).append((fi,direction))
    boundary=[edge for edge,incident in adjacency.items() if len(incident)==1]
    non_manifold=[edge for edge,incident in adjacency.items() if len(incident)>2]
    orientation_conflicts=[]
    for edge,incident in records.items():
        if len(incident)==2 and incident[0][1]==incident[1][1]:
            orientation_conflicts.append(edge)
    face_graph=[set() for _ in mesh.faces]
    for incident in adjacency.values():
        if len(incident)==2:
            a,b=incident
            face_graph[a].add(b)
            face_graph[b].add(a)
    components=[]
    unseen=set(range(mesh.face_count))
    while unseen:
        seed=min(unseen)
        unseen.remove(seed)
        stack=[seed]
        group=[]
        while stack:
            fi=stack.pop()
            group.append(fi)
            for neighbor in face_graph[fi]:
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    stack.append(neighbor)
        components.append(tuple(sorted(group)))
    used={vertex for face in mesh.faces for vertex in face}
    isolated=sorted(set(range(mesh.vertex_count))-used)
    return {
        "vertex_count":mesh.vertex_count,
        "edge_count":len(adjacency),
        "face_count":mesh.face_count,
        "boundary_edge_count":len(boundary),
        "boundary_edges":tuple(boundary),
        "non_manifold_edge_count":len(non_manifold),
        "non_manifold_edges":tuple(non_manifold),
        "orientation_conflict_count":len(orientation_conflicts),
        "orientation_conflicts":tuple(orientation_conflicts),
        "isolated_vertex_indices":tuple(isolated),
        "face_component_count":len(components),
        "face_components":tuple(components),
        "euler_characteristic":mesh.vertex_count-len(adjacency)+mesh.face_count,
        "is_closed":not boundary and not non_manifold,
        "is_manifold":not non_manifold,
        "is_consistently_oriented":not orientation_conflicts,
    }


def validate_topology(mesh: Mesh,*,require_manifold=False,require_closed=False,
                      require_consistent_orientation=False):
    """Validate requested topology constraints and return the topology report."""
    report=topology_report(mesh)
    if require_manifold and not report["is_manifold"]:
        raise GeometryError("Mesh contains non-manifold edges.")
    if require_closed and not report["is_closed"]:
        raise GeometryError("Mesh contains boundary or non-manifold edges.")
    if require_consistent_orientation and not report["is_consistently_oriented"]:
        raise GeometryError("Mesh contains inconsistent shared-edge winding.")
    return report


def edge_ring(mesh: Mesh,edge):
    """Return the connected ring of opposite edges across adjacent quad faces."""
    adjacency=face_adjacency(mesh)
    if len(edge)!=2:
        raise GeometryError("An edge must contain two vertex indices.")
    start=tuple(sorted(map(int,edge)))
    if start not in adjacency:
        raise GeometryError(f"Start edge {start} is not part of the mesh.")
    found={start}
    pending=[start]
    while pending:
        current=pending.pop()
        incident=adjacency[current]
        if len(incident)>2:
            raise GeometryError(f"Edge {current} is non-manifold.")
        for fi in incident:
            face=mesh.faces[fi]
            if len(face)!=4:
                raise GeometryError(f"Edge ring reached non-quad face {fi}.")
            pos=next(i for i in range(4)
                     if tuple(sorted((face[i],face[(i+1)%4])))==current)
            opposite=tuple(sorted((face[(pos+2)%4],face[(pos+3)%4])))
            if opposite not in found:
                found.add(opposite)
                pending.append(opposite)
    return tuple(sorted(found))


def edge_loop(mesh: Mesh,edge):
    """Trace an ordered edge path through quad faces using the straightest continuation."""
    adjacency=face_adjacency(mesh)
    if len(edge)!=2:
        raise GeometryError("An edge must contain two vertex indices.")
    start=tuple(sorted(map(int,edge)))
    if start not in adjacency:
        raise GeometryError(f"Start edge {start} is not part of the mesh.")
    if len(adjacency[start])>2:
        raise GeometryError("Edge loop cannot cross a non-manifold edge.")

    def walk(first,origin,blocked):
        result=[]
        current=first
        vertex=origin
        visited=set(blocked)
        while True:
            other=current[1] if current[0]==vertex else current[0]
            incoming=mesh.vertices[other]-mesh.vertices[vertex]
            incoming_length=np.linalg.norm(incoming)
            if incoming_length<1e-12:
                break
            incoming/=incoming_length
            candidates=set()
            for fi in adjacency[current]:
                face=mesh.faces[fi]
                if len(face)!=4:
                    continue
                pos=face.index(vertex)
                for candidate_vertex in (face[pos-1],face[(pos+1)%4]):
                    candidate=tuple(sorted((vertex,candidate_vertex)))
                    if candidate!=current and candidate not in visited:
                        candidates.add(candidate)
            if not candidates:
                break
            scored=[]
            for candidate in candidates:
                endpoint=candidate[1] if candidate[0]==vertex else candidate[0]
                direction=mesh.vertices[endpoint]-mesh.vertices[vertex]
                length=np.linalg.norm(direction)
                if length<1e-12:
                    continue
                score=float(np.dot(-incoming,direction/length))
                scored.append((score,candidate,endpoint))
            if not scored:
                break
            scored.sort(key=lambda item:(-item[0],item[1]))
            _,nxt,endpoint=scored[0]
            result.append(nxt)
            visited.add(nxt)
            current,vertex=nxt,endpoint
        return result

    left=walk(start,start[0],{start})
    right=walk(start,start[1],{start,*left})
    return tuple(list(reversed(left))+[start]+right)


def triangulate_mesh(mesh: Mesh):
    triangles=mesh.triangulated_faces()
    corner_ids=mesh.triangulated_corner_indices()
    face_sources=np.repeat(np.arange(mesh.face_count),
                           [len(face)-2 for face in mesh.faces])
    corner_attrs={k:v[corner_ids.reshape(-1)] for k,v in mesh.corner_attributes.items()}
    corner_uvs=None if mesh.corner_uvs is None else mesh.corner_uvs[corner_ids.reshape(-1)]
    return Mesh(mesh.vertices,triangles,mesh.uvs,corner_uvs,mesh.vertex_attributes,
                {k:v[face_sources] for k,v in mesh.face_attributes.items()},corner_attrs)


def _group_values(values,groups):
    output=[]
    for group in groups:
        if values.dtype.kind in "biuUS":
            output.append(values[group[0]])
        else:
            output.append(np.mean(values[group],axis=0))
    return np.asarray(output)


def merge_vertices(mesh: Mesh,tolerance=1e-8):
    """Weld nearby positions while keeping surviving face-corner data aligned."""
    if not np.isfinite(tolerance) or tolerance<=0:
        raise GeometryError("Weld tolerance must be positive and finite.")
    buckets={}
    remap=np.empty(mesh.vertex_count,dtype=np.int64)
    points=[]
    groups=[]
    for i,point in enumerate(mesh.vertices):
        key=tuple(np.floor(point/tolerance+0.5).astype(np.int64))
        if key not in buckets:
            buckets[key]=len(points)
            points.append(point.copy())
            groups.append([])
        remap[i]=buckets[key]
        groups[remap[i]].append(i)
    faces=[]
    kept_faces=[]
    corner_ids=[]
    offset=0
    for fi,face in enumerate(mesh.faces):
        mapped=[]
        source_corners=[]
        for local,vertex in enumerate(face):
            new_vertex=int(remap[vertex])
            if mapped and mapped[-1]==new_vertex:
                continue
            mapped.append(new_vertex)
            source_corners.append(offset+local)
        if len(mapped)>1 and mapped[0]==mapped[-1]:
            mapped.pop()
            source_corners.pop()
        if len(set(mapped))>=3:
            faces.append(tuple(mapped))
            kept_faces.append(fi)
            corner_ids.extend(source_corners)
        offset+=len(face)
    if not faces:
        raise GeometryError("Welding collapsed every face in the mesh.")
    vertex_attrs={k:_group_values(v,groups) for k,v in mesh.vertex_attributes.items()}
    uvs=None if mesh.uvs is None else _group_values(mesh.uvs,groups)
    corner_uvs=None if mesh.corner_uvs is None else mesh.corner_uvs[np.asarray(corner_ids)]
    return Mesh(np.asarray(points),faces,uvs,corner_uvs,vertex_attrs,
                {k:v[kept_faces] for k,v in mesh.face_attributes.items()},
                {k:v[np.asarray(corner_ids)] for k,v in mesh.corner_attributes.items()})


def remove_degenerate_faces(mesh: Mesh,area_epsilon=1e-12):
    if not np.isfinite(area_epsilon) or area_epsilon<0:
        raise GeometryError("Area epsilon must be finite and non-negative.")
    kept=[]
    for index,face in enumerate(mesh.faces):
        points=mesh.vertices[np.asarray(face)]
        area=0.5*np.linalg.norm(np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0))
        if area>area_epsilon:
            kept.append(index)
    if not kept:
        raise GeometryError("No non-degenerate faces remain.")
    faces=[mesh.faces[i] for i in kept]
    corner_ids=np.concatenate([
        np.arange(sum(len(f) for f in mesh.faces[:i]),
                  sum(len(f) for f in mesh.faces[:i+1])) for i in kept])
    corner_uvs=None if mesh.corner_uvs is None else mesh.corner_uvs[corner_ids]
    return Mesh(mesh.vertices,faces,mesh.uvs,corner_uvs,mesh.vertex_attributes,
                {k:v[kept] for k,v in mesh.face_attributes.items()},
                {k:v[corner_ids] for k,v in mesh.corner_attributes.items()})


def extrude_face(mesh: Mesh,face_index: int,distance: float):
    """Extrude a polygon face and carry its vertex, face and corner data."""
    if int(face_index)!=face_index or not 0<=face_index<mesh.face_count:
        raise GeometryError("Face index is outside the mesh.")
    if not np.isfinite(distance) or abs(distance)<1e-12:
        raise GeometryError("Extrusion distance must be finite and non-zero.")
    face=mesh.faces[int(face_index)]
    selected=mesh.vertices[np.asarray(face)]
    normal=_face_normal(selected)
    offset=normal*float(distance)
    new_vertices=np.vstack((mesh.vertices,selected+offset))
    new_ids=list(range(mesh.vertex_count,mesh.vertex_count+len(face)))
    faces=[f for i,f in enumerate(mesh.faces) if i!=face_index]
    kept_faces=[i for i in range(mesh.face_count) if i!=face_index]
    faces.append(tuple(new_ids))
    face_sources=kept_faces+[face_index]
    for i in range(len(face)):
        j=(i+1)%len(face)
        faces.append((face[i],face[j],new_ids[j],new_ids[i]))
        face_sources.append(face_index)
    old_offsets=np.cumsum([0]+[len(f) for f in mesh.faces[:-1]]).tolist()
    source_corner=[(old_offsets[face_index]+i,old_offsets[face_index]+i,0.0)
                   for i in range(len(face))]
    corner_sources=[]
    for fi in kept_faces:
        start=old_offsets[fi]
        corner_sources.extend((start+i,start+i,0.0) for i in range(len(mesh.faces[fi])))
    corner_sources.extend(source_corner)
    for i in range(len(face)):
        j=(i+1)%len(face)
        corner_sources.extend((source_corner[i],source_corner[j],
                               source_corner[j],source_corner[i]))
    def interpolate(array,sources):
        if array is None:
            return None
        out=[]
        for a,b,t in sources:
            if array.dtype.kind in "biuUS":
                out.append(array[a] if t<0.5 else array[b])
            else:
                out.append(array[a]*(1-t)+array[b]*t)
        return np.asarray(out)
    vertex_sources=[(i,i,0.0) for i in range(mesh.vertex_count)]
    vertex_sources.extend((v,v,0.0) for v in face)
    uvs=interpolate(mesh.uvs,vertex_sources)
    vattrs={k:interpolate(v,vertex_sources) for k,v in mesh.vertex_attributes.items()}
    fattrs={k:v[np.asarray(face_sources)] for k,v in mesh.face_attributes.items()}
    cuvs=interpolate(mesh.corner_uvs,corner_sources)
    cattrs={k:interpolate(v,corner_sources) for k,v in mesh.corner_attributes.items()}
    return Mesh(new_vertices,faces,uvs,cuvs,vattrs,fattrs,cattrs)
