import pytest

pytest.importorskip("manifold3d")

from hallsforge import Mesh, boolean_mesh


def _volume(mesh):
    import trimesh
    return trimesh.Trimesh(vertices=mesh.vertices,faces=mesh.triangulated_faces(),process=False).volume


def test_manifold_union_difference_and_intersection():
    a=Mesh.cube(2)
    b=Mesh.cube(2,center=(1,0,0))
    union=boolean_mesh(a,b,'union')
    difference=boolean_mesh(a,b,'difference')
    intersection=boolean_mesh(a,b,'intersection')
    assert _volume(union)==pytest.approx(12.0,abs=1e-5)
    assert _volume(difference)==pytest.approx(4.0,abs=1e-5)
    assert _volume(intersection)==pytest.approx(4.0,abs=1e-5)


def test_disjoint_intersection_returns_none():
    assert boolean_mesh(Mesh.cube(),Mesh.cube(center=(5,0,0)),'intersection') is None
