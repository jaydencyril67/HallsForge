"""HallsForge procedural 3D geometry engine."""
from .attributes import get_attribute, planar_uv_map, remove_attribute, set_attribute, set_corner_uvs, set_vertex_uvs
from .booleans import boolean_mesh
from .conversion import curve_to_tube_mesh, to_mesh
from .curves import BezierCurve, CatmullRomSpline
from .editing import inset_faces, loop_cut, move_vertices, set_vertex_positions, split_edges
from .errors import ExportError, GeometryError
from .export import export_glb, export_scene_glb, validate_glb
from .implicit import ImplicitField, Metaball, MetaballField, SphereField
from .mesh import Mesh
from .modifiers import bevel_edges, subdivide_catmull_clark
from .paths import loft, sweep
from .primitives import cone, cylinder, plane, torus, uv_sphere
from .scene import Scene, SceneNode
from .surfaces import ParametricSurface, plane_surface, sphere_surface
from .topology import extrude_face, face_adjacency, merge_vertices, remove_degenerate_faces, triangulate_mesh
from .transforms import compose_transform, identity_matrix, rotation_matrix, scale_matrix, transform_mesh, translation_matrix
from .volume import VoxelVolume

__version__ = "0.3.0"
__all__ = [
    "BezierCurve", "CatmullRomSpline", "ExportError", "GeometryError", "ImplicitField",
    "Mesh", "Metaball", "MetaballField", "ParametricSurface", "Scene", "SceneNode",
    "SphereField", "VoxelVolume", "bevel_edges", "boolean_mesh", "compose_transform",
    "cone", "cylinder", "curve_to_tube_mesh", "export_glb", "export_scene_glb",
    "extrude_face", "face_adjacency", "get_attribute", "identity_matrix", "inset_faces",
    "loft", "loop_cut", "merge_vertices", "move_vertices", "planar_uv_map", "plane",
    "plane_surface", "remove_attribute", "remove_degenerate_faces", "rotation_matrix",
    "scale_matrix", "set_attribute", "set_corner_uvs", "set_vertex_positions",
    "set_vertex_uvs", "sphere_surface", "split_edges", "subdivide_catmull_clark",
    "sweep", "to_mesh", "torus", "transform_mesh", "translation_matrix",
    "triangulate_mesh", "uv_sphere", "validate_glb",
]
