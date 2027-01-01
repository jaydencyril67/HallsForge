import numpy as np
import pytest
import trimesh
from hallsforge import ExportError, GeometryError, Mesh, Scene, SceneNode, export_scene_glb, translation_matrix


def test_scene_graph_composes_parent_and_child_transforms():
    scene=Scene('Root')
    parent=SceneNode('Assembly',transform=translation_matrix((3,0,0)))
    child=SceneNode('Part',Mesh.cube(),translation_matrix((0,2,0)))
    scene.add(parent); parent.add_child(child)
    np.testing.assert_allclose(child.world_transform[:3,3],[3,2,0])
    assert len(list(scene.traverse()))==2
    assert len(list(scene.mesh_instances()))==1


def test_scene_graph_reparenting_updates_parent_links():
    a,b,node=SceneNode('A'),SceneNode('B'),SceneNode('Node')
    a.add_child(node); b.add_child(node)
    assert node.parent is b
    assert node not in a.children and node in b.children


def test_scene_graph_rejects_cycles():
    a,b=SceneNode('A'),SceneNode('B')
    a.add_child(b)
    with pytest.raises(GeometryError): b.add_child(a)


def test_scene_graph_rejects_duplicate_sibling_names():
    parent=SceneNode('Parent')
    parent.add_child(SceneNode('Part'))
    with pytest.raises(GeometryError): parent.add_child(SceneNode('Part'))


def test_scene_export_preserves_world_pose(tmp_path):
    scene=Scene('Asset')
    parent=SceneNode('Group',transform=translation_matrix((4,0,0)))
    parent.add_child(SceneNode('Cube',Mesh.cube(),translation_matrix((0,2,0))))
    scene.add(parent)
    path=export_scene_glb(scene,tmp_path/'group.glb')
    loaded=trimesh.load(path,force='scene')
    bounds=loaded.bounds
    np.testing.assert_allclose(bounds.mean(axis=0),[4,2,0],atol=1e-6)


def test_scene_export_rejects_empty_scene(tmp_path):
    with pytest.raises(ExportError): export_scene_glb(Scene(),tmp_path/'empty.glb')



def test_scene_can_share_exact_meshes_and_make_one_instance_unique():
    source = Mesh.cube()
    scene = Scene("Shared components", share_identical_meshes=True)
    first = SceneNode("First", source)
    second = SceneNode("Second", Mesh.cube())
    scene.add(first)
    scene.add(second)

    assert first.mesh is second.mesh

    detached = scene.make_mesh_unique(second)
    assert detached is second.mesh
    assert detached is not first.mesh
    np.testing.assert_array_equal(detached.vertices, first.mesh.vertices)

    detached.vertices[0, 0] += 0.125
    assert not np.array_equal(detached.vertices, first.mesh.vertices)


def test_scene_mesh_pool_does_not_merge_different_custom_attributes():
    base = Mesh.cube()
    left = Mesh(
        base.vertices, base.faces,
        vertex_attributes={"detail_weight": np.zeros(base.vertex_count, dtype=np.float32)},
    )
    right = Mesh(
        base.vertices, base.faces,
        vertex_attributes={"detail_weight": np.ones(base.vertex_count, dtype=np.float32)},
    )
    scene = Scene("Attribute-safe sharing", share_identical_meshes=True)
    first, second = SceneNode("Left", left), SceneNode("Right", right)
    scene.add(first)
    scene.add(second)
    assert first.mesh is not second.mesh


def test_export_shares_exact_mesh_data_from_independent_nodes(tmp_path):
    scene = Scene("Content-identical geometry")
    scene.add(SceneNode("Left cube", Mesh.cube(), translation_matrix((-5, 0, 0))))
    scene.add(SceneNode("Right cube", Mesh.cube(), translation_matrix((5, 0, 0))))

    path = export_scene_glb(scene, tmp_path / "content_shared.glb")
    loaded = trimesh.load(path, force="scene")

    assert len(loaded.geometry) == 1
    assert len(loaded.graph.nodes_geometry) == 2
    np.testing.assert_allclose(loaded.bounds.mean(axis=0), [0, 0, 0], atol=1e-6)


def test_export_keeps_different_world_shading_as_separate_geometry(tmp_path):
    from hallsforge import rotation_matrix

    scene = Scene("World-space preview shading", share_identical_meshes=True)
    shared_mesh = Mesh.cube()
    scene.add(SceneNode("Unrotated", shared_mesh, translation_matrix((-5, 0, 0))))
    rotated = rotation_matrix((0, 0, 1), np.pi / 2)
    rotated[:3, 3] = (5, 0, 0)
    scene.add(SceneNode("Rotated", shared_mesh, rotated))

    path = export_scene_glb(scene, tmp_path / "placement_shading.glb")
    loaded = trimesh.load(path, force="scene")

    assert len(loaded.geometry) == 2
    assert len(loaded.graph.nodes_geometry) == 2



def test_scene_mesh_pool_never_merges_different_uv_seams():
    base = Mesh.cube()
    left = Mesh(
        base.vertices, base.faces,
        corner_uvs=np.zeros((base.corner_count, 2), dtype=np.float64),
    )
    right = Mesh(
        base.vertices, base.faces,
        corner_uvs=np.ones((base.corner_count, 2), dtype=np.float64),
    )
    scene = Scene("UV-safe sharing", share_identical_meshes=True)
    first, second = SceneNode("UV left", left), SceneNode("UV right", right)
    scene.add(first)
    scene.add(second)
    assert first.mesh is not second.mesh


def test_export_does_not_share_components_with_different_uv_seams(tmp_path):
    base = Mesh.cube()
    left = Mesh(
        base.vertices, base.faces,
        corner_uvs=np.zeros((base.corner_count, 2), dtype=np.float64),
    )
    right = Mesh(
        base.vertices, base.faces,
        corner_uvs=np.ones((base.corner_count, 2), dtype=np.float64),
    )
    scene = Scene("UV-preserving export")
    scene.add(SceneNode("UV left", left, translation_matrix((-5, 0, 0))))
    scene.add(SceneNode("UV right", right, translation_matrix((5, 0, 0))))

    path = export_scene_glb(scene, tmp_path / "uv_safe.glb")
    loaded = trimesh.load(path, force="scene")
    assert len(loaded.geometry) == 2



def test_export_keeps_different_contact_shading_for_shared_mesh_placements(tmp_path):
    scene = Scene("Placement-specific contact shading", share_identical_meshes=True)
    shared_mesh = Mesh.cube()
    scene.add(SceneNode("Near target", shared_mesh))

    far_transform = translation_matrix((10, 0, 0))
    scene.add(SceneNode("Far target", shared_mesh, far_transform))

    blocker_transform = translation_matrix((0.6, 0.6, 0.6))
    scene.add(SceneNode("Nearby blocker", Mesh.cube(size=0.2), blocker_transform))

    path = export_scene_glb(scene, tmp_path / "contact_shading.glb")
    loaded = trimesh.load(path, force="scene")

    assert len(loaded.geometry) == 3
    assert len(loaded.graph.nodes_geometry) == 3
