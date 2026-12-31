"""Mesh modifiers: profile bevels and attribute-aware Catmull-Clark subdivision."""
import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .topology import face_adjacency


def _face_normal(points):
    points=np.asarray(points,dtype=float)
    normal=np.sum(np.cross(points,np.roll(points,-1,axis=0)),axis=0)
    length=np.linalg.norm(normal)
    if length<1e-12:
        raise GeometryError("Face has no stable normal.")
    return normal/length


def _dedupe_points(points,tolerance):
    out=[]
    for point in points:
        if not any(np.linalg.norm(point-other)<=tolerance for other in out):
            out.append(np.asarray(point,dtype=float))
    return out


def _clean_polygon(points,tolerance):
    cleaned=[]
    for point in points:
        if not cleaned or np.linalg.norm(point-cleaned[-1])>tolerance:
            cleaned.append(point)
    if len(cleaned)>1 and np.linalg.norm(cleaned[0]-cleaned[-1])<=tolerance:
        cleaned.pop()
    changed=True
    while changed and len(cleaned)>3:
        changed=False
        for i in range(len(cleaned)):
            a,b,c=cleaned[i-1],cleaned[i],cleaned[(i+1)%len(cleaned)]
            ab,bc=b-a,c-b
            if np.linalg.norm(np.cross(ab,bc))<=tolerance*(np.linalg.norm(ab)+np.linalg.norm(bc)):
                del cleaned[i]
                changed=True
                break
    return cleaned


def _clip_polygons(polygons,normal,limit,tolerance):
    output=[]
    intersections=[]
    for poly in polygons:
        clipped=[]
        previous=poly[-1]
        prev_inside=float(np.dot(normal,previous))<=limit+tolerance
        for current in poly:
            cur_inside=float(np.dot(normal,current))<=limit+tolerance
            if cur_inside!=prev_inside:
                direction=current-previous
                denominator=float(np.dot(normal,direction))
                if abs(denominator)>1e-15:
                    point=previous+((limit-float(np.dot(normal,previous)))/denominator)*direction
                    clipped.append(point)
                    intersections.append(point)
            if cur_inside:
                clipped.append(current)
            previous,prev_inside=current,cur_inside
        clipped=_clean_polygon(clipped,tolerance)
        if len(clipped)>=3:
            output.append(clipped)
    cap=_dedupe_points(intersections,tolerance*4)
    if len(cap)>=3:
        center=np.mean(cap,axis=0)
        reference=np.array([1.0,0,0]) if abs(normal[0])<0.8 else np.array([0,1.0,0])
        u=np.cross(reference,normal)
        u/=np.linalg.norm(u)
        v=np.cross(normal,u)
        cap.sort(key=lambda point:np.arctan2(np.dot(point-center,v),np.dot(point-center,u)))
        output.append(cap)
    return output


def _slerp(a,b,t):
    dot=float(np.clip(np.dot(a,b),-1.0,1.0))
    angle=np.arccos(dot)
    if angle<1e-8:
        result=(1-t)*a+t*b
    else:
        result=np.sin((1-t)*angle)/np.sin(angle)*a+np.sin(t*angle)/np.sin(angle)*b
    return result/np.linalg.norm(result)


def _profile_parameter(t,profile):
    power=np.exp((float(profile)-0.5)*4.0)
    left=t**power
    right=(1.0-t)**power
    return left/(left+right)


def bevel_edges(mesh: Mesh,width,edges=None,tolerance=1e-8,segments=1,profile=0.5):
    """Bevel selected edges on closed convex meshes with controllable rounded profiles.

    Width may be a scalar or a mapping from canonical edge pairs to independent
    widths. A segment count greater than one builds a faceted rounded profile.
    profile=0.5 gives the neutral circular distribution; lower values concentrate
    profile samples toward the center, higher values toward the ends. The current
    geometric kernel intentionally rejects open and concave inputs.
    """
    if int(segments)!=segments or segments<1 or segments>32:
        raise GeometryError("Bevel segments must be an integer from 1 to 32.")
    if not np.isfinite(profile) or not 0<=profile<=1:
        raise GeometryError("Bevel profile must be in [0, 1].")
    if not np.isfinite(tolerance) or tolerance<=0:
        raise GeometryError("Bevel tolerance must be positive and finite.")
    adjacency=face_adjacency(mesh)
    if any(len(fs)!=2 for fs in adjacency.values()):
        raise GeometryError("Edge bevel currently requires a closed two-manifold mesh.")
    normals=[_face_normal(mesh.vertices[np.asarray(face)]) for face in mesh.faces]
    for fi,face in enumerate(mesh.faces):
        plane_point=mesh.vertices[face[0]]
        if np.max((mesh.vertices-plane_point)@normals[fi])>tolerance*10:
            raise GeometryError("Edge bevel currently supports convex meshes with outward face winding.")
    if isinstance(width,dict):
        chosen=list(width) if edges is None else [tuple(sorted(map(int,e))) for e in edges]
        widths={tuple(sorted(map(int,key))):float(value) for key,value in width.items()}
    else:
        chosen=mesh.edges.tolist() if edges is None else [tuple(sorted(map(int,e))) for e in edges]
        widths={tuple(sorted(map(int,key))):float(width) for key in chosen}
    if not chosen:
        return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                    mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)
    planes=[]
    for raw in chosen:
        if len(raw)!=2:
            raise GeometryError("Each bevel edge must contain two vertex indices.")
        edge=tuple(sorted(map(int,raw)))
        if edge not in adjacency:
            raise GeometryError(f"Edge {edge} is not part of this mesh.")
        value=widths.get(edge)
        if value is None or not np.isfinite(value) or value<=0:
            raise GeometryError(f"Bevel width for edge {edge} must be positive and finite.")
        face_a,face_b=adjacency[edge]
        normal_a,normal_b=normals[face_a],normals[face_b]
        cosine=float(np.clip(np.dot(normal_a,normal_b),-1.0,1.0))
        if cosine<-0.999:
            raise GeometryError(f"Edge {edge} has an undefined bevel angle.")
        center=(mesh.vertices[edge[0]]+mesh.vertices[edge[1]])*0.5-value*(normal_a+normal_b)/(1.0+cosine)
        for step in range(1,int(segments)+1):
            t=_profile_parameter(step/(int(segments)+1),profile)
            normal=_slerp(normal_a,normal_b,t)
            planes.append((normal,float(np.dot(normal,center)+value)))
    polygons=[mesh.vertices[np.asarray(face)].copy() for face in mesh.faces]
    for normal,limit in planes:
        polygons=_clip_polygons(polygons,normal,limit,tolerance)
        if not polygons:
            raise GeometryError("Bevel width collapsed the mesh.")
    points=[]
    lookup={}
    faces=[]
    for polygon in polygons:
        face=[]
        for point in polygon:
            key=tuple(np.rint(np.asarray(point)/tolerance).astype(np.int64))
            if key not in lookup:
                lookup[key]=len(points)
                points.append(np.asarray(point,dtype=float))
            index=lookup[key]
            if not face or face[-1]!=index:
                face.append(index)
        if len(face)>1 and face[0]==face[-1]:
            face.pop()
        if len(set(face))>=3:
            faces.append(tuple(face))
    if len(points)<4 or not faces:
        raise GeometryError("Bevel produced an invalid mesh.")
    return _restore_bevel_data(mesh,np.asarray(points),faces)


def _closest_triangle_weights(point,triangles):
    """Find a nearby source triangle and stable clamped barycentric weights."""
    best_distance=float("inf")
    best_index=-1
    best_weights=None
    p=np.asarray(point,dtype=float)
    for index,triangle in enumerate(triangles):
        a,b,c=triangle
        v0=b-a
        v1=c-a
        v2=p-a
        d00=float(np.dot(v0,v0))
        d01=float(np.dot(v0,v1))
        d11=float(np.dot(v1,v1))
        d20=float(np.dot(v2,v0))
        d21=float(np.dot(v2,v1))
        denominator=d00*d11-d01*d01
        if abs(denominator)<1e-18:
            continue
        v=(d11*d20-d01*d21)/denominator
        w=(d00*d21-d01*d20)/denominator
        weights=np.array([1.0-v-w,v,w])
        clamped=np.maximum(weights,0.0)
        total=float(clamped.sum())
        if total<1e-15:
            continue
        clamped/=total
        closest=clamped @ np.asarray([a,b,c])
        distance=float(np.dot(p-closest,p-closest))
        if distance<best_distance:
            best_distance=distance
            best_index=index
            best_weights=clamped
    if best_index<0:
        raise GeometryError("Could not map bevel output data to a source surface triangle.")
    return best_index,best_weights


def _weighted_sample(values,indices,weights):
    samples=np.asarray(values)[np.asarray(indices,dtype=int)]
    if samples.dtype.kind in "biuUS":
        return samples[int(np.argmax(weights))]
    return np.tensordot(weights,samples,axes=(0,0))


def _restore_bevel_data(source,vertices,faces):
    """Transfer vertex, face and loop data from the nearest source surface triangles."""
    triangles=source.vertices[source.triangulated_faces()]
    triangle_loops=source.triangulated_corner_indices()
    face_sources=np.repeat(np.arange(source.face_count),
                           [len(face)-2 for face in source.faces])
    point_sources=[_closest_triangle_weights(point,triangles) for point in vertices]
    vertex_uvs=None
    if source.uvs is not None:
        vertex_uvs=np.asarray([
            _weighted_sample(source.uvs,source.triangulated_faces()[index],weights)
            for index,weights in point_sources
        ])
    vertex_attributes={
        name:np.asarray([
            _weighted_sample(values,source.triangulated_faces()[index],weights)
            for index,weights in point_sources
        ])
        for name,values in source.vertex_attributes.items()
    }
    face_sources_out=[]
    corner_uvs=[]
    corner_attributes={name:[] for name in source.corner_attributes}
    vertex_triangles=source.triangulated_faces()
    for face in faces:
        center=np.mean(np.asarray(vertices)[np.asarray(face)],axis=0)
        tri_index,_=_closest_triangle_weights(center,triangles)
        source_face=int(face_sources[tri_index])
        face_sources_out.append(source_face)
        for vertex_index in face:
            tri_index_corner,weights=_closest_triangle_weights(vertices[vertex_index],triangles)
            triangle=vertex_triangles[tri_index_corner]
            loops=triangle_loops[tri_index_corner]
            if source.corner_uvs is not None:
                corner_uvs.append(_weighted_sample(source.corner_uvs,loops,weights))
            for name,values in source.corner_attributes.items():
                corner_attributes[name].append(_weighted_sample(values,loops,weights))
    face_attributes={
        name:np.asarray(values)[np.asarray(face_sources_out)]
        for name,values in source.face_attributes.items()
    }
    return Mesh(np.asarray(vertices),faces,vertex_uvs,
                np.asarray(corner_uvs) if source.corner_uvs is not None else None,
                vertex_attributes,face_attributes,
                {name:np.asarray(values) for name,values in corner_attributes.items()})


def _blend_attribute(values,a,b,t=0.5):
    if values.dtype.kind in "biuUS":
        return values[a] if t<0.5 else values[b]
    return values[a]*(1-t)+values[b]*t


def _mean_attribute(values,indices):
    if values.dtype.kind in "biuUS":
        return values[indices[0]]
    return np.mean(values[np.asarray(indices)],axis=0)


def subdivide_catmull_clark(mesh: Mesh,iterations=1):
    """Apply boundary-aware Catmull-Clark subdivision and interpolate mesh data."""
    if int(iterations)!=iterations or iterations<1 or iterations>6:
        raise GeometryError("Subdivision iterations must be an integer from 1 to 6.")
    result=mesh
    for _ in range(int(iterations)):
        result=_catmull_clark_once(result)
    return result


def _catmull_clark_once(mesh):
    adjacency=face_adjacency(mesh)
    face_points=np.asarray([np.mean(mesh.vertices[np.asarray(face)],axis=0)
                            for face in mesh.faces])
    edge_points={}
    vertex_edges=[[] for _ in range(mesh.vertex_count)]
    vertex_faces=[[] for _ in range(mesh.vertex_count)]
    for fi,face in enumerate(mesh.faces):
        for vertex in face:
            vertex_faces[vertex].append(fi)
    for edge,incident_faces in adjacency.items():
        a,b=edge
        vertex_edges[a].append(edge)
        vertex_edges[b].append(edge)
        midpoint=(mesh.vertices[a]+mesh.vertices[b])*0.5
        edge_points[edge]=(midpoint if len(incident_faces)==1 else
            (mesh.vertices[a]+mesh.vertices[b]+face_points[incident_faces[0]]+
             face_points[incident_faces[1]])*0.25)
    new_vertices=[]
    for vi,point in enumerate(mesh.vertices):
        boundary_neighbors=[]
        for edge in vertex_edges[vi]:
            if len(adjacency[edge])==1:
                boundary_neighbors.append(edge[0] if edge[1]==vi else edge[1])
        if len(boundary_neighbors) not in (0,2):
            raise GeometryError("Catmull-Clark requires manifold boundary vertices with exactly two boundary edges.")
        if len(boundary_neighbors)==2:
            n1,n2=mesh.vertices[boundary_neighbors]
            new_vertices.append((6*point+n1+n2)/8)
        elif not vertex_faces[vi]:
            new_vertices.append(point.copy())
        else:
            adjacent_faces=vertex_faces[vi]
            f=np.mean(face_points[adjacent_faces],axis=0)
            r=np.mean([edge_points[edge] for edge in vertex_edges[vi]],axis=0)
            valence=len(adjacent_faces)
            new_vertices.append((f+2*r+(valence-3)*point)/valence)
    vertex_ids=list(range(mesh.vertex_count))
    edge_ids={}
    ordered_edges=list(adjacency)
    for edge in ordered_edges:
        edge_ids[edge]=len(new_vertices)
        new_vertices.append(edge_points[edge])
    face_ids=[]
    for point in face_points:
        face_ids.append(len(new_vertices))
        new_vertices.append(point)
    new_faces=[]
    parent_faces=[]
    new_corner_sources=[]
    offsets=np.cumsum([0]+[len(face) for face in mesh.faces[:-1]]).tolist()
    for fi,face in enumerate(mesh.faces):
        for i,vertex in enumerate(face):
            nxt=face[(i+1)%len(face)]
            prev=face[i-1]
            edge_next=edge_ids[(min(vertex,nxt),max(vertex,nxt))]
            edge_prev=edge_ids[(min(prev,vertex),max(prev,vertex))]
            new_faces.append((vertex_ids[vertex],edge_next,face_ids[fi],edge_prev))
            parent_faces.append(fi)
            current=offsets[fi]+i
            next_corner=offsets[fi]+(i+1)%len(face)
            prev_corner=offsets[fi]+(i-1)%len(face)
            face_corner_ids=list(range(offsets[fi],offsets[fi]+len(face)))
            new_corner_sources.append((current,(current,next_corner,0.5),
                                       tuple(face_corner_ids),(prev_corner,current,0.5)))
    def make_vertex_data(values):
        rows=[values[i] for i in range(mesh.vertex_count)]
        rows.extend(_blend_attribute(values,a,b) for a,b in ordered_edges)
        rows.extend(_mean_attribute(values,list(face)) for face in mesh.faces)
        return np.asarray(rows)
    vertex_uvs=None if mesh.uvs is None else make_vertex_data(mesh.uvs)
    vertex_attrs={k:make_vertex_data(v) for k,v in mesh.vertex_attributes.items()}
    face_attrs={k:np.asarray(v)[np.asarray(parent_faces)]
                for k,v in mesh.face_attributes.items()}
    def make_corner_data(values):
        output=[]
        for v,edge_next,face_ids_local,edge_prev in new_corner_sources:
            output.append(values[v])
            output.append(_blend_attribute(values,*edge_next))
            output.append(_mean_attribute(values,list(face_ids_local)))
            output.append(_blend_attribute(values,*edge_prev))
        return np.asarray(output)
    corner_uvs=None if mesh.corner_uvs is None else make_corner_data(mesh.corner_uvs)
    corner_attrs={k:make_corner_data(v) for k,v in mesh.corner_attributes.items()}
    return Mesh(np.asarray(new_vertices),new_faces,vertex_uvs,corner_uvs,
                vertex_attrs,face_attrs,corner_attrs)
