"""HallsForge procedural 3D geometry engine."""
from .booleans import boolean_mesh
from .conversion import curve_to_tube_mesh, to_mesh
from .curves import BezierCurve, CatmullRomSpline
from .errors import ExportError, GeometryError
from .export import export_glb, export_scene_glb, validate_glb
from .implicit import ImplicitField, Metaball, MetaballField, SphereField
from .mesh import Mesh
from .modifiers import bevel_edges, subdivide_catmull_clark
from .primitives import cone, cylinder, plane, torus, uv_sphere
from .scene import Scene, SceneNode
from .surfaces import ParametricSurface, plane_surface, sphere_surface
from .topology import extrude_face, face_adjacency, merge_vertices, remove_degenerate_faces, triangulate_mesh
from .transforms import compose_transform, identity_matrix, rotation_matrix, scale_matrix, transform_mesh, translation_matrix
from .volume import VoxelVolume

__version__ = "0.2.0"
__all__ = [
    "BezierCurve", "CatmullRomSpline", "ExportError", "GeometryError", "ImplicitField",
    "Mesh", "Metaball", "MetaballField", "ParametricSurface", "Scene", "SceneNode",
    "SphereField", "VoxelVolume", "bevel_edges", "boolean_mesh", "compose_transform",
    "cone", "cylinder", "curve_to_tube_mesh", "export_glb", "export_scene_glb",
    "extrude_face", "face_adjacency", "identity_matrix", "merge_vertices", "plane",
    "plane_surface", "remove_degenerate_faces", "rotation_matrix", "scale_matrix",
    "sphere_surface", "subdivide_catmull_clark", "to_mesh", "torus", "transform_mesh",
    "translation_matrix", "triangulate_mesh", "uv_sphere", "validate_glb",
]
