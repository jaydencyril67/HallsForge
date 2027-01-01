import numpy as np
import pytest
import trimesh

from hallsforge import (
    BezierSurfacePatch, GeometryError, Mesh, Scene, SceneNode,
    bevel_edges, bridge_loops, compute_corner_normals, compute_face_normals,
    compute_tangents, compute_vertex_normals, edge_loop, edge_ring,
    export_scene_glb, extrude_face, inset_faces, mark_uv_seams, clear_uv_seams,
    pack_uv_islands, plane, snap_vertices, subdivide_catmull_clark,
    sweep, uv_islands, unwrap_uv, loft,
)
from hallsforge import translation_matrix


def _solid(mesh):
    return trimesh.Trimesh(vertices=mesh.vertices,
                           faces=mesh.triangulated_faces(), process=False)


def test_edge_ring_crosses_connected_quad_faces():
    mesh=plane(width=2,depth=2,segments=(2,2))
    ring=edge_ring(mesh,(1,4))
    assert set(ring)=={(0,3),(1,4),(2,5)}


def test_edge_loop_returns_ordered_path_containing_seed():
    mesh=plane(width=2,depth=2,segments=(2,2))
    loop=edge_loop(mesh,(1,4))
    assert (1,4) in loop
    assert len(loop)==len(set(loop))
    assert all(edge in {tuple(e) for e in mesh.edges.tolist()} for edge in loop)


def test_snap_vertices_uses_nearest_target_and_distance_guard():
    mesh=Mesh.cube()
    snapped=snap_vertices(mesh,[0,1],[[0,0,0]])
    np.testing.assert_allclose(snapped.vertices[[0,1]],[[0,0,0],[0,0,0]])
    with pytest.raises(GeometryError):
        snap_vertices(mesh,[0],[[10,10,10]],max_distance=0.1)


def test_concave_ngon_inset_and_oversized_inset_validation():
    points=np.array([[0,0,0],[3,0,0],[3,1,0],[1,1,0],[1,3,0],[0,3,0]],dtype=float)
    mesh=Mesh(points,[tuple(range(6))])
    inset=inset_faces(mesh,0,0.1)
    assert inset.face_count==7
    assert inset.vertex_count==12
    square=Mesh(np.array([[0,0,0],[1,0,0],[1,1,0],[0,1,0]],dtype=float),[(0,1,2,3)])
    with pytest.raises(GeometryError):
        inset_faces(square,0,0.6)


def test_bridge_boundary_loops_builds_watertight_solid_and_interpolates_domains():
    lower=np.array([[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]],dtype=float)
    upper=lower+np.array([0,0,2])
    vertices=np.vstack((lower,upper))
    mesh=Mesh(vertices,[(3,2,1,0),(4,5,6,7)],
        uvs=np.column_stack((np.arange(8),np.zeros(8))),
        corner_uvs=np.arange(16,dtype=float).reshape(-1,2),
        vertex_attributes={"heat":np.arange(8,dtype=float)},
        face_attributes={"region":np.array([2,9])},
        corner_attributes={"crease":np.arange(8,dtype=float)})
    result=bridge_loops(mesh,[0,1,2,3],[4,5,6,7],segments=2)
    assert result.vertex_count==12
    assert result.face_count==10
    assert _solid(result).is_watertight
    assert result.vertex_attributes["heat"].shape==(12,)
    assert result.face_attributes["region"].shape==(10,)
    assert result.corner_attributes["crease"].shape==(result.corner_count,)
    assert result.corner_uvs.shape==(result.corner_count,2)


def test_bridge_rejects_non_boundary_edges():
    mesh=Mesh.cube()
    with pytest.raises(GeometryError):
        bridge_loops(mesh,[0,1,2],[4,5,6])


def test_uv_seam_marks_and_island_detection():
    mesh=Mesh.cube()
    seamed=mark_uv_seams(mesh,mesh.edges)
    assert len(uv_islands(seamed))==6
    cleared=clear_uv_seams(seamed,[(0,1)])
    flags=cleared.corner_attributes["__hallsforge_uv_seam__"]
    assert int(flags.sum()) < int(seamed.corner_attributes["__hallsforge_uv_seam__"].sum())


def test_face_chart_unwrap_and_grid_packing_are_finite_and_bounded():
    result=unwrap_uv(Mesh.cube(),padding=0.03)
    assert result.corner_uvs.shape==(result.corner_count,2)
    assert len(uv_islands(result))==1
    assert np.isfinite(result.corner_uvs).all()
    assert result.corner_uvs.min()>=0
    assert result.corner_uvs.max()<=1
    packed=pack_uv_islands(result,padding=0.04,columns=2)
    assert packed.corner_uvs.min()>=0
    assert packed.corner_uvs.max()<=1


def test_normals_and_uv_tangents_return_expected_domains():
    mesh=unwrap_uv(Mesh.cube())
    face=compute_face_normals(mesh)
    vertex=compute_vertex_normals(mesh)
    corner=compute_corner_normals(mesh,split_angle_degrees=30)
    tangent=compute_tangents(mesh)
    assert face.shape==(mesh.face_count,3)
    assert vertex.shape==(mesh.vertex_count,3)
    assert corner.shape==(mesh.corner_count,3)
    assert tangent.shape==(mesh.corner_count,4)
    np.testing.assert_allclose(np.linalg.norm(face,axis=1),1.0,atol=1e-7)
    np.testing.assert_allclose(np.linalg.norm(corner,axis=1),1.0,atol=1e-7)
    np.testing.assert_allclose(np.linalg.norm(tangent[:,:3],axis=1),1.0,atol=1e-7)
    assert set(np.unique(tangent[:,3])).issubset({-1.0,1.0})


def test_catmull_clark_interpolates_vertex_face_and_corner_data():
    mesh=Mesh.cube()
    mesh=Mesh(mesh.vertices,mesh.faces,
        uvs=np.column_stack((np.arange(8),np.zeros(8))),
        corner_uvs=np.arange(mesh.corner_count*2,dtype=float).reshape(-1,2),
        vertex_attributes={"weight":np.arange(8,dtype=float)},
        face_attributes={"material":np.arange(6,dtype=np.int32)},
        corner_attributes={"sharp":np.arange(mesh.corner_count,dtype=float)})
    result=subdivide_catmull_clark(mesh)
    assert result.vertex_attributes["weight"].shape==(result.vertex_count,)
    assert result.face_attributes["material"].shape==(result.face_count,)
    assert result.corner_attributes["sharp"].shape==(result.corner_count,)
    assert result.corner_uvs.shape==(result.corner_count,2)


def test_extrusion_preserves_and_expands_all_attribute_domains():
    mesh=Mesh.cube()
    mesh=Mesh(mesh.vertices,mesh.faces,
        corner_uvs=np.arange(mesh.corner_count*2,dtype=float).reshape(-1,2),
        vertex_attributes={"weight":np.arange(8,dtype=float)},
        face_attributes={"region":np.arange(6)},
        corner_attributes={"id":np.arange(mesh.corner_count)})
    result=extrude_face(mesh,1,0.25)
    assert result.vertex_attributes["weight"].shape==(result.vertex_count,)
    assert result.face_attributes["region"].shape==(result.face_count,)
    assert result.corner_attributes["id"].shape==(result.corner_count,)
    assert result.corner_uvs.shape==(result.corner_count,2)


def test_bicubic_bezier_patch_evaluation_and_tessellation():
    grid=np.zeros((4,4,3),dtype=float)
    for j in range(4):
        for i in range(4):
            grid[j,i]=[i/3,j/3,0]
    patch=BezierSurfacePatch(grid)
    np.testing.assert_allclose(patch.evaluate(0.5,0.5),[0.5,0.5,0],atol=1e-8)
    mesh=patch.tessellate(3,2)
    assert mesh.face_count==6
    assert mesh.corner_uvs.shape==(mesh.corner_count,2)


def test_smooth_loft_adds_interpolated_profile_rings():
    base=np.array([[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]],dtype=float)
    profiles=[base,base+np.array([0,0,1]),base*0.7+np.array([0,0,2])]
    result=loft(profiles,smooth=True,samples_per_span=2)
    assert result.vertex_count==20
    assert result.face_count==16
    assert result.corner_uvs.shape==(result.corner_count,2)


def test_sweep_twist_and_taper_controls_change_ring_geometry():
    profile=np.array([[-1,-1],[1,-1],[1,1],[-1,1]],dtype=float)
    path=np.array([[0,0,0],[0,0,1],[0,0,2]],dtype=float)
    result=sweep(profile,path,path_samples=3,twist=[0,np.pi/4,np.pi/2],
                 scale=[1,0.75,0.5])
    assert result.vertex_count==12
    assert result.face_count==10
    bottom=np.linalg.norm(result.vertices[:4],axis=1).mean()
    top=np.linalg.norm(result.vertices[-4:]-np.array([0,0,2]),axis=1).mean()
    assert top<bottom


def test_bevel_profile_is_validated_and_changes_multi_segment_result():
    cube=Mesh.cube()
    default=bevel_edges(cube,0.08,edges=[(0,1)],segments=4)
    shaped=bevel_edges(cube,0.08,edges=[(0,1)],segments=4,profile=0.8)
    assert default.vertex_count==shaped.vertex_count
    assert not np.allclose(default.vertices,shaped.vertices)
    with pytest.raises(GeometryError):
        bevel_edges(cube,0.08,profile=1.5)


def test_scene_instances_share_mesh_and_export_one_geometry():
    scene=Scene("Assembly")
    source=SceneNode("Source",Mesh.cube())
    scene.add(source)
    linked=scene.add_instance(source,name="Linked",transform=translation_matrix((3,0,0)))
    assert linked.is_instance
    assert linked.mesh is source.mesh
    assert len(list(scene.mesh_instances()))==2
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as folder:
        path=export_scene_glb(scene,Path(folder)/"instances.glb")
        loaded=trimesh.load(path,force="scene")
        assert len(loaded.geometry)==1
        np.testing.assert_allclose(loaded.bounds.mean(axis=0),[1.5,0,0],atol=1e-6)


def test_tangent_accumulation_keeps_uv_seams_separate():
    vertices = np.asarray([
        (0.0, 0.0, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
    ])
    mesh = Mesh(
        vertices,
        [(0, 1, 2), (0, 3, 1)],
        corner_uvs=np.asarray([
            (0.0, 0.0), (1.0, 0.0), (0.0, 1.0),
            (2.0, 0.0), (3.0, 0.0), (2.0, 1.0),
        ]),
    )
    normals = np.asarray([
        (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0),
        (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 1.0, 0.0),
    ])
    tangents = compute_tangents(mesh, normals=normals)

    # Vertex zero has two UV islands and therefore two independent tangent axes.
    np.testing.assert_allclose(tangents[0, :3], (1.0, 0.0, 0.0), atol=1e-7)
    np.testing.assert_allclose(tangents[3, :3], (0.0, 0.0, 1.0), atol=1e-7)
    np.testing.assert_allclose(
        np.einsum("ij,ij->i", normals, tangents[:, :3]), 0.0, atol=1e-7
    )


def test_tangent_generation_falls_back_for_degenerate_uv_triangles():
    mesh = Mesh.cube()
    mesh.corner_uvs = np.zeros((mesh.corner_count, 2), dtype=float)
    normals = compute_corner_normals(mesh, split_angle_degrees=180.0)
    tangents = compute_tangents(mesh, normals=normals)

    assert np.isfinite(tangents).all()
    np.testing.assert_allclose(
        np.linalg.norm(tangents[:, :3], axis=1), 1.0, atol=1e-7
    )
    np.testing.assert_allclose(
        np.einsum("ij,ij->i", normals, tangents[:, :3]), 0.0, atol=1e-7
    )
    np.testing.assert_array_equal(tangents[:, 3], np.ones(mesh.corner_count))
