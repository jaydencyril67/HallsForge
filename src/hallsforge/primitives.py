"""Procedural polygon primitives with shared vertices and outward winding."""
import numpy as np
from .errors import GeometryError
from .mesh import Mesh


def plane(width=1.0, depth=1.0, segments=(1, 1), center=(0, 0, 0)):
    if not np.isfinite(width) or not np.isfinite(depth) or width <= 0 or depth <= 0:
        raise GeometryError("Plane dimensions must be positive and finite.")
    if len(segments) != 2 or any(int(n) != n or n < 1 for n in segments):
        raise GeometryError("Plane segments must be two positive integers.")
    center = np.asarray(center, dtype=float)
    if center.shape != (3,) or not np.isfinite(center).all():
        raise GeometryError("Plane center must be a finite 3D point.")
    nx, ny = map(int, segments)
    vertices = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            vertices.append(center + [(i / nx - 0.5) * width, (j / ny - 0.5) * depth, 0])
    faces = []
    row = nx + 1
    for j in range(ny):
        for i in range(nx):
            a = j * row + i
            faces.append((a, a + 1, a + row + 1, a + row))
    return Mesh(np.asarray(vertices), faces)


def uv_sphere(radius=1.0, segments=32, rings=16, center=(0, 0, 0)):
    if not np.isfinite(radius) or radius <= 0:
        raise GeometryError("Sphere radius must be positive and finite.")
    if int(segments) != segments or segments < 3 or int(rings) != rings or rings < 2:
        raise GeometryError("Sphere requires at least 3 longitude segments and 2 latitude rings.")
    center = np.asarray(center, dtype=float)
    if center.shape != (3,) or not np.isfinite(center).all():
        raise GeometryError("Sphere center must be a finite 3D point.")
    segments, rings = int(segments), int(rings)
    vertices = [center + [0, 0, radius]]
    for j in range(1, rings):
        phi = np.pi * j / rings
        for i in range(segments):
            theta = 2 * np.pi * i / segments
            vertices.append(center + radius * np.array([np.sin(phi)*np.cos(theta),
                                                          np.sin(phi)*np.sin(theta), np.cos(phi)]))
    bottom = len(vertices)
    vertices.append(center + [0, 0, -radius])
    faces = []
    first = 1
    for i in range(segments):
        faces.append((0, first+i, first+(i+1) % segments))
    for j in range(rings - 2):
        upper = 1 + j*segments
        lower = upper + segments
        for i in range(segments):
            ni = (i+1) % segments
            faces.append((upper+i, lower+i, lower+ni, upper+ni))
    last = 1 + (rings-2)*segments
    for i in range(segments):
        faces.append((last+i, bottom, last+(i+1) % segments))
    return Mesh(np.asarray(vertices), faces)


def cylinder(radius=1.0, height=2.0, segments=32, center=(0, 0, 0)):
    if not np.isfinite(radius) or radius <= 0 or not np.isfinite(height) or height <= 0:
        raise GeometryError("Cylinder radius and height must be positive and finite.")
    if int(segments) != segments or segments < 3:
        raise GeometryError("Cylinder needs at least 3 radial segments.")
    center = np.asarray(center, dtype=float)
    if center.shape != (3,) or not np.isfinite(center).all():
        raise GeometryError("Cylinder center must be a finite 3D point.")
    segments = int(segments)
    bottom_z, top_z = center[2]-height/2, center[2]+height/2
    ring = [[radius*np.cos(2*np.pi*i/segments), radius*np.sin(2*np.pi*i/segments)] for i in range(segments)]
    vertices = [center + [x,y,bottom_z-center[2]] for x,y in ring]
    vertices += [center + [x,y,top_z-center[2]] for x,y in ring]
    bottom_center, top_center = len(vertices), len(vertices)+1
    vertices.extend((center+[0,0,bottom_z-center[2]], center+[0,0,top_z-center[2]]))
    faces = []
    for i in range(segments):
        ni=(i+1)%segments
        faces.append((i,ni,segments+ni,segments+i))
        faces.append((bottom_center,ni,i))
        faces.append((top_center,segments+i,segments+ni))
    return Mesh(np.asarray(vertices), faces)


def cone(radius=1.0, height=2.0, segments=32, center=(0,0,0)):
    if not np.isfinite(radius) or radius <= 0 or not np.isfinite(height) or height <= 0:
        raise GeometryError("Cone radius and height must be positive and finite.")
    if int(segments)!=segments or segments<3:
        raise GeometryError("Cone needs at least 3 radial segments.")
    center=np.asarray(center,dtype=float)
    if center.shape!=(3,) or not np.isfinite(center).all(): raise GeometryError("Cone center must be a finite 3D point.")
    segments=int(segments); apex=center+[0,0,height/2]
    vertices=[center+[radius*np.cos(2*np.pi*i/segments),radius*np.sin(2*np.pi*i/segments),-height/2] for i in range(segments)]
    apex_id=len(vertices); bottom_center=apex_id+1; vertices.extend((apex,center+[0,0,-height/2]))
    faces=[]
    for i in range(segments):
        ni=(i+1)%segments
        faces.append((apex_id,i,ni))
        faces.append((bottom_center,ni,i))
    return Mesh(np.asarray(vertices),faces)


def torus(major_radius=1.0, minor_radius=0.25, major_segments=48, minor_segments=16, center=(0,0,0)):
    if not np.isfinite(major_radius) or not np.isfinite(minor_radius) or major_radius<=0 or minor_radius<=0 or minor_radius>=major_radius:
        raise GeometryError("Torus radii must be positive and minor_radius must be less than major_radius.")
    if int(major_segments)!=major_segments or major_segments<3 or int(minor_segments)!=minor_segments or minor_segments<3:
        raise GeometryError("Torus segment counts must each be at least 3.")
    center=np.asarray(center,dtype=float)
    if center.shape!=(3,) or not np.isfinite(center).all(): raise GeometryError("Torus center must be a finite 3D point.")
    major_segments,minor_segments=int(major_segments),int(minor_segments)
    vertices=[]
    for i in range(major_segments):
        u=2*np.pi*i/major_segments
        for j in range(minor_segments):
            v=2*np.pi*j/minor_segments
            radial=major_radius+minor_radius*np.cos(v)
            vertices.append(center+[radial*np.cos(u),radial*np.sin(u),minor_radius*np.sin(v)])
    faces=[]
    for i in range(major_segments):
        for j in range(minor_segments):
            a=i*minor_segments+j; b=((i+1)%major_segments)*minor_segments+j
            c=((i+1)%major_segments)*minor_segments+(j+1)%minor_segments
            d=i*minor_segments+(j+1)%minor_segments
            faces.append((a,b,c,d))
    return Mesh(np.asarray(vertices),faces)
