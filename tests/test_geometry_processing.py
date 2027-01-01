import numpy as np
import pytest
import trimesh

from hallsforge import (
    GeometryError, Mesh, bevel_edges, fill_boundary_loops, orient_faces,
    pack_uv_islands, plane, remesh_adaptive, remesh_voxel,
    remove_duplicate_faces, repair_mesh, remesh_quads, sculpt_brush,
    suggest_uv_seams, transfer_mesh_attributes, topology_report, unwrap_uv,
)


def _trimesh(mesh):
    return trimesh.Trimesh(vertices=mesh.vertices,
                           faces=mesh.triangulated_faces(),process=False)


def test_local_bevel_supports_open_folded_surface_and_transfers_all_domains():
    vertices=np.asarray([
        [0,0,0],[1,0,0],[1,1,0],[0,1,0],
        [0,0,-1],[1,0,-1],
    ],dtype=float)
    faces=[(0,1,2,3),(1,0,4,5)]
    corner_count=8
    source=Mesh(
        vertices,faces,
        uvs=np.column_stack((np.arange(6,dtype=float),np.zeros(6))),
        corner_uvs=np.arange(corner_count*2,dtype=float).reshape(-1,2),
        vertex_attributes={"temperature":np.arange(6,dtype=float)},
        face_attributes={"material":np.asarray([3,7],dtype=np.int32)},
        corner_attributes={"roughness":np.linspace(0,1,corner_count)}
    )
    result=bevel_edges(source,0.1,edges=[(0,1)],segments=3,method="auto")
    assert result.vertex_count==source.vertex_count+8
    assert result.face_count==source.face_count+5
    assert result.corner_uvs.shape==(result.corner_count,2)
    assert result.vertex_attributes["temperature"].shape==(result.vertex_count,)
    assert result.face_attributes["material"].shape==(result.face_count,)
    assert result.corner_attributes["roughness"].shape==(result.corner_count,)
    report=topology_report(result)
    assert report["non_manifold_edge_count"]==0
    assert report["orientation_conflict_count"]==0


def test_local_bevel_supports_isolated_boundary_edges_and_rejects_mixed_junctions():
    source=plane(width=2,depth=2)
    result=bevel_edges(source,0.1,edges=[(0,1)],method="local")
    report=topology_report(result)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]
    assert report["boundary_edge_count"]>0

    folded=Mesh(
        np.asarray([[0,0,0],[1,0,0],[1,1,0],[0,1,0],
                    [0,0,-1],[1,0,-1]],dtype=float),
        [(0,1,2,3),(1,0,4,5)]
    )
    with pytest.raises(GeometryError,match="Mixed boundary/interior"):
        bevel_edges(folded,0.1,edges=[(0,1),(0,3)],method="local")


def test_adaptive_remesh_splits_long_edges_conformingly_and_transfers_domains():
    source=Mesh.cube()
    source=Mesh(
        source.vertices,source.faces,
        vertex_attributes={"height":source.vertices[:,2].copy()},
        face_attributes={"zone":np.arange(source.face_count,dtype=np.int32)}
    )
    result=remesh_adaptive(source,0.75,max_iterations=4)
    solid=_trimesh(result)
    assert solid.is_watertight
    assert result.vertex_count>source.vertex_count
    assert result.vertex_attributes["height"].shape==(result.vertex_count,)
    assert result.face_attributes["zone"].shape==(result.face_count,)
    lengths=np.linalg.norm(result.vertices[result.edges[:,0]]-
                           result.vertices[result.edges[:,1]],axis=1)
    assert lengths.max()<=0.75+1e-8


def test_transfer_mesh_attributes_preserves_corner_uv_seams():
    source=unwrap_uv(Mesh.cube())
    source=Mesh(
        source.vertices,source.faces,source.uvs,source.corner_uvs,
        {"weight":np.linspace(0,1,source.vertex_count)},
        {"material":np.arange(source.face_count,dtype=np.int32)},
        {"color":np.tile([0.1,0.4,0.9],(source.corner_count,1))}
    )
    target=Mesh(source.vertices*0.98,source.faces)
    transferred=transfer_mesh_attributes(source,target)
    assert transferred.uvs is None
    assert transferred.corner_uvs.shape==(transferred.corner_count,2)
    assert transferred.vertex_attributes["weight"].shape==(target.vertex_count,)
    assert transferred.face_attributes["material"].shape==(target.face_count,)
    assert transferred.corner_attributes["color"].shape==(target.corner_count,3)
    with pytest.raises(GeometryError):
        transfer_mesh_attributes(source,target,max_distance=0.001)


def test_voxel_remesh_can_transfer_source_attributes():
    source=Mesh.cube()
    source=Mesh(source.vertices,source.faces,
        vertex_attributes={"weight":np.arange(source.vertex_count,dtype=float)},
        face_attributes={"group":np.arange(source.face_count,dtype=np.int32)})
    result=remesh_voxel(source,0.25)
    assert _trimesh(result).is_watertight
    assert result.vertex_attributes["weight"].shape==(result.vertex_count,)
    assert result.face_attributes["group"].shape==(result.face_count,)


def test_face_orientation_repair_and_hole_filling():
    source=Mesh.cube()
    flipped=list(source.faces)
    flipped[2]=tuple(reversed(flipped[2]))
    broken=Mesh(source.vertices,flipped)
    repaired=orient_faces(broken)
    assert topology_report(repaired)["orientation_conflict_count"]==0
    opened=Mesh(source.vertices,source.faces[:-1])
    filled=fill_boundary_loops(opened)
    assert _trimesh(filled).is_watertight
    assert filled.face_count==source.face_count


def test_repair_mesh_removes_duplicate_faces_and_reports_closed_result():
    source=Mesh.cube()
    duplicated=Mesh(source.vertices,list(source.faces)+[source.faces[0]])
    cleaned=remove_duplicate_faces(duplicated)
    assert cleaned.face_count==source.face_count
    fixed,report=repair_mesh(duplicated,fill_holes=False)
    assert fixed.face_count==source.face_count
    assert report["is_closed"]
    assert report["is_consistently_oriented"]


def test_rotation_aware_uv_packing_and_seam_suggestions():
    source=unwrap_uv(Mesh.cube())
    packed=pack_uv_islands(source,padding=0.04,rotate=True)
    assert packed.corner_uvs.min()>=0
    assert packed.corner_uvs.max()<=1
    suggested=suggest_uv_seams(Mesh.cube(),sharp_angle_degrees=45)
    assert len(suggested)==12
    assert all(len(edge)==2 for edge in suggested)



def test_convex_clip_bevel_builds_shared_vertex_junctions_for_multiple_edges():
    source = Mesh.cube()
    selected = [(0, 1), (1, 2), (2, 3), (3, 0),
                (4, 5), (5, 6), (6, 7), (7, 4)]
    result = bevel_edges(source, 0.06, edges=selected, segments=2, method="auto")
    body = _trimesh(result)
    assert body.is_watertight
    assert body.is_winding_consistent
    assert result.face_count > source.face_count


def test_surface_nets_quad_remesh_generates_closed_quad_topology_and_transfers_data():
    source = Mesh.cube()
    source = Mesh(
        source.vertices, source.faces,
        vertex_attributes={"height": source.vertices[:, 2].copy()},
        face_attributes={"material": np.arange(source.face_count, dtype=np.int32)},
    )
    result = remesh_quads(source, 0.25)
    assert result.face_count > 0
    assert all(len(face) == 4 for face in result.faces)
    report = topology_report(result)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]
    assert report["boundary_edge_count"] == 0
    assert _trimesh(result).is_watertight
    assert result.vertex_attributes["height"].shape == (result.vertex_count,)
    assert result.face_attributes["material"].shape == (result.face_count,)


def test_dynamic_topology_sculpt_adds_local_geometry_and_preserves_mask_data():
    source = Mesh.cube()
    source = Mesh(
        source.vertices, source.faces,
        vertex_attributes={"weight": np.linspace(0.0, 1.0, source.vertex_count)},
    )
    mask = np.zeros(source.vertex_count, dtype=float)
    mask[0] = 1.0
    result = sculpt_brush(
        source, center=(0.0, 0.0, 0.5), radius=0.8,
        brush="draw", strength=0.03, dynamic_topology=True,
        detail_size=0.18, max_subdivisions=2, max_vertices=10000,
        vertex_mask=mask,
    )
    assert result.vertex_count > source.vertex_count
    assert result.face_count > source.face_count
    assert result.vertex_attributes["weight"].shape == (result.vertex_count,)
    assert np.isfinite(result.vertices).all()



def _open_three_face_hinge():
    # Three consistently wound planar triangles share a central vertex. Their
    # three radial edges are interior manifold edges; the outer perimeter stays open.
    vertices = np.asarray([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
        [0.0, 0.0, 1.0],
    ])
    faces = [(0, 1, 2), (1, 0, 3), (0, 2, 3)]
    return Mesh(vertices, faces)


def test_local_bevel_joins_two_connected_edges_at_open_surface_corner():
    source = _open_three_face_hinge()
    source = Mesh(
        source.vertices, source.faces,
        corner_uvs=np.arange(source.corner_count * 2, dtype=float).reshape(-1, 2),
        vertex_attributes={"source_id": np.arange(source.vertex_count, dtype=float)},
        face_attributes={"region": np.arange(source.face_count, dtype=np.int32)},
        corner_attributes={"loop_id": np.arange(source.corner_count, dtype=np.int32)},
    )
    result = bevel_edges(
        source, 0.08, edges=[(0, 1), (0, 2)], segments=3, method="local"
    )
    report = topology_report(result)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]
    assert report["non_manifold_edge_count"] == 0
    assert report["orientation_conflict_count"] == 0
    assert result.corner_uvs.shape == (result.corner_count, 2)
    assert result.vertex_attributes["source_id"].shape == (result.vertex_count,)
    assert result.face_attributes["region"].shape == (result.face_count,)
    assert result.corner_attributes["loop_id"].shape == (result.corner_count,)
    assert result.vertex_count > source.vertex_count


def test_local_bevel_closes_three_edge_junction_into_one_corner_patch():
    source = _open_three_face_hinge()
    result = bevel_edges(
        source, 0.07, edges=[(0, 1), (0, 2), (0, 3)],
        segments=2, method="local"
    )
    report = topology_report(result)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]
    assert report["non_manifold_edge_count"] == 0
    assert report["orientation_conflict_count"] == 0
    assert result.face_count > source.face_count



def test_local_bevel_uses_edge_local_frames_on_non_planar_adjacent_faces():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0],
        [1.0, 1.0, 0.25], [0.0, 1.0, 0.0],
        [0.0, 0.0, -1.0], [0.0, 1.0, -0.8],
    ])
    source = Mesh(vertices, [(0, 1, 2, 3), (1, 0, 4, 5)])
    result = bevel_edges(
        source, 0.08, edges=[(0, 1)], segments=3, method="local"
    )
    report = topology_report(result)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]
    assert report["non_manifold_edge_count"] == 0
    assert report["orientation_conflict_count"] == 0
    assert result.vertex_count > source.vertex_count


def test_local_bevel_supports_one_sided_open_boundary_edge():
    source = plane(width=2, depth=2)
    boundary_edge = topology_report(source)["boundary_edges"][0]
    result = bevel_edges(
        source, 0.1, edges=[boundary_edge], segments=3,
        method="local", boundary_depth=0.06,
    )
    report = topology_report(result)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]
    assert report["boundary_edge_count"] > 0
    assert result.vertex_count > source.vertex_count
    assert result.face_count == source.face_count + 3


def test_local_bevel_rejects_branching_non_manifold_edge_fan():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, 1.0],
    ])
    source = Mesh(vertices, [(0, 1, 2), (1, 0, 3), (0, 1, 4)])
    with pytest.raises(GeometryError, match="branching non-manifold fan"):
        bevel_edges(source, 0.05, edges=[(0, 1)], method="local")
