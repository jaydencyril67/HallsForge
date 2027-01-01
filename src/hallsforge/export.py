"""glTF binary export with UV seams, normals, tangents and custom mesh streams."""
from __future__ import annotations

import json
import os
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
                world_transform=None,ambient_occlusion=None,
                material_cache=None,image_cache=None,uv_cache=None):
    import trimesh
    from .normals import compute_corner_normals,compute_tangents,compute_vertex_normals

    geometry_only = material is None
    if material is not None and material.has_textures and mesh.corner_uvs is None and mesh.uvs is None:
        # Keep the caller's geometry untouched. UV unwrapping runs on the
        # temporary export mesh only and preserves geometry topology.
        from .uv import unwrap_uv
        try:
            cache_key = id(mesh)
            cached = uv_cache.get(cache_key) if uv_cache is not None else None
            if cached is None:
                cached = unwrap_uv(mesh)
                if uv_cache is not None:
                    uv_cache[cache_key] = cached
            mesh = cached
        except Exception as exc:
            raise ExportError(
                "This textured mesh has no UV map and automatic UV unwrapping failed: " + str(exc)
            ) from exc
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
    cache_key = material if material is not None else DEFAULT_CLAY
    visual_material = None
    if material_cache is not None:
        visual_material = material_cache.get(cache_key)
    if visual_material is None:
        visual_material = material.to_trimesh_material(image_cache) if material is not None else DEFAULT_CLAY.to_trimesh_material(image_cache)
        if material_cache is not None:
            material_cache[cache_key] = visual_material
    visual=trimesh.visual.TextureVisuals(uv=uv, material=visual_material)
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


def _semantic_name(name):
    value=re.sub(r"[^A-Za-z0-9]+","_",name.strip()).strip("_").upper()
    if not value:
        raise ExportError("Custom attribute names must contain an alphanumeric character.")
    return value


def _attribute_payload(values, *, semantic=None):
    array=np.asarray(values)
    if array.ndim==1:
        array=array[:,None]
    elif array.ndim>2:
        array=array.reshape((array.shape[0],-1))
    if array.ndim!=2 or array.shape[1] not in (1,2,3,4):
        raise ExportError("glTF custom attributes must be scalar or have 2, 3, or 4 components.")

    # COLOR_0 is a core glTF normalized integer stream. Eight-bit UNORM colour
    # uses 4 bytes per vertex instead of 16; maximum channel rounding error is
    # 0.5/255, with no change to geometry, normals, UVs or topology.
    normalized=False
    if semantic=="COLOR_0":
        if array.shape[1] not in (3,4) or array.dtype.kind not in "fiu":
            raise ExportError("COLOR_0 must contain three or four numeric colour channels.")
        colour=np.asarray(array,dtype=np.float64)
        if not np.isfinite(colour).all() or np.any(colour<0.0) or np.any(colour>1.0):
            raise ExportError("COLOR_0 channels must be finite values in [0, 1].")
        payload=np.ascontiguousarray(np.rint(colour*255.0),dtype=np.uint8)
        component_type=5121
        normalized=True
    elif array.dtype.kind=="f":
        if not np.isfinite(array).all():
            raise ExportError("Cannot export a custom attribute containing non-finite values.")
        payload=np.ascontiguousarray(array,dtype="<f4")
        component_type=5126
    elif array.dtype.kind=="b":
        payload=np.ascontiguousarray(array,dtype=np.uint8)
        component_type=5121
    elif array.dtype.kind=="u":
        maximum=int(array.max(initial=0))
        if maximum<=255:
            payload=np.ascontiguousarray(array,dtype=np.uint8)
            component_type=5121
        elif maximum<=65535:
            payload=np.ascontiguousarray(array,dtype="<u2")
            component_type=5123
        else:
            payload=np.ascontiguousarray(array,dtype="<u4")
            component_type=5125
    elif array.dtype.kind=="i":
        if array.min(initial=0)>=0:
            maximum=int(array.max(initial=0))
            if maximum<=255:
                payload=np.ascontiguousarray(array,dtype=np.uint8)
                component_type=5121
            elif maximum<=65535:
                payload=np.ascontiguousarray(array,dtype="<u2")
                component_type=5123
            else:
                payload=np.ascontiguousarray(array,dtype="<u4")
                component_type=5125
        else:
            payload=np.ascontiguousarray(array,dtype="<f4")
            component_type=5126
    else:
        raise ExportError(f"Cannot export a custom attribute dtype {array.dtype}; use numeric data.")
    gltf_type={1:"SCALAR",2:"VEC2",3:"VEC3",4:"VEC4"}[payload.shape[1]]
    return payload,component_type,gltf_type,normalized

def _patch_glb_streams(data,streams_by_mesh,*,strip_materials=False):
    if not streams_by_mesh:
        return data
    if len(data)<20:
        raise ExportError("Cannot attach mesh streams to an invalid GLB.")
    offset=12
    json_data=None
    binary=bytearray()
    while offset+8<=len(data):
        length,chunk_type=struct.unpack_from("<II",data,offset)
        offset+=8
        payload=data[offset:offset+length]
        if len(payload)!=length:
            raise ExportError("GLB contains a truncated chunk.")
        if chunk_type==JSON_CHUNK:
            json_data=json.loads(payload.decode("utf-8").rstrip(" \t\r\n\0"))
        elif chunk_type==BIN_CHUNK:
            binary.extend(payload)
        offset+=length
    if json_data is None:
        raise ExportError("GLB has no JSON chunk.")
    json_data.setdefault("accessors",[])
    json_data.setdefault("bufferViews",[])
    json_data.setdefault("buffers",[{"byteLength":len(binary)}])
    semantic_registry={}
    for mesh_record in json_data.get("meshes",[]):
        mesh_name=mesh_record.get("name")
        streams=streams_by_mesh.get(mesh_name)
        if not streams:
            continue
        for primitive in mesh_record.get("primitives",[]):
            attributes=primitive.setdefault("attributes",{})
            vertex_count=json_data["accessors"][attributes["POSITION"]]["count"]
            for semantic,values in streams.items():
                payload,component_type,gltf_type,normalized=_attribute_payload(values,semantic=semantic)
                if len(payload)!=vertex_count:
                    raise ExportError(
                        f"Stream {semantic} has {len(payload)} values but mesh {mesh_name!r} has {vertex_count} vertices."
                    )
                if semantic in attributes:
                    if semantic == "TEXCOORD_0":
                        # trimesh may already emit this stream from TextureVisuals.
                        # Keep that standard accessor instead of duplicating it.
                        continue
                    if not semantic.startswith(("NORMAL","TANGENT")):
                        raise ExportError(f"Generated stream {semantic} conflicts with an existing glTF attribute.")
                if semantic in semantic_registry and semantic_registry[semantic]!=(payload.shape[1],component_type,normalized):
                    raise ExportError(f"Custom semantic {semantic} has inconsistent formats across meshes.")
                semantic_registry[semantic]=(payload.shape[1],component_type,normalized)
                while len(binary)%4:
                    binary.append(0)
                byte_offset=len(binary)
                raw=payload.tobytes(order="C")
                binary.extend(raw)
                view_index=len(json_data["bufferViews"])
                json_data["bufferViews"].append({
                    "buffer":0,"byteOffset":byte_offset,
                    "byteLength":len(raw),"target":34962
                })
                accessor_index=len(json_data["accessors"])
                accessor={
                    "bufferView":view_index,"byteOffset":0,
                    "componentType":component_type,"count":vertex_count,
                    "type":gltf_type
                }
                if normalized:
                    accessor["normalized"]=True
                json_data["accessors"].append(accessor)
                attributes[semantic]=accessor_index
            primitive.setdefault("extras",{})["hallsforge_custom_streams"]=[
                name for name in streams if name.startswith("_HF_")
            ]
    if strip_materials:
        # The default HallsForge asset is geometry-only: neutral grey is in
        # COLOR_0, while the consuming project owns all surface materials.
        for mesh_record in json_data.get("meshes",[]):
            for primitive in mesh_record.get("primitives",[]):
                primitive.pop("material",None)
        json_data.pop("materials",None)
        json_data.pop("textures",None)
        json_data.pop("images",None)
        json_data.pop("samplers",None)
    while len(binary)%4:
        binary.append(0)
    json_data["buffers"][0]["byteLength"]=len(binary)
    json_bytes=json.dumps(json_data,separators=(",",":"),ensure_ascii=False).encode("utf-8")
    json_bytes+=b" "*((-len(json_bytes))%4)
    binary_bytes=bytes(binary)
    total=12+8+len(json_bytes)+8+len(binary_bytes)
    return (struct.pack("<4sII",MAGIC,VERSION,total)+
            struct.pack("<II",len(json_bytes),JSON_CHUNK)+json_bytes+
            struct.pack("<II",len(binary_bytes),BIN_CHUNK)+binary_bytes)


def _deduplicate_glb_images(data):
    """Deduplicate byte-identical embedded images and compact the BIN chunk."""
    import copy
    import hashlib

    offset=12
    document=None
    binary=bytearray()
    while offset+8<=len(data):
        length,chunk_type=struct.unpack_from("<II",data,offset)
        offset+=8
        payload=data[offset:offset+length]
        if len(payload)!=length:
            raise ExportError("GLB contains a truncated chunk while deduplicating images.")
        if chunk_type==JSON_CHUNK:
            document=json.loads(payload.decode("utf-8").rstrip(" \\t\\r\\n\\0"))
        elif chunk_type==BIN_CHUNK:
            binary.extend(payload)
        offset+=length
    if document is None or not document.get("images") or not document.get("bufferViews"):
        return data

    views=document["bufferViews"]
    images=document["images"]
    image_index_map={}
    image_view_map={}
    image_signatures={}
    duplicate_views=set()
    for image_index,image in enumerate(images):
        view_index=image.get("bufferView")
        if view_index is None or not isinstance(view_index,int) or not 0<=view_index<len(views):
            continue
        view=views[view_index]
        start=int(view.get("byteOffset",0))
        length=int(view.get("byteLength",0))
        payload=bytes(binary[start:start+length])
        if len(payload)!=length:
            raise ExportError("GLB image bufferView extends beyond the binary chunk.")
        key=(image.get("mimeType",""),hashlib.sha256(payload).digest(),length)
        previous=image_signatures.get(key)
        if previous is None:
            image_signatures[key]=(image_index,view_index)
            image_index_map[image_index]=image_index
            image_view_map[image_index]=view_index
        else:
            image_index_map[image_index]=previous[0]
            image_view_map[image_index]=previous[1]
            # If trimesh already reused the same bufferView, keep the canonical
            # view. Only a distinct duplicate payload view is removed.
            if view_index != previous[1]:
                duplicate_views.add(view_index)

    # Do not remove a duplicate image view if some non-image accessor also
    # references it. In normal glTF exports these are image-only bufferViews.
    non_image_views=set()
    for accessor in document.get("accessors",[]):
        if isinstance(accessor.get("bufferView"),int):
            non_image_views.add(accessor["bufferView"])
        sparse=accessor.get("sparse",{})
        for field in ("indices","values"):
            view=sparse.get(field,{})
            if isinstance(view.get("bufferView"),int):
                non_image_views.add(view["bufferView"])
    remove_views=duplicate_views-non_image_views

    new_images=[]
    old_to_new_image={}
    for old_index,image in enumerate(images):
        canonical=image_index_map.get(old_index,old_index)
        canonical_image=copy.deepcopy(images[canonical])
        if canonical not in old_to_new_image:
            old_to_new_image[canonical]=len(new_images)
            new_images.append(canonical_image)
        old_to_new_image[old_index]=old_to_new_image[canonical]

    for texture in document.get("textures",[]):
        if isinstance(texture.get("source"),int):
            texture["source"]=old_to_new_image.get(texture["source"],texture["source"])

    if remove_views:
        new_views=[]
        view_remap={}
        new_binary=bytearray()
        for old_index,view in enumerate(views):
            if old_index in remove_views:
                continue
            view_copy=copy.deepcopy(view)
            buffer_index=int(view_copy.get("buffer",0))
            if buffer_index != 0:
                # HallsForge exports a single GLB BIN buffer; preserve unknown
                # external buffer views without trying to rewrite them.
                view_remap[old_index]=len(new_views)
                new_views.append(view_copy)
                continue
            start=int(view.get("byteOffset",0))
            length=int(view.get("byteLength",0))
            payload=bytes(binary[start:start+length])
            while len(new_binary)%4:
                new_binary.append(0)
            view_copy["byteOffset"]=len(new_binary)
            new_binary.extend(payload)
            view_remap[old_index]=len(new_views)
            new_views.append(view_copy)
        for accessor in document.get("accessors",[]):
            if isinstance(accessor.get("bufferView"),int):
                accessor["bufferView"]=view_remap[accessor["bufferView"]]
            sparse=accessor.get("sparse",{})
            for field in ("indices","values"):
                entry=sparse.get(field,{})
                if isinstance(entry.get("bufferView"),int):
                    entry["bufferView"]=view_remap[entry["bufferView"]]
        for image in new_images:
            if isinstance(image.get("bufferView"),int):
                image["bufferView"]=view_remap[image["bufferView"]]
        document["bufferViews"]=new_views
        binary=new_binary

    document["images"]=new_images
    while len(binary)%4:
        binary.append(0)
    document["buffers"][0]["byteLength"]=len(binary)
    json_bytes=json.dumps(document,separators=(",",":"),ensure_ascii=False).encode("utf-8")
    json_bytes+=b" "*((-len(json_bytes))%4)
    binary_bytes=bytes(binary)
    total=12+8+len(json_bytes)+8+len(binary_bytes)
    return (struct.pack("<4sII",MAGIC,VERSION,total)+
            struct.pack("<II",len(json_bytes),JSON_CHUNK)+json_bytes+
            struct.pack("<II",len(binary_bytes),BIN_CHUNK)+binary_bytes)


def _write_glb(trimesh_scene,path,streams_by_mesh=None,*,geometry_only=False):
    try:
        data=trimesh_scene.export(file_type="glb")
        if not isinstance(data,(bytes,bytearray)):
            raise ExportError("GLB exporter returned no binary payload.")
        data=_patch_glb_streams(bytes(data),streams_by_mesh or {},strip_materials=geometry_only)
        data=_deduplicate_glb_images(data)
        target=Path(path)
        if target.suffix.lower()!=".glb":
            target=target.with_suffix(".glb")
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
        validate_glb(target)
        return target
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"GLB export failed: {exc}") from exc


def export_glb(mesh: Mesh,path,name="HallsForge Asset",*,
               include_normals=True,include_tangents: bool | None=None,
               include_custom_attributes=True,material: Material | None=None):
    if not isinstance(mesh,Mesh):
        raise TypeError("export_glb expects a HallsForge Mesh.")
    if not len(mesh.triangulated_faces()):
        raise ExportError("Cannot export an empty mesh.")
    force_textureless=os.getenv("HALLSFORGE_TEXTURE_MODE","TEXTURED").strip().upper() in {
        "TEXTURELESS","OFF","DISABLED","0","FALSE"
    }
    effective_material=None if force_textureless else material
    if include_tangents is None:
        include_tangents = effective_material is not None
    elif not isinstance(include_tangents,bool):
        raise TypeError("include_tangents must be boolean or None.")
    try:
        import trimesh
        material_cache={}
        image_cache={}
        uv_cache={}
        geometry,streams=_to_trimesh(
            mesh,include_normals=include_normals,
            include_tangents=include_tangents,
            include_custom_attributes=include_custom_attributes,
            material=effective_material,
            material_cache=material_cache,image_cache=image_cache,uv_cache=uv_cache,
        )
        scene=trimesh.Scene()
        scene.add_geometry(geometry,geom_name=name,node_name=name)
        return _write_glb(scene,path,{name:streams},geometry_only=effective_material is None)
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"GLB export failed: {exc}") from exc



def export_scene_glb(scene,path,*,include_normals=True,include_tangents: bool | None=None,
                     include_custom_attributes=True,material: Material | None=None):
    """Export shared scene geometry with optional per-node reusable PBR materials."""
    from .scene import Scene
    if not isinstance(scene,Scene):
        raise TypeError("export_scene_glb expects a HallsForge Scene.")
    if material is not None and not isinstance(material,Material):
        raise TypeError("material must be a HallsForge Material or None.")
    force_textureless=os.getenv("HALLSFORGE_TEXTURE_MODE","TEXTURED").strip().upper() in {
        "TEXTURELESS","OFF","DISABLED","0","FALSE"
    }
    global_material=None if force_textureless else material
    try:
        import trimesh
        output=trimesh.Scene(base_frame=scene.root.name)
        content_cache={}
        export_context_cache={}
        streams_by_mesh={}
        material_cache={}
        image_cache={}
        uv_cache={}
        instances=list(scene.mesh_instances())
        node_materials={
            id(node): (None if force_textureless else node.material or global_material)
            for node,_ in instances
        }
        if include_tangents is None:
            include_tangents=any(value is not None for value in node_materials.values())
        elif not isinstance(include_tangents,bool):
            raise TypeError("include_tangents must be boolean or None.")
        geometry_only=not any(value is not None for value in node_materials.values())
        occlusion_by_node=(
            scene_ambient_occlusion(instances)
            if any(value is None for value in node_materials.values()) else {}
        )
        for node,world in instances:
            node_material=node_materials[id(node)]
            if node_material is not None and not isinstance(node_material,Material):
                raise TypeError("Scene node material must be a HallsForge Material or None.")
            labels=[]
            current=node
            while current is not None and current is not scene.root:
                labels.append(current.name)
                current=current.parent
            node_path="/".join(reversed(labels))
            ambient_occlusion=occlusion_by_node.get(id(node)) if node_material is None else None
            material_key=hash(node_material) if node_material is not None else None
            context_key=(
                id(node.mesh),
                np.ascontiguousarray(world[:3,:3]).tobytes(),
                id(ambient_occlusion),
                material_key,
            )
            geometry_name=export_context_cache.get(context_key)
            if geometry_name is not None:
                output.graph.update(frame_to=node_path,matrix=world,geometry=geometry_name)
                continue

            geometry,streams=_to_trimesh(
                node.mesh,include_normals=include_normals,
                include_tangents=include_tangents,
                include_custom_attributes=include_custom_attributes,
                material=node_material,
                world_transform=world,
                ambient_occlusion=ambient_occlusion,
                material_cache=material_cache,image_cache=image_cache,
                uv_cache=uv_cache,
            )
            content_key=(_export_geometry_signature(geometry,streams),material_key)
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
                output.graph.update(frame_to=node_path,matrix=world,geometry=geometry_name)
            export_context_cache[context_key]=geometry_name
        if not output.geometry:
            raise ExportError("Scene contains no mesh instances to export.")
        return _write_glb(output,path,streams_by_mesh,geometry_only=geometry_only)
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"Scene GLB export failed: {exc}") from exc
