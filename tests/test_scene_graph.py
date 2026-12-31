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
