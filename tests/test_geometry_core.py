import json
import struct

import numpy as np
import pytest
import trimesh

from hallsforge import (
    GeometryError, Mesh, bevel_edges, export_glb, mark_uv_seams,
    plane, remesh_voxel, topology_report, unwrap_uv, uv_islands,
    validate_topology,
)


def _glb_json(path):
    data=path.read_bytes()
    length,kind=struct.unpack_from("<II",data,12)
    assert kind==0x4E4F534A
    return json.loads(data[20:20+length].decode("utf-8").rstrip())


def test_lscm_unwrap_keeps_connected_planar_grid_as_one_chart():
    source=plane(width=2,depth=1,segments=(4,2))
    result=unwrap_uv(source,padding=0.03)
    assert result.vertex_count==source.vertex_count
    assert result.face_count==source.face_count
    assert result.corner_uvs.shape==(source.corner_count,2)
    assert len(uv_islands(result))==1
    assert np.isfinite(result.corner_uvs).all()
    assert result.corner_uvs.min()>=0
    assert result.corner_uvs.max()<=1


def test_lscm_respects_explicit_seam_across_open_grid():
    source=plane(width=2,depth=2,segments=(2,1))
    result=unwrap_uv(source,seams=[(1,4)],padding=0.02)
    assert len(uv_islands(result))==2
    assert result.vertex_count==source.vertex_count


def test_closed_mesh_gets_automatic_uv_cut_without_geometry_duplication():
    source=Mesh.cube()
    result=unwrap_uv(source,padding=0.02)
    assert result.vertex_count==source.vertex_count
    assert len(uv_islands(result))==1
    flags=result.corner_attributes["__hallsforge_uv_seam__"]
    assert int(flags.sum())>0
    assert result.corner_uvs.shape==(result.corner_count,2)


def test_glb_exports_custom_vertex_face_corner_streams_and_tangents(tmp_path):
    source=Mesh.cube()
    source=Mesh(source.vertices,source.faces,
        vertex_attributes={"weight":np.linspace(0,1,source.vertex_count)},
        face_attributes={"material_id":np.arange(source.face_count,dtype=np.uint16)},
        corner_attributes={"color":np.tile([0.2,0.4,0.8],(source.corner_count,1))})
    source=unwrap_uv(source)
    path=export_glb(source,tmp_path/"custom_streams.glb",include_tangents=True)
    root=_glb_json(path)
    attrs=root["meshes"][0]["primitives"][0]["attributes"]
    assert "_HF_VERTEX_WEIGHT" in attrs
    assert "_HF_FACE_MATERIAL_ID" in attrs
    assert "_HF_CORNER_COLOR" in attrs
    assert "NORMAL" in attrs
    assert "TANGENT" in attrs
    assert root["accessors"][attrs["_HF_VERTEX_WEIGHT"]]["type"]=="SCALAR"
    assert root["accessors"][attrs["_HF_CORNER_COLOR"]]["type"]=="VEC3"
    assert trimesh.load(path,force="scene")


def test_exporter_preserves_shared_vertex_layout_without_corner_data(tmp_path):
    source=Mesh.cube()
    path=export_glb(source,tmp_path/"plain.glb")
    loaded=trimesh.load(path,force="mesh",process=False)
    assert len(loaded.vertices)==source.vertex_count
    assert len(loaded.faces)==12


def test_bevel_transfers_vertex_face_corner_data_and_uvs():
    source=Mesh.cube()
    source=Mesh(source.vertices,source.faces,
        vertex_attributes={"wear":np.arange(source.vertex_count,dtype=float)},
        face_attributes={"material":np.arange(source.face_count,dtype=np.int32)},
        corner_attributes={"roughness":np.linspace(0,1,source.corner_count)})
    source=unwrap_uv(source)
    result=bevel_edges(source,0.08,edges=[(0,1)],segments=3)
    assert result.vertex_attributes["wear"].shape==(result.vertex_count,)
    assert result.face_attributes["material"].shape==(result.face_count,)
    assert result.corner_attributes["roughness"].shape==(result.corner_count,)
    assert result.corner_uvs.shape==(result.corner_count,2)
    assert trimesh.Trimesh(vertices=result.vertices,
                           faces=result.triangulated_faces(),
                           process=False).is_volume


def test_topology_report_identifies_open_and_closed_meshes():
    closed=topology_report(Mesh.cube())
    assert closed["is_closed"]
    assert closed["is_manifold"]
    assert closed["is_consistently_oriented"]
    assert closed["boundary_edge_count"]==0
    open_report=topology_report(plane(segments=(2,2)))
    assert not open_report["is_closed"]
    assert open_report["boundary_edge_count"]==8
    with pytest.raises(GeometryError):
        validate_topology(plane(),require_closed=True)


def test_voxel_remesh_produces_closed_surface_with_controlled_resolution():
    result=remesh_voxel(Mesh.cube(),pitch=0.2)
    solid=trimesh.Trimesh(vertices=result.vertices,
                          faces=result.triangulated_faces(),process=False)
    assert solid.is_watertight
    assert result.vertex_count>8
    with pytest.raises(GeometryError):
        remesh_voxel(Mesh.cube(),pitch=0.0001,max_voxels=1000)
