"""Texture-free, geometry-based surface detail tools.

Surface relief is stored directly in mesh vertex positions. It does not create
images, texture maps, or material definitions. Existing UV and attribute data
are retained, including across optional adaptive refinement.
"""
from __future__ import annotations

import numpy as np

from .errors import GeometryError
from .mesh import Mesh
from .normals import compute_vertex_normals
from .remesh import remesh_adaptive
from .topology import face_adjacency

_MASK_ATTRIBUTE = "__hallsforge_surface_relief_mask__"


def _fade(values):
    return values * values * values * (values * (values * 6.0 - 15.0) + 10.0)


def _lattice_value(indices, seed):
    x, y, z = indices[..., 0], indices[..., 1], indices[..., 2]
    phase = x * 127.1 + y * 311.7 + z * 74.7 + float(seed) * 19.19
    hashed = np.sin(phase) * 43758.5453123
    return (hashed - np.floor(hashed)) * 2.0 - 1.0


def _value_noise(points, frequency, seed):
    scaled = points * frequency
    base = np.floor(scaled).astype(np.int64)
    fraction = _fade(scaled - base)
    result = np.zeros(len(points), dtype=float)
    for dx in (0, 1):
        wx = fraction[:, 0] if dx else 1.0 - fraction[:, 0]
        for dy in (0, 1):
            wy = fraction[:, 1] if dy else 1.0 - fraction[:, 1]
            for dz in (0, 1):
                wz = fraction[:, 2] if dz else 1.0 - fraction[:, 2]
                offset = np.asarray((dx, dy, dz), dtype=np.int64)
                result += _lattice_value(base + offset, seed) * wx * wy * wz
    return result


def surface_relief(
    mesh: Mesh,
    *,
    amplitude: float = 0.002,
    wavelength: float = 0.08,
    octaves: int = 3,
    lacunarity: float = 2.0,
    persistence: float = 0.5,
    seed: int = 0,
    target_edge_length: float | None = None,
    max_iterations: int = 8,
    max_vertices: int = 500_000,
    preserve_boundary: bool = True,
    mask=None,
) -> Mesh:
    """Displace mesh vertices along their normals with deterministic 3D value noise.

    This creates actual geometric relief, not a bump/normal texture. Use
    target_edge_length to refine a coarse mesh before displacement. A vertex
    mask uses 0 for protected vertices and 1 for full displacement. Boundary
    vertices are protected by default. UVs and all non-internal attributes are
    preserved; the original mesh is never mutated.
    """
    if not isinstance(mesh, Mesh):
        raise TypeError("surface_relief expects a HallsForge Mesh.")
    amplitude = float(amplitude)
    wavelength = float(wavelength)
    lacunarity = float(lacunarity)
    persistence = float(persistence)
    if not np.isfinite(amplitude) or amplitude < 0:
        raise GeometryError("amplitude must be finite and non-negative.")
    if not np.isfinite(wavelength) or wavelength <= 0:
        raise GeometryError("wavelength must be positive and finite.")
    if int(octaves) != octaves or not 1 <= octaves <= 8:
        raise GeometryError("octaves must be an integer from 1 to 8.")
    if not np.isfinite(lacunarity) or not 1.0 < lacunarity <= 4.0:
        raise GeometryError("lacunarity must be in (1, 4].")
    if not np.isfinite(persistence) or not 0.0 <= persistence <= 1.0:
        raise GeometryError("persistence must be in [0, 1].")
    if int(seed) != seed:
        raise GeometryError("seed must be an integer.")
    if int(max_iterations) != max_iterations or not 1 <= max_iterations <= 10:
        raise GeometryError("max_iterations must be an integer from 1 to 10.")
    if int(max_vertices) != max_vertices or not 4 <= max_vertices <= 10_000_000:
        raise GeometryError("max_vertices must be an integer from 4 to 10000000.")
    if target_edge_length is not None and (
        not np.isfinite(target_edge_length) or target_edge_length <= 0
    ):
        raise GeometryError("target_edge_length must be positive and finite.")

    attributes = dict(mesh.vertex_attributes)
    if _MASK_ATTRIBUTE in attributes:
        raise GeometryError("Mesh uses a reserved HallsForge surface-relief attribute.")
    if mask is not None:
        values = np.asarray(mask, dtype=float)
        if values.shape != (mesh.vertex_count,) or not np.isfinite(values).all():
            raise GeometryError(f"mask must be a finite array with shape ({mesh.vertex_count},).")
        if np.any(values < 0.0) or np.any(values > 1.0):
            raise GeometryError("mask values must be in [0, 1].")
        attributes[_MASK_ATTRIBUTE] = values

    working = Mesh(
        mesh.vertices, mesh.faces, mesh.uvs, mesh.corner_uvs,
        attributes, mesh.face_attributes, mesh.corner_attributes,
    )
    if target_edge_length is not None:
        working = remesh_adaptive(
            working,
            float(target_edge_length),
            max_iterations=int(max_iterations),
            max_vertices=int(max_vertices),
            transfer_attributes=True,
        )
    if working.vertex_count > max_vertices:
        raise GeometryError("Surface relief exceeds max_vertices.")

    weights = (
        np.asarray(working.vertex_attributes.pop(_MASK_ATTRIBUTE), dtype=float)
        if _MASK_ATTRIBUTE in working.vertex_attributes
        else np.ones(working.vertex_count, dtype=float)
    )
    if amplitude == 0.0:
        return Mesh(
            working.vertices, working.faces, working.uvs, working.corner_uvs,
            working.vertex_attributes, working.face_attributes,
            working.corner_attributes,
        )

    normals = compute_vertex_normals(working)
    coordinates = working.vertices
    noise = np.zeros(working.vertex_count, dtype=float)
    octave_amplitude = 1.0
    total_amplitude = 0.0
    frequency = 1.0 / wavelength
    for octave in range(int(octaves)):
        noise += octave_amplitude * _value_noise(
            coordinates, frequency, int(seed) + octave * 1013
        )
        total_amplitude += octave_amplitude
        octave_amplitude *= persistence
        frequency *= lacunarity
    if total_amplitude > 0:
        noise /= total_amplitude

    displacement = amplitude * noise * weights
    if preserve_boundary:
        boundary = set()
        for (a, b), incident in face_adjacency(working).items():
            if len(incident) == 1:
                boundary.add(a)
                boundary.add(b)
        if boundary:
            displacement[np.fromiter(sorted(boundary), dtype=np.int64)] = 0.0

    result = working.vertices + normals * displacement[:, None]
    return Mesh(
        result, working.faces, working.uvs, working.corner_uvs,
        working.vertex_attributes, working.face_attributes,
        working.corner_attributes,
    )


__all__ = ["surface_relief"]
