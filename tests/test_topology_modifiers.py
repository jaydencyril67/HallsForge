import numpy as np
import pytest
import trimesh
from hallsforge import (GeometryError, Mesh, bevel_edges, extrude_face,
    face_adjacency, merge_vertices, remove_degenerate_faces,
    subdivide_catmull_clark, triangulate_mesh)


def _solid(mesh):
    return trimesh.Trimesh(vertices=mesh.vertices,faces=mesh.triangulated_faces(),process=False)


def test_face_adjacency_maps_cube_edges_to_two_faces():
    adjacency=face_adjacency(Mesh.cube())
    assert len(adjacency)==12
    assert all(len(faces)==2 for faces in adjacency.values())


def test_triangulate_mesh_converts_all_polygons():
    result=triangulate_mesh(Mesh.cube())
    assert result.face_count==12
    assert all(len(face)==3 for face in result.faces)


def test_merge_vertices_welds_duplicate_coordinates():
    vertices=np.array([[0,0,0],[1,0,0],[0,1,0],[1,0,0],[1,1,0],[0,1,0]],float)
    mesh=Mesh(vertices,[(0,1,2),(3,4,5)])
    welded=merge_vertices(mesh,1e-7)
    assert welded.vertex_count==4
    assert welded.face_count==2
    assert len(welded.edges)==5


def test_remove_degenerate_faces_discards_zero_area_faces():
    vertices=np.array([[0,0,0],[1,0,0],[2,0,0],[0,1,0]],float)
    mesh=Mesh(vertices,[(0,1,2),(0,1,3)])
    result=remove_degenerate_faces(mesh)
    assert result.face_count==1
    assert result.faces[0]==(0,1,3)


def test_extrusion_replaces_cap_and_keeps_closed_solid():
    extruded=extrude_face(Mesh.cube(),1,1.0)
    solid=_solid(extruded)
    assert extruded.vertex_count==12
    assert extruded.face_count==10
    assert solid.is_volume
    assert solid.volume==pytest.approx(2.0)


def test_face_extrusion_validates_arguments():
    with pytest.raises(GeometryError): extrude_face(Mesh.cube(),99,1)
    with pytest.raises(GeometryError): extrude_face(Mesh.cube(),0,0)


def test_bevel_all_cube_edges_creates_closed_chamfered_solid():
    result=bevel_edges(Mesh.cube(),0.1)
    solid=_solid(result)
    assert solid.is_volume
    assert result.face_count>6
    assert 0.9<solid.volume<1.0


def test_bevel_one_selected_edge():
    result=bevel_edges(Mesh.cube(),0.1,edges=[(0,1)])
    assert _solid(result).is_volume
    assert result.face_count==7


def test_bevel_rejects_open_surface():
    open_mesh=Mesh(np.array([[0,0,0],[1,0,0],[1,1,0],[0,1,0]]),[(0,1,2,3)])
    with pytest.raises(GeometryError): bevel_edges(open_mesh,0.1)


def test_catmull_clark_subdivision_preserves_closed_topology():
    result=subdivide_catmull_clark(Mesh.cube(),1)
    solid=_solid(result)
    assert solid.is_watertight
    assert result.face_count==24
    assert all(len(face)==4 for face in result.faces)


def test_catmull_clark_rejects_unbounded_iterations():
    with pytest.raises(GeometryError): subdivide_catmull_clark(Mesh.cube(),7)
