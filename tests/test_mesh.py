import numpy as np
import pytest

from hallsforge import GeometryError, Mesh


def test_cube_contains_polygon_topology():
    cube = Mesh.cube()
    assert cube.vertex_count == 8
    assert cube.face_count == 6
    assert len(cube.edges) == 12
    assert cube.triangulated_faces().shape == (12, 3)
    assert cube.surface_area == pytest.approx(6.0)


def test_cube_supports_non_uniform_dimensions_and_center():
    cube = Mesh.cube((2.0, 4.0, 6.0), center=(1.0, 2.0, 3.0))
    low, high = cube.bounds
    np.testing.assert_allclose(low, [0.0, 0.0, 0.0])
    np.testing.assert_allclose(high, [2.0, 4.0, 6.0])
    assert cube.surface_area == pytest.approx(88.0)


def test_concave_ngon_is_ear_clipped():
    vertices = np.array([[0, 0, 0], [2, 0, 0], [2, 2, 0], [1, 1, 0], [0, 2, 0]], dtype=float)
    mesh = Mesh(vertices, [(0, 1, 2, 3, 4)])
    triangles = mesh.triangulated_faces()
    assert triangles.shape == (3, 3)
    assert mesh.surface_area == pytest.approx(3.0)


def test_rejects_invalid_face_index():
    with pytest.raises(GeometryError):
        Mesh(np.zeros((3, 3)), [(0, 1, 3)])


def test_uv_coordinates_are_validated():
    with pytest.raises(GeometryError):
        Mesh(np.zeros((3, 3)), [(0, 1, 2)], uvs=np.zeros((2, 2)))
