"""glTF binary export with UV seams, normals, tangents and custom mesh streams."""
from __future__ import annotations

import json
import re
import struct
from pathlib import Path

import numpy as np

from .errors import ExportError
from .mesh import Mesh
from .materials import DEFAULT_CLAY, Material
from .shading import compute_clay_colors, scene_ambient_occlusion

MAGIC,VERSION,JSON_CHUNK,BIN_CHUNK=b"glTF",2,0x4E4F534A,0x004E4942


def validate_glb(source):
    try:
        data=bytes(source) if isinstance(source,(bytes,bytearray)) else Path(source).read_bytes()
    except OSError as exc:
        raise ExportError(f"Cannot read GLB: {exc}") from exc
    if len(data)<20:
        raise ExportError("GLB is too small.")
    magic,version,total=struct.unpack_from("<4sII",data)
    if magic!=MAGIC or version!=VERSION or total!=len(data):
        raise ExportError("Invalid GLB v2 header or declared file length.")
    json_length,chunk_type=struct.unpack_from("<II",data,12)
    if chunk_type!=JSON_CHUNK or json_length<2 or 20+json_length>len(data):
        raise ExportError("Invalid GLB JSON chunk.")
    return True


def _triangle_face_sources(mesh):
    return np.repeat(np.arange(mesh.face_count),
                     [len(face)-2 for face in mesh.faces])



def _deduplicate_export_vertices(vertices, faces, uv, streams):
    """Reuse only vertices whose complete exported attribute records match.

    Position-only welding would destroy UV seams, split normals and authored
    corner/face data. This compacts exact duplicate export records instead.
    """
    positions = np.asarray(vertices)
    count = len(positions)
    records = {"POSITION": positions}
    if uv is not None:
        records["TEXCOORD_0"] = np.asarray(uv)
    for semantic, values in streams.items():
        if semantic == "TEXCOORD_0" and uv is not None:
            continue
        records[semantic] = np.asarray(values)

    dtype_fields = []
    for index, (name, values) in enumerate(records.items()):
        if values.ndim < 1 or values.shape[0] != count:
            raise ExportError(
                f"Cannot compact export stream {name}: expected {count} records."
            )
        if values.dtype.kind not in "biuf":
            raise ExportError(f"Cannot compact export stream {name} with dtype {values.dtype}.")
        shape = values.shape[1:]
        dtype_fields.append((f"field_{index}", values.dtype, shape))

    packed = np.empty(count, dtype=np.dtype(dtype_fields))
    for index, values in enumerate(records.values()):
        packed[f"field_{index}"] = np.ascontiguousarray(values)

    _, first_indices, inverse = np.unique(
        packed, return_index=True, return_inverse=True
    )
    # np.unique sorts records; retain the original first-use order so exports
    # stay deterministic and locality-friendly.
    order = np.argsort(first_indices)
    first_indices = first_indices[order]
    remap = np.empty(len(order), dtype=np.int64)
    remap[order] = np.arange(len(order), dtype=np.int64)
    compact_faces = remap[inverse][np.asarray(faces, dtype=np.int64)]
    compact_streams = {
        name: np.asarray(values)[first_indices]
        for name, values in streams.items()
    }
    compact_uv = None if uv is None else np.asarray(uv)[first_indices]
    return positions[first_indices], compact_faces, compact_uv, compact_streams


def _to_trimesh(mesh,*,include_normals=True,include_tangents=True,
                include_custom_attributes=True,material=None,
                world_transform=None,ambient_occlusion=None):
    import trimesh
    from .normals import compute_corner_normals,compute_tangents,compute_vertex_normals

    geometry_only = material is None
    if material is None:
        material = DEFAULT_CLAY
    if not isinstance(material, Material):
        raise TypeError("material must be a HallsForge Material or None.")

    triangles=mesh.triangulated_faces()
    corner_ids=mesh.triangulated_corner_indices()
    face_ids=_triangle_face_sources(mesh)
    has_uv=mesh.corner_uvs is not None or mesh.uvs is not None
    expanded=(mesh.corner_uvs is not None or bool(mesh.face_attributes) or
              bool(mesh.corner_attributes) or
              (include_tangents and has_uv))
    if expanded:
        vertices=mesh.vertices[triangles].reshape((-1,3))
        faces=np.arange(len(vertices),dtype=np.int64).reshape((-1,3))
        if mesh.corner_uvs is not None:
            uv=mesh.corner_uvs[corner_ids].reshape((-1,2))
        elif mesh.uvs is not None:
            uv=mesh.uvs[triangles].reshape((-1,2))
        else:
            uv=None
        normals=(compute_corner_normals(mesh)[corner_ids].reshape((-1,3))
                 if include_normals else None)
        tangents=(compute_tangents(mesh)[corner_ids].reshape((-1,4))
                  if include_tangents and has_uv else None)
        streams={}
        if normals is not None:
            streams["NORMAL"]=normals
        if tangents is not None:
            streams["TANGENT"]=tangents
        if include_custom_attributes:
            tri_vertices=triangles.reshape(-1)
            tri_faces=np.repeat(face_ids,3)
            tri_corners=corner_ids.reshape(-1)
            for name,values in mesh.vertex_attributes.items():
                if name.startswith("__hallsforge_"):
                    continue
                streams[f"_HF_VERTEX_{_semantic_name(name)}"]=np.asarray(values)[tri_vertices]
            for name,values in mesh.face_attributes.items():
                if name.startswith("__hallsforge_"):
                    continue
                streams[f"_HF_FACE_{_semantic_name(name)}"]=np.asarray(values)[tri_faces]
            for name,values in mesh.corner_attributes.items():
                if name.startswith("__hallsforge_"):
                    continue
                streams[f"_HF_CORNER_{_semantic_name(name)}"]=np.asarray(values)[tri_corners]
    else:
        vertices=mesh.vertices
        faces=triangles
        uv=mesh.uvs
        normals=compute_vertex_normals(mesh) if include_normals else None
        tangents=None
        streams={}
        if normals is not None:
            streams["NORMAL"]=normals
        if include_custom_attributes:
            for name,values in mesh.vertex_attributes.items():
                if name.startswith("__hallsforge_"):
                    continue
                streams[f"_HF_VERTEX_{_semantic_name(name)}"]=np.asarray(values)
    if geometry_only:
        # Per-corner clay shading separates planes, bevels, folds and contact
        # recesses while keeping the asset geometry-only and map-free.
        streams["COLOR_0"] = compute_clay_colors(
            mesh, triangles, corner_ids, DEFAULT_CLAY.base_color,
            world_transform=world_transform,
            ambient_occlusion=ambient_occlusion,
            per_corner=expanded,
        )
        if uv is not None:
            # Emit UVs as a standard geometry stream so they survive removal
            # of the temporary preview material used by the intermediate
            # trimesh exporter.
            streams["TEXCOORD_0"] = np.asarray(uv, dtype=np.float32)
    vertices, faces, uv, streams = _deduplicate_export_vertices(
        vertices, faces, uv, streams
    )
    visual=trimesh.visual.TextureVisuals(
        uv=uv, material=material.to_trimesh_material()
    )
    geometry=trimesh.Trimesh(vertices=vertices,faces=faces,visual=visual,
                              process=False)
    return geometry,streams



def _export_geometry_signature(geometry, streams):
    """Hash topology and all exact exported streams except preview colour.

    Positions, indices, UVs, normals, tangents and custom attributes remain
    byte-exact. COLOR_0 is compared separately with a tiny float tolerance:
    world-space contact sampling can differ by a few float32 ulps for
    translated copies of the same placement, which should not duplicate an
    otherwise identical mesh buffer.
    """
    import hashlib

    digest = hashlib.blake2b(digest_size=32)

    def add_array(label, values):
        digest.update(label.encode("utf-8") + b"\\0")
        if values is None:
            digest.update(b"NONE")
            return
        array = np.ascontiguousarray(np.asarray(values))
        digest.update(array.dtype.str.encode("ascii"))
        digest.update(repr(array.shape).encode("ascii"))
        digest.update(array.tobytes(order="C"))

    add_array("POSITION", geometry.vertices)
    add_array("INDICES", geometry.faces)
    add_array("TEXCOORD_0", getattr(geometry.visual, "uv", None))
    for semantic, values in sorted(streams.items()):
        if semantic != "COLOR_0":
            add_array(semantic, values)
    return digest.digest()


def _export_streams_equivalent(left, right):
    """Require exact mesh attributes and imperceptibly close clay colours."""
    if left.keys() != right.keys():
        return False
    for semantic in left:
        a = np.asarray(left[semantic])
        b = np.asarray(right[semantic])
        if a.shape != b.shape or a.dtype != b.dtype:
            return False
        if semantic == "COLOR_0":
            if not np.allclose(a, b, rtol=0.0, atol=1e-6):
                return False
        elif not np.array_equal(a, b):
            return False
    return True


def export_scene_glb(scene,path,*,include_normals=True,include_tangents=True,
                     include_custom_attributes=True,material: Material | None=None):
    """Export shared scene geometry and mesh-level vertex streams to GLB."""
    from .scene import Scene
    if not isinstance(scene,Scene):
        raise TypeError("export_scene_glb expects a HallsForge Scene.")
    try:
        import trimesh
        output=trimesh.Scene(base_frame=scene.root.name)
        content_cache={}
        export_context_cache={}
        streams_by_mesh={}
        instances=list(scene.mesh_instances())
        occlusion_by_node=(
            scene_ambient_occlusion(instances) if material is None else {}
        )
        for node,world in instances:
            labels=[]
            current=node
            while current is not None and current is not scene.root:
                labels.append(current.name)
                current=current.parent
            node_path="/".join(reversed(labels))
            # A shared datablock at the same linear transform has identical
            # local attributes and node-local preview shading. Translation is
            # stored on the node; each placement keeps its own contact AO.
            ambient_occlusion=occlusion_by_node.get(id(node))
            context_key=(
                id(node.mesh),
                np.ascontiguousarray(world[:3,:3]).tobytes(),
                id(ambient_occlusion),
            )
            geometry_name=export_context_cache.get(context_key)
            if geometry_name is not None:
                output.graph.update(frame_to=node_path,matrix=world,
                                    geometry=geometry_name)
                continue

            # Different rotations/scales get fresh world-dependent clay
            # streams. They are only merged later if the final exported data
            # is still byte-identical.
            geometry,streams=_to_trimesh(
                node.mesh,include_normals=include_normals,
                include_tangents=include_tangents,
                include_custom_attributes=include_custom_attributes,
                material=material,
                world_transform=world,
                ambient_occlusion=ambient_occlusion,
            )
            content_key=_export_geometry_signature(geometry,streams)
            geometry_name=None
            for candidate_name in content_cache.get(content_key,()):
                if _export_streams_equivalent(streams_by_mesh[candidate_name],streams):
                    geometry_name=candidate_name
                    break
            if geometry_name is None:
                geometry_name=f"HallsForgeMesh_{len(streams_by_mesh)}"
                output.add_geometry(geometry,geom_name=geometry_name,
                                    node_name=node_path,transform=world)
                content_cache.setdefault(content_key,[]).append(geometry_name)
                streams_by_mesh[geometry_name]=streams
            else:
                output.graph.update(frame_to=node_path,matrix=world,
                                    geometry=geometry_name)
            export_context_cache[context_key]=geometry_name
        if not output.geometry:
            raise ExportError("Scene contains no mesh instances to export.")
        return _write_glb(output,path,streams_by_mesh,geometry_only=material is None)
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"Scene GLB export failed: {exc}") from exc
