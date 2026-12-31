import numpy as np
import pytest
import trimesh
from hallsforge import (Mesh, cone, cylinder, plane, torus, uv_sphere,
                        compose_transform, rotation_matrix, scale_matrix,
                        transform_mesh, translation_matrix, GeometryError)


@pytest.mark.parametrize('factory', [lambda: Mesh.cube(), lambda: uv_sphere(),
    lambda: cylinder(), lambda: cone(), lambda: torus()])
def test_solid_primitives_are_watertight(factory):
    mesh=factory()
    solid=trimesh.Trimesh(vertices=mesh.vertices,faces=mesh.triangulated_faces(),process=False)
    assert solid.is_volume
    assert solid.volume>0


def test_plane_primitive_segments():
    mesh=plane(width=4,depth=2,segments=(4,2))
    assert mesh.vertex_count==15 and mesh.face_count==8
    assert mesh.surface_area==pytest.approx(8.0)


def test_translation_rotation_and_scale():
    cube=Mesh.cube()
    moved=transform_mesh(cube,translation_matrix((2,0,0)))
    np.testing.assert_allclose(moved.bounds[0],[1.5,-.5,-.5])
    scaled=transform_mesh(cube,scale_matrix((2,1,1)))
    assert scaled.surface_area==pytest.approx(10.0)
    rotated=transform_mesh(cube,rotation_matrix((0,0,1),np.pi/2))
    assert rotated.surface_area==pytest.approx(6.0)
    composed=transform_mesh(cube,compose_transform(translation=(3,0,0),scale=(2,2,2)))
    np.testing.assert_allclose(composed.bounds[0],[2,-1,-1])


def test_negative_scale_reverses_winding_and_preserves_volume():
    result=transform_mesh(Mesh.cube(),scale_matrix((-1,1,1)))
    solid=trimesh.Trimesh(vertices=result.vertices,faces=result.triangulated_faces(),process=False)
    assert solid.is_volume
    assert solid.volume==pytest.approx(1.0)


def test_singular_transform_rejected():
    with pytest.raises(GeometryError):
        scale_matrix((1,0,1))
