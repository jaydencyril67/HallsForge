"""HallsForge procedural 3D geometry engine."""
from .conversion import curve_to_tube_mesh, to_mesh
from .curves import BezierCurve, CatmullRomSpline
from .errors import ExportError, GeometryError
from .export import export_glb, validate_glb
from .implicit import ImplicitField, Metaball, MetaballField, SphereField
from .mesh import Mesh
from .surfaces import ParametricSurface, plane_surface, sphere_surface
from .volume import VoxelVolume

__version__ = "0.1.0"
__all__ = [
    "BezierCurve", "CatmullRomSpline", "ExportError", "GeometryError",
    "ImplicitField", "Mesh", "Metaball", "MetaballField", "ParametricSurface",
    "SphereField", "VoxelVolume", "curve_to_tube_mesh", "export_glb",
    "plane_surface", "sphere_surface", "to_mesh", "validate_glb",
]
