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


def _rotate_about_axis(vector,axis,angle):
    return (vector*np.cos(angle)+np.cross(axis,vector)*np.sin(angle)+
            axis*np.dot(axis,vector)*(1.0-np.cos(angle)))


def _loop_corner_offsets(mesh):
    return np.cumsum([0]+[len(face) for face in mesh.faces[:-1]]).tolist()


def _edge_face_frame(mesh,face_index,edge):
    """Return an oriented local tangent normal and edge direction for one face.

    Non-planar polygons have no single face normal. The selected boundary edge
    does have a local frame: average the two consistently wound triangle normals
    formed by that edge and its neighboring polygon corners.
    """
    face=mesh.faces[face_index]
    a,b=edge
    for index,(u,v) in enumerate(zip(face,face[1:]+face[:1])):
        if {u,v}!={a,b}:
            continue
        direction=1 if (u,v)==(a,b) else -1
        previous=mesh.vertices[face[index-1]]
        first=mesh.vertices[u]
        second=mesh.vertices[v]
        following=mesh.vertices[face[(index+2)%len(face)]]
        candidates=[]
        first_normal=np.cross(second-first,following-first)
        second_normal=np.cross(first-previous,second-previous)
        for normal in (first_normal,second_normal):
            length=float(np.linalg.norm(normal))
            if length>1e-12:
                candidates.append(normal/length)
        if not candidates:
            raise GeometryError(
                f"Face {face_index} has no stable local normal along edge {edge}."
            )
        if len(candidates)==2:
            if float(np.dot(candidates[0],candidates[1]))<=1e-5:
                raise GeometryError(
                    f"Face {face_index} has an ambiguous local tangent frame along edge {edge}."
                )
            normal=candidates[0]+candidates[1]
            normal/=np.linalg.norm(normal)
        else:
            normal=candidates[0]
        return normal,direction
    raise GeometryError(f"Edge {edge} is not present in face {face_index}.")


def _local_bevel(mesh,widths,chosen,segments,profile,tolerance,
                 boundary_depth=None):
    """Bevel connected edge selections on open or concave polygon surfaces.

    Interior edges use the two local tangent frames adjoining the edge.
    Boundary edges use a one-sided rounded inset, with default depth equal to
    bevel width. Non-planar n-gons are supported because bevel direction is
    computed from the selected edge, not from a global face normal.
    """
    adjacency=face_adjacency(mesh)
    selected=[]
    edge_records={}
    offsets=_loop_corner_offsets(mesh)

    for raw in chosen:
        if len(raw)!=2:
            raise GeometryError("Each bevel edge must contain two vertex indices.")
        edge=tuple(sorted(map(int,raw)))
        if edge in edge_records:
            raise GeometryError(f"Bevel edge {edge} was selected more than once.")
        if edge not in adjacency:
            raise GeometryError(f"Edge {edge} is not part of this mesh.")
        incident=adjacency[edge]
        if len(incident)>2:
            raise GeometryError(
                f"Local bevel cannot safely resolve edge {edge}: "
                f"{len(incident)} incident faces form a branching non-manifold fan."
            )
        if len(incident)==0:
            raise GeometryError(f"Edge {edge} has no incident faces.")
        a,b=edge
        value=widths[edge]
        if not np.isfinite(value) or value<=0:
            raise GeometryError(f"Bevel width for edge {edge} must be positive and finite.")
        axis=mesh.vertices[b]-mesh.vertices[a]
        length=float(np.linalg.norm(axis))
        if length<1e-12:
            raise GeometryError(f"Bevel edge {edge} has zero length.")
        axis/=length

        if len(incident)==1:
            fa=incident[0]
            normal,direction=_edge_face_frame(mesh,fa,edge)
            inward=np.cross(normal,axis*direction)
            inward_length=float(np.linalg.norm(inward))
            if inward_length<1e-12:
                raise GeometryError(f"Boundary bevel edge {edge} has no stable inward direction.")
            inward/=inward_length
            depth=value if boundary_depth is None else float(boundary_depth)
            if not np.isfinite(depth) or depth<0:
                raise GeometryError("boundary_depth must be finite and non-negative.")
            shortest=min(
                float(np.linalg.norm(mesh.vertices[v]-mesh.vertices[other]))
                for v in edge
                for other in mesh.faces[fa]
                if other!=v and tuple(sorted((v,other)))!=edge
            )
            if value>=0.5*shortest:
                raise GeometryError(
                    f"Boundary bevel width for edge {edge} is too large for its adjacent face edges."
                )
            layers_a=[]
            layers_b=[]
            for layer in range(segments+1):
                t=0.0 if layer==0 else 1.0 if layer==segments else _profile_parameter(layer/segments,profile)
                angle=0.5*np.pi*t
                offset=value*(1.0-np.cos(angle))*inward+depth*np.sin(angle)*normal
                layers_a.append(mesh.vertices[a]+offset)
                layers_b.append(mesh.vertices[b]+offset)
            record={
                "edge":edge,"a":a,"b":b,"fa":fa,"fb":None,
                "dir":direction,"boundary":True,
                "layers_a":layers_a,"layers_b":layers_b,
            }
            selected.append(record)
            edge_records[edge]=record
            continue

        fa,fb=incident
        normal_a,direction_a=_edge_face_frame(mesh,fa,edge)
        normal_b,direction_b=_edge_face_frame(mesh,fb,edge)
        if direction_a==direction_b:
            raise GeometryError(f"Bevel edge {edge} has inconsistent adjacent-face winding.")
        inward_a=np.cross(normal_a,axis*direction_a)
        inward_b=np.cross(normal_b,axis*direction_b)
        inward_a/=np.linalg.norm(inward_a)
        inward_b/=np.linalg.norm(inward_b)
        cosine=float(np.clip(np.dot(inward_a,inward_b),-1.0,1.0))
        if cosine>0.9999:
            raise GeometryError(f"Bevel edge {edge} is nearly coplanar and needs no bevel.")
        if cosine<-0.999:
            raise GeometryError(f"Bevel edge {edge} has an unstable 180-degree fold.")
        center=value*(inward_a+inward_b)/(1.0+cosine)
        radius_a=value*inward_a-center
        radius_b=value*inward_b-center
        radius=float(np.linalg.norm(radius_a))
        if radius<1e-12:
            raise GeometryError(f"Bevel edge {edge} has a degenerate profile.")
        angle=float(np.arctan2(np.dot(axis,np.cross(radius_a,radius_b)),
                               np.dot(radius_a,radius_b)))
        endpoint_layers=[]
        for endpoint in edge:
            layers=[]
            for layer in range(segments+1):
                t=0.0 if layer==0 else 1.0 if layer==segments else _profile_parameter(layer/segments,profile)
                offset=center+_rotate_about_axis(radius_a,axis,angle*t)
                layers.append(mesh.vertices[endpoint]+offset)
            endpoint_layers.append(layers)

        shortest=min(
            float(np.linalg.norm(mesh.vertices[v]-mesh.vertices[other]))
            for fi in (fa,fb)
            for v in edge
            for other in mesh.faces[fi]
            if other!=v and tuple(sorted((v,other)))!=edge
        )
        if value>=0.5*shortest:
            raise GeometryError(f"Bevel width for edge {edge} is too large for its adjacent face edges.")
        record={
            "edge":edge,"a":a,"b":b,"fa":fa,"fb":fb,
            "dir":direction_a,"boundary":False,
            "layers_a":endpoint_layers[0],"layers_b":endpoint_layers[1],
        }
        selected.append(record)
        edge_records[edge]=record

    # Mixed open/closed profile chains need a separate junction construction.
    selected_by_vertex={}
    for record in selected:
        for vertex in record["edge"]:
            selected_by_vertex.setdefault(vertex,[]).append(record)
    for vertex,records in selected_by_vertex.items():
        boundary_count=sum(1 for record in records if record["boundary"])
        interior_count=len(records)-boundary_count
        if boundary_count>1:
            raise GeometryError(
                f"Connected boundary bevel junction at vertex {vertex} needs a dedicated corner patch."
            )
        if boundary_count and interior_count:
            raise GeometryError(
                f"Mixed boundary/interior bevel junction at vertex {vertex} is ambiguous."
            )

    vertices=list(mesh.vertices.copy())
    vertex_sources=[]
    endpoint_arcs={}
    corner_spec_by_id={}

    def source_corner(fi,vertex):
        face=mesh.faces[fi]
        try:
            local=face.index(vertex)
        except ValueError as exc:
            raise GeometryError("Bevel lost a source face corner.") from exc
        return offsets[fi]+local

    for record in selected:
        record["ids_a"]=[]
        record["ids_b"]=[]
        for endpoint,layers,key in (
            (record["a"],record["layers_a"],"ids_a"),
            (record["b"],record["layers_b"],"ids_b")
        ):
            ids=[]
            first_layer=1 if record["boundary"] else 0
            if record["boundary"]:
                ids.append(endpoint)
            for layer in range(first_layer,len(layers)):
                vertex_id=len(vertices)
                ids.append(vertex_id)
                vertices.append(layers[layer])
                vertex_sources.append(endpoint)
                if not record["boundary"]:
                    corner_spec_by_id[vertex_id]=(
                        source_corner(record["fa"],endpoint),
                        source_corner(record["fb"],endpoint),
                        layer/segments,
                    )
            record[key]=ids

        if record["boundary"]:
            record["face_endpoint_ids"]={
                (record["fa"],record["a"]):record["ids_a"][-1],
                (record["fa"],record["b"]):record["ids_b"][-1],
            }
            continue

        record["face_endpoint_ids"]={
            (record["fa"],record["a"]):record["ids_a"][0],
            (record["fb"],record["a"]):record["ids_a"][-1],
            (record["fa"],record["b"]):record["ids_b"][0],
            (record["fb"],record["b"]):record["ids_b"][-1],
        }

        if record["dir"]==1:
            endpoint_arcs.setdefault(record["a"],[]).append({
                "ids":list(reversed(record["ids_a"])),
                "start_face":record["fb"],"end_face":record["fa"],
                "record":record,"endpoint":record["a"],
            })
            endpoint_arcs.setdefault(record["b"],[]).append({
                "ids":list(record["ids_b"]),
                "start_face":record["fa"],"end_face":record["fb"],
                "record":record,"endpoint":record["b"],
            })
        else:
            endpoint_arcs.setdefault(record["a"],[]).append({
                "ids":list(record["ids_a"]),
                "start_face":record["fa"],"end_face":record["fb"],
                "record":record,"endpoint":record["a"],
            })
            endpoint_arcs.setdefault(record["b"],[]).append({
                "ids":list(reversed(record["ids_b"])),
                "start_face":record["fb"],"end_face":record["fa"],
                "record":record,"endpoint":record["b"],
            })

    faces=[]
    face_sources=[]
    corner_sources=[]

    for fi,face in enumerate(mesh.faces):
        rebuilt=[]
        rebuilt_sources=[]
        for local,vertex in enumerate(face):
            previous=face[local-1]
            following=face[(local+1)%len(face)]
            previous_record=edge_records.get(tuple(sorted((previous,vertex))))
            next_record=edge_records.get(tuple(sorted((vertex,following))))
            source_id=source_corner(fi,vertex)
            if previous_record is None and next_record is None:
                rebuilt.append(vertex)
                rebuilt_sources.append(source_id)
                continue
            if previous_record is not None:
                rebuilt.append(previous_record["face_endpoint_ids"][(fi,vertex)])
                rebuilt_sources.append(source_id)
            if next_record is not None:
                rebuilt.append(next_record["face_endpoint_ids"][(fi,vertex)])
                rebuilt_sources.append(source_id)
        cleaned=[]
        cleaned_sources=[]
        for vertex_id,source_id in zip(rebuilt,rebuilt_sources):
            if not cleaned or cleaned[-1]!=vertex_id:
                cleaned.append(vertex_id)
                cleaned_sources.append(source_id)
        if len(cleaned)>1 and cleaned[0]==cleaned[-1]:
            cleaned.pop()
            cleaned_sources.pop()
        if len(set(cleaned))<3:
            raise GeometryError(f"Connected bevel trims collapse source face {fi}.")
        for local,vertex_id in enumerate(cleaned):
            next_id=cleaned[(local+1)%len(cleaned)]
            if np.linalg.norm(vertices[vertex_id]-vertices[next_id])<=tolerance:
                raise GeometryError(f"Connected bevel trims collapse an edge of source face {fi}.")
        faces.append(tuple(cleaned))
        face_sources.append(fi)
        corner_sources.extend(cleaned_sources)

    generated_face_sources=[]
    generated_corner_specs=[]

    for record in selected:
        a,b,fa,fb=record["a"],record["b"],record["fa"],record["fb"]
        ca_fa,cb_fa=source_corner(fa,a),source_corner(fa,b)
        if record["boundary"]:
            for layer in range(segments):
                a0,a1=record["ids_a"][layer:layer+2]
                b0,b1=record["ids_b"][layer:layer+2]
                if record["dir"]==1:
                    quad=(a0,b0,b1,a1)
                    source_ids=(ca_fa,cb_fa,cb_fa,ca_fa)
                else:
                    quad=(b0,a0,a1,b1)
                    source_ids=(cb_fa,ca_fa,ca_fa,cb_fa)
                faces.append(quad)
                face_sources.append(None)
                generated_face_sources.append((fa,fa,(layer+0.5)/segments))
                generated_corner_specs.extend(
                    (source_id,source_id,0.0) for source_id in source_ids
                )
            continue

        ca_fb,cb_fb=source_corner(fb,a),source_corner(fb,b)
        for layer in range(segments):
            t0=layer/segments
            t1=(layer+1)/segments
            a0,a1=record["ids_a"][layer:layer+2]
            b0,b1=record["ids_b"][layer:layer+2]
            if record["dir"]==1:
                new_face=(b0,a0,a1,b1)
            else:
                new_face=(a0,b0,b1,a1)
            faces.append(new_face)
            face_sources.append(None)
            generated_face_sources.append((fa,fb,(t0+t1)*0.5))
            for endpoint,layer_t in (
                ((b,layer),t0),((a,layer),t0),
                ((a,layer+1),t1),((b,layer+1),t1)
            ) if record["dir"]==1 else (
                ((a,layer),t0),((b,layer),t0),
                ((b,layer+1),t1),((a,layer+1),t1)
            ):
                vertex,layer_id=endpoint
                pair=(ca_fa,ca_fb) if vertex==a else (cb_fa,cb_fb)
                generated_corner_specs.append((pair[0],pair[1],layer_t))

    for vertex,arcs in endpoint_arcs.items():
        start_lookup={}
        for index,arc in enumerate(arcs):
            if arc["start_face"] in start_lookup:
                raise GeometryError(
                    f"Ambiguous bevel junction at vertex {vertex}: multiple profiles start on face {arc['start_face']}."
                )
            start_lookup[arc["start_face"]]=index
        successor={}
        predecessor={}
        for index,arc in enumerate(arcs):
            next_index=start_lookup.get(arc["end_face"])
            if next_index is not None and next_index!=index:
                if next_index in predecessor and predecessor[next_index]!=index:
                    raise GeometryError(
                        f"Ambiguous bevel junction at vertex {vertex}: more than two profiles meet on one face."
                    )
                successor[index]=next_index
                predecessor[next_index]=index

        visited=set()
        component_starts=[i for i in range(len(arcs)) if i not in predecessor]
        component_starts.extend(i for i in range(len(arcs)) if i not in component_starts)
        for start in component_starts:
            if start in visited:
                continue
            chain=[]
            current=start
            closed=False
            while current not in visited:
                visited.add(current)
                chain.append(current)
                next_index=successor.get(current)
                if next_index is None:
                    break
                if next_index==start:
                    closed=True
                    break
                current=next_index
            ordered_ids=[]
            for arc_index in chain:
                ordered_ids.extend(arcs[arc_index]["ids"])
            if len(set(ordered_ids))!=len(ordered_ids):
                raise GeometryError(
                    f"Bevel junction at vertex {vertex} contains duplicate profile vertices."
                )
            patch=list(ordered_ids) if closed else [vertex]+ordered_ids
            if len(patch)<3:
                raise GeometryError(f"Bevel junction at vertex {vertex} has insufficient profile geometry.")
            faces.append(tuple(patch))
            face_sources.append(None)
            first_record=arcs[chain[0]]["record"]
            generated_face_sources.append((
                first_record["fa"],first_record["fb"],0.5
            ))
            for vertex_id in patch:
                if vertex_id==vertex:
                    endpoint=arcs[chain[0]]["endpoint"]
                    pair=(
                        source_corner(first_record["fa"],endpoint),
                        source_corner(first_record["fb"],endpoint),
                    )
                    generated_corner_specs.append((pair[0],pair[1],0.5))
                else:
                    generated_corner_specs.append(corner_spec_by_id[vertex_id])

    source_vertex_ids=list(range(mesh.vertex_count))+vertex_sources
    vertex_uvs=None if mesh.uvs is None else mesh.uvs[np.asarray(source_vertex_ids)]
    vertex_attributes={name:values[np.asarray(source_vertex_ids)]
                       for name,values in mesh.vertex_attributes.items()}

    face_attributes={}
    for name,values in mesh.face_attributes.items():
        additions=[
            _blend_attribute(values,fa,fb,t)
            for fa,fb,t in generated_face_sources
        ]
        face_attributes[name]=np.concatenate((values,np.asarray(additions)),axis=0)

    def make_corner_domain(values):
        output=[values[index] for index in corner_sources]
        for left,right,t in generated_corner_specs:
            output.append(_blend_attribute(values,left,right,t))
        return np.asarray(output)

    corner_uvs=None if mesh.corner_uvs is None else make_corner_domain(mesh.corner_uvs)
    corner_attributes={
        name:make_corner_domain(values)
        for name,values in mesh.corner_attributes.items()
    }
    return Mesh(np.asarray(vertices),faces,vertex_uvs,corner_uvs,
                vertex_attributes,face_attributes,corner_attributes)


def bevel_edges(mesh: Mesh,width,edges=None,tolerance=1e-8,segments=1,
                profile=0.5,method="auto",boundary_depth=None):
    """Bevel selected edges using a convex clip kernel or a local concave/open kernel.

    The auto kernel retains clipping for closed convex solids. The local kernel
    uses edge-local tangent frames, supports connected interior selections on
    non-planar polygons, and supports one-sided open-boundary bevels.
    Edges with more than two incident faces and ambiguous mixed boundary/interior
    junctions are rejected rather than generating non-manifold geometry.

    boundary_depth controls the normal displacement of boundary bevels. It
    defaults to the bevel width; zero produces a flat inset band.
    """
    if int(segments)!=segments or segments<1 or segments>32:
        raise GeometryError("Bevel segments must be an integer from 1 to 32.")
    if not np.isfinite(profile) or not 0<=profile<=1:
        raise GeometryError("Bevel profile must be in [0, 1].")
    if not np.isfinite(tolerance) or tolerance<=0:
        raise GeometryError("Bevel tolerance must be positive and finite.")
    if method not in ("auto","clip","local"):
        raise GeometryError("Bevel method must be 'auto', 'clip', or 'local'.")
    if boundary_depth is not None and (
        not np.isfinite(boundary_depth) or boundary_depth < 0
    ):
        raise GeometryError("boundary_depth must be finite and non-negative.")
    adjacency=face_adjacency(mesh)
    if isinstance(width,dict):
        widths={tuple(sorted(map(int,key))):float(value) for key,value in width.items()}
        chosen=list(widths) if edges is None else [tuple(sorted(map(int,e))) for e in edges]
    else:
        chosen=[tuple(map(int,e)) for e in mesh.edges.tolist()] if edges is None else [tuple(sorted(map(int,e))) for e in edges]
        widths={tuple(sorted(map(int,key))):float(width) for key in chosen}
    if not chosen:
        return Mesh(mesh.vertices,mesh.faces,mesh.uvs,mesh.corner_uvs,
                    mesh.vertex_attributes,mesh.face_attributes,mesh.corner_attributes)
    for edge in chosen:
        if edge not in adjacency:
            raise GeometryError(f"Edge {edge} is not part of this mesh.")
        if edge not in widths or not np.isfinite(widths[edge]) or widths[edge]<=0:
            raise GeometryError(f"Bevel width for edge {edge} must be positive and finite.")
    closed_manifold=bool(adjacency) and all(len(incident)==2 for incident in adjacency.values())
    convex=False
    if closed_manifold:
        try:
            normals=[_face_normal(mesh.vertices[np.asarray(face)]) for face in mesh.faces]
            convex=all(
                np.max((mesh.vertices-mesh.vertices[face[0]])@normal)<=tolerance*10
                for face,normal in zip(mesh.faces,normals)
            )
        except GeometryError:
            convex=False
    if method=="clip" and not (closed_manifold and convex):
        raise GeometryError("The clip bevel method requires a closed, outward-wound convex mesh.")
    if method=="local" or (method=="auto" and not (closed_manifold and convex)):
        return _local_bevel(
            mesh,widths,chosen,int(segments),float(profile),float(tolerance),
            boundary_depth=boundary_depth,
        )

    normals=[_face_normal(mesh.vertices[np.asarray(face)]) for face in mesh.faces]
    planes=[]
    for edge in chosen:
        incident=adjacency[edge]
        if len(incident)!=2:
            raise GeometryError(f"Clip bevel requires a two-manifold edge: {edge}.")
        face_a,face_b=incident
        normal_a,normal_b=normals[face_a],normals[face_b]
        cosine=float(np.clip(np.dot(normal_a,normal_b),-1.0,1.0))
        if cosine<-0.999:
            raise GeometryError(f"Edge {edge} has an undefined bevel angle.")
        value=widths[edge]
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


def _normalize_crease_edges(mesh: Mesh, crease_edges):
    adjacency = face_adjacency(mesh)
    if crease_edges is None:
        return {}
    items = crease_edges.items() if isinstance(crease_edges, dict) else (
        (edge, 1.0) for edge in crease_edges
    )
    result = {}
    for raw_edge, raw_weight in items:
        if len(raw_edge) != 2:
            raise GeometryError("Each crease edge must contain two vertex indices.")
        edge = tuple(sorted(map(int, raw_edge)))
        if edge not in adjacency:
            raise GeometryError(f"Crease edge {edge} is not part of the mesh.")
        weight = float(raw_weight)
        if not np.isfinite(weight) or not 0.0 <= weight <= 1.0:
            raise GeometryError("Crease weights must be finite values in [0, 1].")
        if weight > 0.0:
            result[edge] = weight
    return result


def subdivide_catmull_clark(
    mesh: Mesh,
    iterations=1,
    *,
    crease_edges=None,
    sharp_angle_degrees=None,
    preserve_boundary=True,
):
    """Apply Catmull-Clark subdivision with explicit and angle-detected creases.

    Crease weights blend smooth Catmull-Clark edge/vertex rules with sharp
    midpoint/crease rules. Boundary edges are treated as fully sharp by default.
    UVs and all vertex/face/corner attribute domains are interpolated.
    """
    if not isinstance(mesh, Mesh):
        raise TypeError("subdivide_catmull_clark expects a HallsForge Mesh.")
    if int(iterations) != iterations or iterations < 1 or iterations > 6:
        raise GeometryError("Subdivision iterations must be an integer from 1 to 6.")
    if not isinstance(preserve_boundary, bool):
        raise GeometryError("preserve_boundary must be boolean.")
    creases = _normalize_crease_edges(mesh, crease_edges)
    if sharp_angle_degrees is not None:
        if not np.isfinite(sharp_angle_degrees) or not 0.0 <= sharp_angle_degrees <= 180.0:
            raise GeometryError("sharp_angle_degrees must be in [0, 180].")
        adjacency = face_adjacency(mesh)
        normals = [_face_normal(mesh.vertices[np.asarray(face)]) for face in mesh.faces]
        threshold = float(np.cos(np.deg2rad(sharp_angle_degrees)))
        for edge, incident in adjacency.items():
            if len(incident) == 2:
                cosine = float(np.clip(np.dot(normals[incident[0]], normals[incident[1]]), -1.0, 1.0))
                if cosine < threshold - 1e-10:
                    creases[edge] = max(creases.get(edge, 0.0), 1.0)
    result = mesh
    for _ in range(int(iterations)):
        result, creases = _catmull_clark_once(result, creases, preserve_boundary)
    return result


def _catmull_clark_once(mesh, crease_edges=None, preserve_boundary=True):
    adjacency = face_adjacency(mesh)
    if any(len(incident) > 2 for incident in adjacency.values()):
        raise GeometryError("Catmull-Clark subdivision requires manifold edges.")
    face_points = np.asarray([
        np.mean(mesh.vertices[np.asarray(face)], axis=0) for face in mesh.faces
    ])
    edge_points = {}
    edge_weights = {}
    vertex_edges = [[] for _ in range(mesh.vertex_count)]
    vertex_faces = [[] for _ in range(mesh.vertex_count)]
    for fi, face in enumerate(mesh.faces):
        for vertex in face:
            vertex_faces[vertex].append(fi)
    for edge, incident_faces in adjacency.items():
        a, b = edge
        vertex_edges[a].append(edge)
        vertex_edges[b].append(edge)
        midpoint = (mesh.vertices[a] + mesh.vertices[b]) * 0.5
        boundary_weight = 1.0 if preserve_boundary and len(incident_faces) == 1 else 0.0
        weight = max(boundary_weight, float((crease_edges or {}).get(edge, 0.0)))
        edge_weights[edge] = weight
        if len(incident_faces) == 1:
            smooth_point = midpoint
        else:
            smooth_point = (
                mesh.vertices[a] + mesh.vertices[b] +
                face_points[incident_faces[0]] + face_points[incident_faces[1]]
            ) * 0.25
        edge_points[edge] = smooth_point * (1.0 - weight) + midpoint * weight

    new_vertices = []
    for vi, point in enumerate(mesh.vertices):
        if not vertex_faces[vi]:
            new_vertices.append(point.copy())
            continue
        smooth_point = point.copy()
        adjacent_edges = vertex_edges[vi]
        if adjacent_edges:
            f = np.mean(face_points[np.asarray(vertex_faces[vi], dtype=int)], axis=0)
            r = np.mean([edge_points[edge] for edge in adjacent_edges], axis=0)
            valence = len(adjacent_edges)
            smooth_point = (f + 2.0 * r + (valence - 3.0) * point) / valence

        creased = []
        for edge in adjacent_edges:
            weight = edge_weights[edge]
            if weight > 0.0:
                neighbor = edge[1] if edge[0] == vi else edge[0]
                creased.append((weight, neighbor))
        creased.sort(key=lambda item: (-item[0], item[1]))
        crease_point = smooth_point
        crease_weight = 0.0
        if len(creased) >= 3:
            crease_point = point
            crease_weight = creased[2][0]
        elif len(creased) >= 2:
            n1 = mesh.vertices[creased[0][1]]
            n2 = mesh.vertices[creased[1][1]]
            crease_point = (6.0 * point + n1 + n2) / 8.0
            crease_weight = creased[1][0]
        new_vertices.append(
            smooth_point * (1.0 - crease_weight) + crease_point * crease_weight
        )

    ordered_edges = sorted(adjacency)
    edge_ids = {}
    for edge in ordered_edges:
        edge_ids[edge] = len(new_vertices)
        new_vertices.append(edge_points[edge])
    face_ids = []
    for point in face_points:
        face_ids.append(len(new_vertices))
        new_vertices.append(point)

    new_faces = []
    parent_faces = []
    new_corner_sources = []
    offsets = np.cumsum([0] + [len(face) for face in mesh.faces[:-1]]).tolist()
    for fi, face in enumerate(mesh.faces):
        for i, vertex in enumerate(face):
            nxt = face[(i + 1) % len(face)]
            prev = face[i - 1]
            edge_next = edge_ids[(min(vertex, nxt), max(vertex, nxt))]
            edge_prev = edge_ids[(min(prev, vertex), max(prev, vertex))]
            new_faces.append((vertex, edge_next, face_ids[fi], edge_prev))
            parent_faces.append(fi)
            current = offsets[fi] + i
            next_corner = offsets[fi] + (i + 1) % len(face)
            prev_corner = offsets[fi] + (i - 1) % len(face)
            face_corner_ids = tuple(range(offsets[fi], offsets[fi] + len(face)))
            new_corner_sources.append((
                current, (current, next_corner, 0.5),
                face_corner_ids, (prev_corner, current, 0.5),
            ))

    def make_vertex_data(values):
        rows = [values[i] for i in range(mesh.vertex_count)]
        rows.extend(_blend_attribute(values, a, b) for a, b in ordered_edges)
        rows.extend(_mean_attribute(values, list(face)) for face in mesh.faces)
        return np.asarray(rows)

    vertex_uvs = None if mesh.uvs is None else make_vertex_data(mesh.uvs)
    vertex_attrs = {k: make_vertex_data(v) for k, v in mesh.vertex_attributes.items()}
    face_attrs = {
        k: np.asarray(v)[np.asarray(parent_faces, dtype=int)]
        for k, v in mesh.face_attributes.items()
    }

    def make_corner_data(values):
        output = []
        for vertex, edge_next, face_local, edge_prev in new_corner_sources:
            output.append(values[vertex])
            output.append(_blend_attribute(values, *edge_next))
            output.append(_mean_attribute(values, list(face_local)))
            output.append(_blend_attribute(values, *edge_prev))
        return np.asarray(output)

    corner_uvs = None if mesh.corner_uvs is None else make_corner_data(mesh.corner_uvs)
    corner_attrs = {k: make_corner_data(v) for k, v in mesh.corner_attributes.items()}

    child_creases = {}
    for (a, b), weight in (crease_edges or {}).items():
        middle = edge_ids[(a, b)]
        child_creases[(min(a, middle), max(a, middle))] = weight
        child_creases[(min(middle, b), max(middle, b))] = weight

    result = Mesh(np.asarray(new_vertices), new_faces, vertex_uvs, corner_uvs,
                  vertex_attrs, face_attrs, corner_attrs)
    return result, child_creases
