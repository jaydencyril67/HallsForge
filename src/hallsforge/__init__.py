"""HallsForge procedural 3D geometry and modelling engine."""
from .attributes import (
    get_attribute, planar_uv_map, remove_attribute, set_attribute,
    set_corner_uvs, set_vertex_uvs,
)
from .booleans import boolean_mesh
from .conversion import curve_to_tube_mesh, to_mesh
from .curves import BezierCurve, CatmullRomSpline
from .editing import (
    bridge_loops, inset_faces, loop_cut, move_vertices, set_vertex_positions,
    snap_vertices, split_edges,
)
from .errors import ExportError, GeometryError
from .finishing import polish_mesh
from .surface_detail import surface_relief, surface_grooves, surface_dents
from .studio import ClayStudioProfile, CLAY_STUDIO
from .asset_generators import (
    asset_generator_names, build_asset, make_door, make_window,
    make_staircase, make_table, make_gear,
)
from .materials import DEFAULT_CLAY, DEFAULT_POLISHED_METAL, Material, TextureMap
from .texture_library import TextureAsset, TextureLibrary
from .export import export_glb, export_scene_glb, validate_glb
from .implicit import ImplicitField, Metaball, MetaballField, SphereField
from .mesh import Mesh
from .modifiers import bevel_edges, subdivide_catmull_clark
from .normals import (
    compute_corner_normals, compute_face_normals, compute_tangents,
    compute_vertex_normals,
)
from .paths import loft, sweep
from .primitives import cone, cylinder, plane, torus, uv_sphere
from .remesh import remesh_adaptive, remesh_quads, remesh_voxel
from .scene import Scene, SceneNode
from .surfaces import (
    BezierSurfacePatch, ParametricSurface, bezier_surface_patch,
    plane_surface, sphere_surface,
)
from .topology import (
    edge_loop, edge_ring, extrude_face, face_adjacency, fill_boundary_loops,
    merge_vertices, orient_faces, remove_degenerate_faces,
    remove_duplicate_faces, repair_mesh, topology_report, triangulate_mesh,
    validate_topology,
)
from .transfer import transfer_mesh_attributes
from .transforms import (
    compose_transform, identity_matrix, rotation_matrix, scale_matrix,
    transform_mesh, translation_matrix,
)
from .uv import (
    clear_uv_seams, mark_uv_seams, pack_uv_islands, suggest_uv_seams,
    unwrap_uv, uv_islands, uv_quality_report, validate_uv,
)
from .volume import VoxelVolume
from .graph import (
    EvaluationCache, GeometryNode, NodeGraph, OPERATIONS, OperationRegistry,
    OperationSpec, SocketRef, register_operation,
)
from .modifier_stack import Modifier, ModifierStack
from .project import GeometryProject, load_project, save_project
from .quality import collapse_edge, mesh_quality_report, simplify_mesh, smooth_mesh
from .optimization import build_lod_chain, mesh_storage_report
from .retopology import project_to_surface, retopo_relax
from .sculpt import sculpt_brush, SculptLayerStack, MultiresolutionMesh
from .selection import (MeshSelection, select_vertices, select_edges, select_faces,
                        select_edge_loop, select_edge_ring, transform_gizmo,
                        transform_selection, snap_selection)

from importlib.metadata import PackageNotFoundError, version as _distribution_version

try:
    __version__ = _distribution_version("hallsforge")
except PackageNotFoundError:
    __version__ = "0+unknown"

__all__ = [
    "EvaluationCache", "GeometryNode", "GeometryProject", "Modifier",
    "ModifierStack", "NodeGraph", "OPERATIONS", "OperationRegistry",
    "OperationSpec", "SocketRef", "BezierCurve", "BezierSurfacePatch",
    "CatmullRomSpline", "ExportError",
    "GeometryError", "ImplicitField", "Mesh", "Metaball", "MetaballField",
    "Material", "TextureMap", "TextureAsset", "TextureLibrary", "DEFAULT_CLAY", "DEFAULT_POLISHED_METAL", "polish_mesh",
    "ParametricSurface", "Scene", "SceneNode", "SphereField", "VoxelVolume",
    "bevel_edges", "bezier_surface_patch", "boolean_mesh", "bridge_loops",
    "clear_uv_seams", "compose_transform", "compute_corner_normals",
    "compute_face_normals", "compute_tangents", "compute_vertex_normals",
    "cone", "cylinder", "curve_to_tube_mesh", "edge_loop", "edge_ring",
    "export_glb", "export_scene_glb", "extrude_face", "face_adjacency",
    "fill_boundary_loops", "get_attribute", "identity_matrix", "inset_faces",
    "loft", "loop_cut", "mark_uv_seams", "merge_vertices", "move_vertices",
    "orient_faces", "pack_uv_islands", "planar_uv_map", "plane",
    "plane_surface", "remesh_adaptive", "remesh_quads", "remesh_voxel", "remove_attribute",
    "remove_degenerate_faces", "remove_duplicate_faces", "repair_mesh",
    "rotation_matrix", "scale_matrix", "set_attribute", "set_corner_uvs",
    "set_vertex_positions", "set_vertex_uvs", "snap_vertices", "sphere_surface",
    "split_edges", "subdivide_catmull_clark", "suggest_uv_seams", "sweep",
    "to_mesh", "topology_report", "torus", "transfer_mesh_attributes",
    "transform_mesh", "translation_matrix", "triangulate_mesh", "unwrap_uv",
    "uv_islands", "uv_quality_report", "uv_sphere", "validate_glb", "validate_topology", "validate_uv",
    "load_project", "register_operation", "save_project", "collapse_edge",
    "mesh_quality_report", "simplify_mesh", "smooth_mesh", "build_lod_chain",
    "mesh_storage_report", "project_to_surface",
    "retopo_relax", "sculpt_brush", "SculptLayerStack", "MultiresolutionMesh",
    "MeshSelection", "select_vertices", "select_edges", "select_faces",
    "transform_gizmo", "transform_selection", "snap_selection",
    "select_edge_loop", "select_edge_ring",
    "surface_relief", "surface_grooves", "surface_dents", "ClayStudioProfile", "CLAY_STUDIO",
    "asset_generator_names", "build_asset", "make_door", "make_window",
    "make_staircase", "make_table", "make_gear",
]
