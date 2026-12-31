"""Geometry retopology utilities based on voxelized surface reconstruction."""
import math

import numpy as np

from .errors import GeometryError
from .mesh import Mesh


def remesh_voxel(mesh: Mesh,pitch,*,max_voxels=2_000_000):
    """Rebuild a closed solid on a uniform voxel grid and extract an isosurface.

    Voxel remeshing intentionally creates new topology and therefore drops source
    UVs and custom attributes. Transfer can be performed afterwards using a
    nearest-surface sampling pass.
    """
    if not isinstance(mesh,Mesh):
        raise TypeError("remesh_voxel expects a HallsForge Mesh.")
    if not np.isfinite(pitch) or pitch<=0:
        raise GeometryError("Voxel remesh pitch must be positive and finite.")
    if int(max_voxels)!=max_voxels or max_voxels<1000:
        raise GeometryError("max_voxels must be an integer of at least 1000.")
    bounds=np.asarray(mesh.bounds,dtype=float)
    raw_dimensions=np.ceil((bounds[1]-bounds[0])/float(pitch))
    if not np.isfinite(raw_dimensions).all() or np.any(raw_dimensions>int(max_voxels)):
        raise GeometryError("Requested voxel remesh exceeds max_voxels; increase pitch or raise the limit.")
    dimensions=[int(value)+4 for value in raw_dimensions]
    if math.prod(dimensions)>int(max_voxels):
        raise GeometryError("Requested voxel remesh exceeds max_voxels; increase pitch or raise the limit.")
    try:
        import trimesh
        source=trimesh.Trimesh(vertices=mesh.vertices,
                               faces=mesh.triangulated_faces(),process=False)
        if not source.is_watertight or not source.is_volume:
            raise GeometryError("Voxel remesh currently requires a closed, consistently oriented positive-volume solid.")
        grid=source.voxelized(float(pitch)).fill()
        if math.prod(int(value) for value in grid.shape)>int(max_voxels):
            raise GeometryError("Filled voxel grid exceeds max_voxels; increase pitch.")
        surface=grid.marching_cubes
        if surface is None or len(surface.vertices)<4 or len(surface.faces)<4:
            raise GeometryError("Voxel remesh did not produce a valid surface.")
        if not surface.is_watertight:
            raise GeometryError("Voxel remesh produced a non-watertight surface.")
        return Mesh(np.asarray(surface.vertices,dtype=float),
                    np.asarray(surface.faces,dtype=np.int64))
    except GeometryError:
        raise
    except Exception as exc:
        raise GeometryError(f"Voxel remesh failed: {exc}") from exc
