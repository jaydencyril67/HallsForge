"""Loft and advanced path-sweep surface generation."""
import numpy as np

from .errors import GeometryError
from .mesh import Mesh


def _profile(value):
    p=np.asarray(value,dtype=float)
    if p.ndim!=2 or p.shape[1]!=3 or len(p)<3 or not np.isfinite(p).all():
        raise GeometryError("Each loft profile must be a finite (N, 3) point array with N >= 3.")
    if any(np.linalg.norm(p[(i+1)%len(p)]-p[i])<1e-12 for i in range(len(p))):
        raise GeometryError("Profile contains a zero-length edge.")
    return p


def _catmull(p0,p1,p2,p3,t):
    t2=t*t
    t3=t2*t
    return 0.5*((2*p1)+(-p0+p2)*t+(2*p0-5*p1+4*p2-p3)*t2+
                (-p0+3*p1-3*p2+p3)*t3)


def loft(profiles,closed=False,cap_ends=False,generate_uvs=True,
         smooth=False,samples_per_span=1):
    """Connect aligned cross-sections, optionally interpolating smooth control profiles."""
    loops=[_profile(p) for p in profiles]
    if len(loops)<(3 if closed else 2):
        raise GeometryError("Loft requires at least two profiles (three when closed).")
    count=len(loops[0])
    if any(len(p)!=count for p in loops):
        raise GeometryError("All loft profiles must have the same vertex count and ordering.")
    if closed and cap_ends:
        raise GeometryError("A closed loft cannot also have end caps.")
    if int(samples_per_span)!=samples_per_span or samples_per_span<1 or samples_per_span>64:
        raise GeometryError("samples_per_span must be an integer from 1 to 64.")
    if smooth and len(loops)<3:
        raise GeometryError("Smooth lofting requires at least three control profiles.")
    if smooth and samples_per_span>1:
        generated=[]
        span_count=len(loops) if closed else len(loops)-1
        for span in range(span_count):
            i1=span
            i2=(span+1)%len(loops)
            i0=(span-1)%len(loops) if closed or span>0 else i1
            i3=(span+2)%len(loops) if closed or span+2<len(loops) else i2
            for step in range(samples_per_span):
                t=step/samples_per_span
                generated.append(_catmull(loops[i0],loops[i1],loops[i2],loops[i3],t))
        if not closed:
            generated.append(loops[-1])
        loops=generated
    vertices=np.vstack(loops)
    ring_count=len(loops)
    span=ring_count if closed else ring_count-1
    faces=[]
    corner_uvs=[]
    for layer in range(span):
        nxt=(layer+1)%ring_count
        for i in range(count):
            j=(i+1)%count
            faces.append((layer*count+i,layer*count+j,nxt*count+j,nxt*count+i))
            if generate_uvs:
                corner_uvs.extend(((i/count,layer/max(ring_count-1,1)),
                    (j/count,layer/max(ring_count-1,1)),
                    (j/count,(layer+1)/max(ring_count-1,1)),
                    (i/count,(layer+1)/max(ring_count-1,1))))
    if cap_ends:
        faces.extend((tuple(reversed(range(count))),
                      tuple(range((ring_count-1)*count,ring_count*count))))
        if generate_uvs:
            for cap in (loops[0][::-1],loops[-1]):
                low,high=cap[:,:2].min(axis=0),cap[:,:2].max(axis=0)
                scale=np.where(high-low>1e-12,high-low,1.0)
                corner_uvs.extend((cap[:,:2]-low)/scale)
    return Mesh(vertices,faces,corner_uvs=np.asarray(corner_uvs) if generate_uvs else None)


def _path_points(path,samples):
    if hasattr(path,"sample"):
        points=np.asarray(path.sample(samples),dtype=float)
    else:
        points=np.asarray(path,dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<2 or not np.isfinite(points).all():
        raise GeometryError("Sweep path must contain at least two finite 3D points.")
    if np.any(np.linalg.norm(np.diff(points,axis=0),axis=1)<1e-10):
        raise GeometryError("Sweep path contains repeated consecutive points.")
    return points


def _transport_frames(points):
    tangents=np.empty_like(points)
    tangents[0]=points[1]-points[0]
    tangents[-1]=points[-1]-points[-2]
    if len(points)>2:
        tangents[1:-1]=points[2:]-points[:-2]
    lengths=np.linalg.norm(tangents,axis=1)
    if np.any(lengths<1e-10):
        raise GeometryError("Sweep path has an undefined tangent.")
    tangents/=lengths[:,None]
    reference=np.eye(3)[int(np.argmin(np.abs(tangents[0])))]
    normal=reference-tangents[0]*np.dot(reference,tangents[0])
    normal/=np.linalg.norm(normal)
    normals=[normal]
    for previous,current in zip(tangents[:-1],tangents[1:]):
        axis=np.cross(previous,current)
        sine=np.linalg.norm(axis)
        cosine=np.clip(np.dot(previous,current),-1,1)
        if sine<1e-10:
            if cosine<0:
                raise GeometryError("Sweep path contains a 180-degree tangent reversal.")
            moved=normals[-1]
        else:
            axis/=sine
            angle=np.arctan2(sine,cosine)
            old=normals[-1]
            moved=(old*np.cos(angle)+np.cross(axis,old)*np.sin(angle)+
                   axis*np.dot(axis,old)*(1-np.cos(angle)))
        moved-=current*np.dot(moved,current)
        moved/=np.linalg.norm(moved)
        normals.append(moved)
    binormals=[np.cross(t,n) for t,n in zip(tangents,normals)]
    return np.asarray(normals),np.asarray(binormals)


def _twist_values(twist,count):
    values=np.asarray(twist,dtype=float)
    if values.ndim==0:
        result=np.linspace(0.0,float(values),count)
    elif values.shape==(count,):
        result=values
    else:
        raise GeometryError(f"Twist must be a scalar total angle or an array with {count} values.")
    if not np.isfinite(result).all():
        raise GeometryError("Twist values must be finite.")
    return result


def _scale_values(scale,count):
    values=np.asarray(scale,dtype=float)
    if values.ndim==0:
        result=np.full((count,2),float(values))
    elif values.shape==(2,):
        result=np.repeat(values[None,:],count,axis=0)
    elif values.shape==(count,):
        result=np.repeat(values[:,None],2,axis=1)
    elif values.shape==(count,2):
        result=values
    else:
        raise GeometryError("Scale must be a scalar, a 2-vector, or one scalar/2-vector per path point.")
    if not np.isfinite(result).all() or np.any(result<=0):
        raise GeometryError("Sweep scale values must be positive and finite.")
    return result


def sweep(profile,path,cap_ends=True,path_samples=64,generate_uvs=True,
          twist=0.0,scale=1.0):
    """Sweep a closed 2D profile with parallel-transport frames, twist and taper controls."""
    section=np.asarray(profile,dtype=float)
    if section.ndim!=2 or section.shape[1]!=2 or len(section)<3 or not np.isfinite(section).all():
        raise GeometryError("Sweep profile must be a finite closed (N, 2) polygon.")
    if any(np.linalg.norm(section[(i+1)%len(section)]-section[i])<1e-12 for i in range(len(section))):
        raise GeometryError("Sweep profile contains a zero-length edge.")
    if int(path_samples)!=path_samples or path_samples<2:
        raise GeometryError("path_samples must be an integer >= 2.")
    points=_path_points(path,int(path_samples))
    normals,binormals=_transport_frames(points)
    rings=len(points)
    twists=_twist_values(twist,rings)
    scales=_scale_values(scale,rings)
    count=len(section)
    vertices=[]
    for index,(point,normal,binormal) in enumerate(zip(points,normals,binormals)):
        angle=twists[index]
        cosine,sine=np.cos(angle),np.sin(angle)
        rotated_normal=cosine*normal+sine*binormal
        rotated_binormal=-sine*normal+cosine*binormal
        scaled=section*scales[index]
        vertices.extend(point+scaled[:,0,None]*rotated_normal+
                        scaled[:,1,None]*rotated_binormal)
    faces=[]
    corner_uvs=[]
    for layer in range(rings-1):
        for i in range(count):
            j=(i+1)%count
            faces.append((layer*count+i,layer*count+j,
                          (layer+1)*count+j,(layer+1)*count+i))
            if generate_uvs:
                corner_uvs.extend(((i/count,layer/(rings-1)),
                    (j/count,layer/(rings-1)),
                    (j/count,(layer+1)/(rings-1)),
                    (i/count,(layer+1)/(rings-1))))
    if cap_ends:
        faces.extend((tuple(reversed(range(count))),
                      tuple(range((rings-1)*count,rings*count))))
        if generate_uvs:
            for cap in (section[::-1],section):
                low,high=cap.min(axis=0),cap.max(axis=0)
                cap_scale=np.where(high-low>1e-12,high-low,1.0)
                corner_uvs.extend((cap-low)/cap_scale)
    return Mesh(np.asarray(vertices),faces,
                corner_uvs=np.asarray(corner_uvs) if generate_uvs else None)
