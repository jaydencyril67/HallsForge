"""Mesh modifiers: multi-segment convex bevel and Catmull-Clark subdivision."""
import numpy as np
from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency


def _face_normal(points):
    points=np.asarray(points,dtype=float)
    normal=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
    length=np.linalg.norm(normal)
    if not np.isfinite(length) or length<1e-12: raise GeometryError("Face has no stable normal.")
    return normal/length


def _dedupe_points(points,tolerance):
    out=[]
    for p in points:
        if not any(np.linalg.norm(p-q)<=tolerance for q in out): out.append(np.asarray(p,dtype=float))
    return out


def _clean_polygon(points,tolerance):
    cleaned=[]
    for p in points:
        if not cleaned or np.linalg.norm(p-cleaned[-1])>tolerance: cleaned.append(p)
    if len(cleaned)>1 and np.linalg.norm(cleaned[0]-cleaned[-1])<=tolerance: cleaned.pop()
    changed=True
    while changed and len(cleaned)>3:
        changed=False
        for i in range(len(cleaned)):
            a,b,c=cleaned[i-1],cleaned[i],cleaned[(i+1)%len(cleaned)]
            ab,bc=b-a,c-b
            if np.linalg.norm(np.cross(ab,bc))<=tolerance*(np.linalg.norm(ab)+np.linalg.norm(bc)):
                del cleaned[i]; changed=True; break
    return cleaned


def _clip_polygons(polygons,normal,limit,tolerance):
    output=[]; intersections=[]
    for poly in polygons:
        clipped=[]; previous=poly[-1]
        prev_inside=float(np.dot(normal,previous))<=limit+tolerance
        for current in poly:
            cur_inside=float(np.dot(normal,current))<=limit+tolerance
            if cur_inside!=prev_inside:
                direction=current-previous; denom=float(np.dot(normal,direction))
                if abs(denom)>1e-15:
                    point=previous+((limit-float(np.dot(normal,previous)))/denom)*direction
                    clipped.append(point); intersections.append(point)
            if cur_inside: clipped.append(current)
            previous,prev_inside=current,cur_inside
        clipped=_clean_polygon(clipped,tolerance)
        if len(clipped)>=3: output.append(clipped)
    cap=_dedupe_points(intersections,tolerance*4)
    if len(cap)>=3:
        center=np.mean(cap,axis=0)
        reference=np.array([1.0,0,0]) if abs(normal[0])<0.8 else np.array([0,1.0,0])
        u=np.cross(reference,normal); u/=np.linalg.norm(u); v=np.cross(normal,u)
        cap.sort(key=lambda p:np.arctan2(np.dot(p-center,v),np.dot(p-center,u)))
        output.append(cap)
    return output


def _slerp(a,b,t):
    dot=float(np.clip(np.dot(a,b),-1.0,1.0)); angle=np.arccos(dot)
    if angle<1e-8:
        result=(1-t)*a+t*b
    else:
        result=np.sin((1-t)*angle)/np.sin(angle)*a+np.sin(t*angle)/np.sin(angle)*b
    return result/np.linalg.norm(result)


def bevel_edges(mesh: Mesh,width,edges=None,tolerance=1e-8,segments=1):
    """Chamfer selected edges on a closed convex mesh.

    Width may be a scalar or a mapping from canonical (low_vertex, high_vertex)
    edge pairs to independent widths. segments=1 creates a planar chamfer;
    larger values create a faceted rounded profile. Open and concave inputs are
    rejected intentionally instead of returning unreliable geometry.
    """
    if int(segments)!=segments or segments<1 or segments>16:
        raise GeometryError("Bevel segments must be an integer from 1 to 16.")
    if not np.isfinite(tolerance) or tolerance<=0: raise GeometryError("Bevel tolerance must be positive and finite.")
    adjacency=face_adjacency(mesh)
    if any(len(fs)!=2 for fs in adjacency.values()):
        raise GeometryError("Edge bevel currently requires a closed two-manifold mesh.")
    normals=[_face_normal(mesh.vertices[np.asarray(f)]) for f in mesh.faces]
    for fi,face in enumerate(mesh.faces):
        plane_point=mesh.vertices[face[0]]
        if np.max((mesh.vertices-plane_point)@normals[fi])>tolerance*10:
            raise GeometryError("Edge bevel currently supports convex meshes with outward face winding.")
    if isinstance(width,dict):
        chosen=list(width) if edges is None else [tuple(sorted(map(int,e))) for e in edges]
        widths={tuple(sorted(map(int,k))):float(v) for k,v in width.items()}
    else:
        chosen=mesh.edges.tolist() if edges is None else [tuple(sorted(map(int,e))) for e in edges]
        widths={tuple(sorted(map(int,e))):float(width) for e in chosen}
    if not chosen: return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)
    planes=[]
    for raw in chosen:
        if len(raw)!=2: raise GeometryError("Each bevel edge must contain two vertex indices.")
        edge=tuple(sorted(map(int,raw)))
        if edge not in adjacency: raise GeometryError(f"Edge {edge} is not part of this mesh.")
        w=widths.get(edge)
        if w is None or not np.isfinite(w) or w<=0:
            raise GeometryError(f"Bevel width for edge {edge} must be positive and finite.")
        f0,f1=adjacency[edge]; n0,n1=normals[f0],normals[f1]
        cosine=float(np.clip(np.dot(n0,n1),-1.0,1.0))
        if cosine<-0.999: raise GeometryError(f"Edge {edge} has an undefined bevel angle.")
        center=(mesh.vertices[edge[0]]+mesh.vertices[edge[1]])*0.5-w*(n0+n1)/(1.0+cosine)
        for step in range(1,int(segments)+1):
            normal=_slerp(n0,n1,step/(int(segments)+1))
            planes.append((normal,float(np.dot(normal,center)+w)))
    polygons=[mesh.vertices[np.asarray(face)].copy() for face in mesh.faces]
    for normal,limit in planes:
        polygons=_clip_polygons(polygons,normal,limit,tolerance)
        if not polygons: raise GeometryError("Bevel width collapsed the mesh.")
    points=[]; lookup={}; faces=[]
    for poly in polygons:
        face=[]
        for point in poly:
            key=tuple(np.rint(np.asarray(point)/tolerance).astype(np.int64))
            if key not in lookup:
                lookup[key]=len(points); points.append(np.asarray(point,dtype=float))
            idx=lookup[key]
            if not face or face[-1]!=idx: face.append(idx)
        if len(face)>1 and face[0]==face[-1]: face.pop()
        if len(set(face))>=3: faces.append(tuple(face))
    if len(points)<4 or not faces: raise GeometryError("Bevel produced an invalid mesh.")
    return Mesh(np.asarray(points),faces)


def subdivide_catmull_clark(mesh: Mesh,iterations=1):
    """Apply Catmull-Clark subdivision to polygon faces (boundary-aware)."""
    if int(iterations)!=iterations or iterations<1 or iterations>6:
        raise GeometryError("Subdivision iterations must be an integer from 1 to 6.")
    result=mesh
    for _ in range(int(iterations)): result=_catmull_clark_once(result)
    return result


def _catmull_clark_once(mesh):
    adjacency=face_adjacency(mesh)
    face_points=np.asarray([np.mean(mesh.vertices[np.asarray(f)],axis=0) for f in mesh.faces])
    edge_points={}; vertex_edges=[[] for _ in range(mesh.vertex_count)]; vertex_faces=[[] for _ in range(mesh.vertex_count)]
    for fi,face in enumerate(mesh.faces):
        for v in face: vertex_faces[v].append(fi)
    for edge,faces in adjacency.items():
        a,b=edge; vertex_edges[a].append(edge); vertex_edges[b].append(edge)
        midpoint=(mesh.vertices[a]+mesh.vertices[b])*0.5
        edge_points[edge]=midpoint if len(faces)==1 else (mesh.vertices[a]+mesh.vertices[b]+face_points[faces[0]]+face_points[faces[1]])*0.25
    new_vertices=[]
    for vi,p in enumerate(mesh.vertices):
        boundary_neighbors=[]
        for edge in vertex_edges[vi]:
            if len(adjacency[edge])==1: boundary_neighbors.append(edge[0] if edge[1]==vi else edge[1])
        if len(boundary_neighbors) not in (0,2):
            raise GeometryError("Catmull-Clark requires manifold boundary vertices with exactly two boundary edges.")
        if len(boundary_neighbors)==2:
            n1,n2=mesh.vertices[boundary_neighbors]; new_vertices.append((6*p+n1+n2)/8)
        elif not vertex_faces[vi]: new_vertices.append(p.copy())
        else:
            adjacent_faces=vertex_faces[vi]; F=np.mean(face_points[adjacent_faces],axis=0)
            R=np.mean([edge_points[e] for e in vertex_edges[vi]],axis=0); n=len(adjacent_faces)
            new_vertices.append((F+2*R+(n-3)*p)/n)
    vertex_ids=list(range(mesh.vertex_count)); edge_ids={}
    for edge,point in edge_points.items(): edge_ids[edge]=len(new_vertices); new_vertices.append(point)
    face_ids=[]
    for point in face_points: face_ids.append(len(new_vertices)); new_vertices.append(point)
    new_faces=[]
    for fi,face in enumerate(mesh.faces):
        for i,v in enumerate(face):
            nxt=face[(i+1)%len(face)]; prev=face[i-1]
            e_next=edge_ids[(min(v,nxt),max(v,nxt))]
            e_prev=edge_ids[(min(prev,v),max(prev,v))]
            new_faces.append((vertex_ids[v],e_next,face_ids[fi],e_prev))
    return Mesh(np.asarray(new_vertices),new_faces)
