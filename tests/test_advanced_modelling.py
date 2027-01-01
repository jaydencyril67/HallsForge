import numpy as np
import pytest
import trimesh

from hallsforge import (
    GeometryError, Mesh, bevel_edges, export_glb, get_attribute, inset_faces,
    loft, loop_cut, move_vertices, planar_uv_map, remove_attribute, set_attribute,
    set_corner_uvs, set_vertex_positions, split_edges, sweep, transform_mesh,
    translation_matrix,
)


def solid(mesh):
    return trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.triangulated_faces(), process=False)


def test_edge_split_interpolates_vertex_attributes_and_corner_data():
    mesh=Mesh.cube()
    mesh=Mesh(mesh.vertices,mesh.faces,
        uvs=np.column_stack((np.arange(8),np.zeros(8))),
        corner_uvs=np.arange(mesh.corner_count*2,dtype=float).reshape(-1,2),
        vertex_attributes={"weight":np.arange(8,dtype=float)},
        face_attributes={"material_id":np.arange(6)},
        corner_attributes={"crease":np.arange(mesh.corner_count,dtype=float)})
    result=split_edges(mesh,[(0,1)],t=0.25)
    assert result.vertex_count==9
    assert result.corner_count==mesh.corner_count+2
    assert result.uvs[-1,0]==pytest.approx(0.25)
    assert result.vertex_attributes["weight"][-1]==pytest.approx(0.25)
    assert result.face_attributes["material_id"].tolist()==list(range(6))
    assert result.corner_attributes["crease"].shape==(mesh.corner_count+2,)


def test_loop_cut_crosses_quad_strip_and_preserves_attributes():
    mesh=__import__("hallsforge").plane(width=2,depth=2,segments=(2,2))
    mesh=Mesh(mesh.vertices,mesh.faces,
        corner_uvs=np.zeros((mesh.corner_count,2)),
        face_attributes={"region":np.arange(mesh.face_count)})
    cut=loop_cut(mesh,(0,1),t=0.5,face_index=0)
    assert cut.face_count==6
    assert cut.vertex_count==mesh.vertex_count+3
    assert cut.face_attributes["region"].tolist()==[0,0,1,2,2,3]
    assert cut.corner_uvs.shape==(cut.corner_count,2)


def test_loop_cut_rejects_non_quad_strip():
    mesh=Mesh(np.array([[0,0,0],[1,0,0],[0,1,0]],dtype=float),[(0,1,2)])
    with pytest.raises(GeometryError):
        loop_cut(mesh,(0,1),face_index=0)


def test_inset_face_creates_recessed_closed_geometry():
    result=inset_faces(Mesh.cube(),face_indices=1,thickness=0.1,depth=0.2)
    body=solid(result)
    assert body.is_volume
    assert result.face_count==10
    assert result.vertex_count==12
    assert body.volume<1.0


def test_inset_interpolates_attribute_domains():
    mesh=Mesh.cube()
    mesh=Mesh(mesh.vertices,mesh.faces,
        corner_uvs=np.arange(mesh.corner_count*2,dtype=float).reshape(-1,2),
        vertex_attributes={"heat":np.arange(8,dtype=float)},
        face_attributes={"slot":np.arange(6,dtype=np.int64)},
        corner_attributes={"sharp":np.ones(mesh.corner_count,dtype=bool)})
    inset=inset_faces(mesh,1,0.1,0.0)
    assert inset.vertex_attributes["heat"].shape==(12,)
    assert inset.face_attributes["slot"].shape==(10,)
    assert inset.corner_attributes["sharp"].shape==(inset.corner_count,)
    assert inset.corner_uvs.shape==(inset.corner_count,2)


def test_vertex_move_and_position_setter_keep_attributes():
    mesh=Mesh.cube()
    mesh=set_attribute(mesh,"id",np.arange(mesh.vertex_count),domain="vertex")
    moved=move_vertices(mesh,[0,1],(0,0,2))
    assert moved.vertices[0,2]==pytest.approx(1.5)
    assert moved.vertex_attributes["id"].tolist()==list(range(8))
    changed=set_vertex_positions(moved,{0:(3,4,5)})
    np.testing.assert_allclose(changed.vertices[0],[3,4,5])


def test_vertex_manipulation_rejects_invalid_selection():
    with pytest.raises(GeometryError):
        move_vertices(Mesh.cube(),[0,100],(0,0,1))


def test_per_corner_uvs_can_differ_at_shared_vertices():
    mesh=Mesh.cube()
    uv=np.zeros((mesh.corner_count,2))
    # Give each face an independent UV square even where positions are shared.
    offset=0
    for face_index,face in enumerate(mesh.faces):
        uv[offset:offset+len(face)]=np.array([[0,0],[1,0],[1,1],[0,1]])[:len(face)]
        uv[offset:offset+len(face),0]+=face_index*2
        offset+=len(face)
    with_uv=set_corner_uvs(mesh,uv)
    assert with_uv.corner_count==24
    assert len(np.unique(with_uv.corner_uvs[:,0]))>2


def test_planar_uv_map_generates_finite_corner_uvs():
    result=planar_uv_map(Mesh.cube(),per_face=True)
    assert result.corner_uvs.shape==(24,2)
    assert np.isfinite(result.corner_uvs).all()
    assert result.corner_uvs.min()>=0 and result.corner_uvs.max()<=1


def test_named_attribute_crud_and_validation():
    mesh=set_attribute(Mesh.cube(),"temperature",np.linspace(0,1,8),"vertex")
    np.testing.assert_allclose(get_attribute(mesh,"temperature"),np.linspace(0,1,8))
    removed=remove_attribute(mesh,"temperature")
    assert "temperature" not in removed.vertex_attributes
    with pytest.raises(GeometryError):
        set_attribute(Mesh.cube(),"bad",np.zeros(3),"vertex")


def test_corner_uv_seams_survive_geometry_only_glb_export(tmp_path):
    import json
    import struct

    mesh=planar_uv_map(Mesh.cube(),per_face=True)
    path=export_glb(mesh,tmp_path/"seamed.glb")
    data=path.read_bytes()
    json_size,chunk_type=struct.unpack_from("<II",data,12)
    assert chunk_type==0x4E4F534A
    document=json.loads(data[20:20+json_size])
    primitive=document["meshes"][0]["primitives"][0]
    uv=document["accessors"][primitive["attributes"]["TEXCOORD_0"]]
    assert uv["type"]=="VEC2"
    # The six cube faces retain four UV corners each. The two triangles per
    # face share their diagonal records, so exact-record export compaction
    # correctly emits 24 vertices rather than 36 expanded triangle corners.
    assert uv["count"]==24
    assert "materials" not in document


def test_negative_determinant_transform_reorders_corner_attributes():
    mesh=Mesh.cube()
    uv=np.arange(mesh.corner_count*2,dtype=float).reshape(-1,2)
    mesh=Mesh(mesh.vertices,mesh.faces,corner_uvs=uv,
        corner_attributes={"tag":np.arange(mesh.corner_count)})
    mirrored=transform_mesh(mesh,translation_matrix((0,0,0)) @ np.diag([-1,1,1,1]))
    np.testing.assert_allclose(mirrored.corner_uvs[:4],uv[3::-1])
    np.testing.assert_allclose(mirrored.corner_attributes["tag"][:4],[3,2,1,0])


def test_loft_generates_a_closed_prism_and_uvs():
    profile=np.array([[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]],dtype=float)
    upper=profile+np.array([0,0,2])
    result=loft([profile,upper],cap_ends=True)
    body=solid(result)
    assert body.is_volume
    assert result.face_count==6
    assert result.corner_uvs.shape==(result.corner_count,2)
    assert body.volume==pytest.approx(8.0)


def test_loft_rejects_mismatched_profiles():
    with pytest.raises(GeometryError):
        loft([np.zeros((4,3)),np.zeros((5,3))])


def test_sweep_generates_a_closed_prism_and_uvs():
    profile=np.array([[-0.5,-0.5],[0.5,-0.5],[0.5,0.5],[-0.5,0.5]])
    path=np.array([[0,0,0],[0,0,2]],dtype=float)
    result=sweep(profile,path,cap_ends=True)
    body=solid(result)
    assert body.is_volume
    assert result.corner_uvs.shape==(result.corner_count,2)
    assert body.volume==pytest.approx(2.0)


def test_sweep_handles_a_curved_path():
    profile=np.array([[-0.1,-0.1],[0.1,-0.1],[0.1,0.1],[-0.1,0.1]])
    path=np.array([[0,0,0],[0,0,1],[1,0,2],[2,1,3]],dtype=float)
    result=sweep(profile,path)
    assert result.face_count==(len(path)-1)*len(profile)+2
    assert np.isfinite(result.vertices).all()


def test_sweep_rejects_repeated_path_points():
    profile=np.array([[0,0],[1,0],[0,1]],dtype=float)
    with pytest.raises(GeometryError):
        sweep(profile,[[0,0,0],[0,0,0],[0,0,1]])


def test_bevel_supports_per_edge_widths_and_multiple_segments():
    cube=Mesh.cube()
    result=bevel_edges(cube,{(0,1):0.08},segments=3)
    body=solid(result)
    assert body.is_volume
    assert result.face_count>7
    assert body.volume<1.0


def test_bevel_still_supports_single_segment_legacy_call():
    result=bevel_edges(Mesh.cube(),0.1,edges=[(0,1)])
    assert solid(result).is_volume


def test_bevel_rejects_unknown_width_edge():
    with pytest.raises(GeometryError):
        bevel_edges(Mesh.cube(),{(0,99):0.1})
