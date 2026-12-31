"""Parametric surfaces, bicubic Bézier patches and quad tessellation."""
from dataclasses import dataclass
from math import comb
from typing import Callable, Sequence

import numpy as np

from .errors import GeometryError
from .mesh import Mesh


@dataclass(slots=True)
class ParametricSurface:
    evaluator: Callable[[float,float],Sequence[float]]
    u_range: tuple[float,float]=(0,1)
    v_range: tuple[float,float]=(0,1)
    wrap_u: bool=False
    wrap_v: bool=False

    def __post_init__(self):
        for interval in (self.u_range,self.v_range):
            if len(interval)!=2 or not np.isfinite(interval).all() or interval[0]==interval[1]:
                raise GeometryError("Surface parameter ranges need two distinct finite values.")
        if not callable(self.evaluator):
            raise GeometryError("Surface evaluator must be callable.")

    def evaluate(self,u: float,v: float):
        if not np.isfinite(u) or not np.isfinite(v):
            raise GeometryError("Surface parameters must be finite.")
        u0,u1=self.u_range
        v0,v1=self.v_range
        point=np.asarray(self.evaluator(u0+(u1-u0)*u,v0+(v1-v0)*v),dtype=float)
        if point.shape!=(3,) or not np.isfinite(point).all():
            raise GeometryError("Surface evaluator must return a finite 3D point.")
        return point

    def tessellate(self,u_segments: int=24,v_segments: int=12,generate_uvs=False):
        if int(u_segments)!=u_segments or int(v_segments)!=v_segments or u_segments<1 or v_segments<1:
            raise GeometryError("Surface segment counts must be positive integers.")
        nu=u_segments if self.wrap_u else u_segments+1
        nv=v_segments if self.wrap_v else v_segments+1
        us=np.linspace(0,1,nu,endpoint=not self.wrap_u)
        vs=np.linspace(0,1,nv,endpoint=not self.wrap_v)
        vertices=np.asarray([self.evaluate(float(u),float(v)) for v in vs for u in us])
        faces=[]
        corner_uvs=[]
        for j in range(v_segments):
            j1=(j+1)%nv
            for i in range(u_segments):
                i1=(i+1)%nu
                a,b=j*nu+i,j*nu+i1
                c,d=j1*nu+i1,j1*nu+i
                faces.append((a,b,c,d))
                if generate_uvs:
                    corner_uvs.extend(((us[i],vs[j]),(us[i1],vs[j]),
                                       (us[i1],vs[j1]),(us[i],vs[j1])))
        return Mesh(vertices,faces,corner_uvs=np.asarray(corner_uvs) if generate_uvs else None)


@dataclass(slots=True)
class BezierSurfacePatch:
    """A tensor-product bicubic Bézier patch with a 4 x 4 control-point grid."""
    control_points: np.ndarray

    def __post_init__(self):
        points=np.asarray(self.control_points,dtype=float)
        if points.shape!=(4,4,3) or not np.isfinite(points).all():
            raise GeometryError("Bicubic patch control_points must be a finite (4, 4, 3) array.")
        self.control_points=points.copy()

    @staticmethod
    def _basis(t):
        if not np.isfinite(t) or not 0<=t<=1:
            raise GeometryError("Bézier patch parameters must be in [0, 1].")
        return np.asarray([comb(3,i)*t**i*(1-t)**(3-i) for i in range(4)],dtype=float)

    def evaluate(self,u: float,v: float):
        bu=self._basis(float(u))
        bv=self._basis(float(v))
        return np.einsum("i,j,ijc->c",bu,bv,self.control_points)

    def tessellate(self,u_segments=24,v_segments=24):
        surface=ParametricSurface(self.evaluate)
        return surface.tessellate(u_segments,v_segments,generate_uvs=True)


def bezier_surface_patch(control_points):
    """Construct a bicubic Bézier surface patch from sixteen 3D control points."""
    return BezierSurfacePatch(np.asarray(control_points,dtype=float))


def plane_surface(origin=(0,0,0),u_axis=(1,0,0),v_axis=(0,1,0)):
    o,u,v=(np.asarray(x,dtype=float) for x in (origin,u_axis,v_axis))
    if any(x.shape!=(3,) or not np.isfinite(x).all() for x in (o,u,v)):
        raise GeometryError("Plane origin and axes must be finite 3D vectors.")
    if np.linalg.norm(np.cross(u,v))<1e-12:
        raise GeometryError("Plane axes cannot be parallel.")
    return ParametricSurface(lambda s,t:o+s*u+t*v)


def sphere_surface(radius: float=1.0):
    if not np.isfinite(radius) or radius<=0:
        raise GeometryError("Sphere radius must be positive and finite.")
    def point(longitude,latitude):
        cosine=np.cos(latitude)
        return radius*np.array([np.cos(longitude)*cosine,
                                np.sin(longitude)*cosine,
                                np.sin(latitude)])
    return ParametricSurface(point,(0,2*np.pi),(-np.pi/2,np.pi/2),wrap_u=True)
