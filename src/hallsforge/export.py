"""glTF binary export and GLB v2 structural validation."""
import struct
from pathlib import Path

import numpy as np

from .errors import ExportError
from .mesh import Mesh

MAGIC,VERSION,JSON_CHUNK=b"glTF",2,0x4E4F534A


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


def _to_trimesh(mesh):
    import trimesh
    triangles=mesh.triangulated_faces()
    if mesh.corner_uvs is not None:
        corner_ids=mesh.triangulated_corner_indices()
        vertices=mesh.vertices[triangles].reshape((-1,3))
        faces=np.arange(len(vertices),dtype=np.int64).reshape((-1,3))
        uv=mesh.corner_uvs[corner_ids].reshape((-1,2))
        return trimesh.Trimesh(vertices=vertices,faces=faces,
            visual=trimesh.visual.TextureVisuals(uv=uv),process=False)
    visual=trimesh.visual.TextureVisuals(uv=mesh.uvs) if mesh.uvs is not None else None
    return trimesh.Trimesh(vertices=mesh.vertices,faces=triangles,visual=visual,process=False)


def _write_glb(trimesh_scene,path):
    try:
        data=trimesh_scene.export(file_type="glb")
        if not isinstance(data,(bytes,bytearray)):
            raise ExportError("GLB exporter returned no binary payload.")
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


def export_glb(mesh: Mesh,path,name="HallsForge Asset"):
    if not isinstance(mesh,Mesh):
        raise TypeError("export_glb expects a HallsForge Mesh.")
    if not len(mesh.triangulated_faces()):
        raise ExportError("Cannot export an empty mesh.")
    try:
        import trimesh
        scene=trimesh.Scene()
        scene.add_geometry(_to_trimesh(mesh),geom_name=name,node_name=name)
        return _write_glb(scene,path)
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"GLB export failed: {exc}") from exc


def export_scene_glb(scene,path):
    """Export scene nodes while retaining shared geometry for linked mesh instances."""
    from .scene import Scene
    if not isinstance(scene,Scene):
        raise TypeError("export_scene_glb expects a HallsForge Scene.")
    try:
        import trimesh
        output=trimesh.Scene(base_frame=scene.root.name)
        geometry_cache={}
        for node,world in scene.mesh_instances():
            labels=[]
            current=node
            while current is not None and current is not scene.root:
                labels.append(current.name)
                current=current.parent
            node_path="/".join(reversed(labels))
            key=id(node.mesh)
            geometry_name=geometry_cache.get(key)
            if geometry_name is None:
                geometry_name=f"HallsForgeMesh_{len(geometry_cache)}"
                output.add_geometry(_to_trimesh(node.mesh),geom_name=geometry_name,
                                    node_name=node_path,transform=world)
                geometry_cache[key]=geometry_name
            else:
                output.graph.update(frame_to=node_path,matrix=world,geometry=geometry_name)
        if not output.geometry:
            raise ExportError("Scene contains no mesh instances to export.")
        return _write_glb(output,path)
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"Scene GLB export failed: {exc}") from exc
