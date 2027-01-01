import numpy as np

from hallsforge import (
    Mesh,
    compute_corner_normals,
    compute_face_normals,
    surface_relief,
)


def test_convex_ngon_uses_valid_winding_preserving_fan():
    count = 48
    angles = np.linspace(0.0, 2.0 * np.pi, count, endpoint=False)
    vertices = np.column_stack((
        np.cos(angles),
        np.sin(angles),
        np.zeros(count),
    ))
    mesh = Mesh(vertices, [tuple(range(count))])

    triangles = mesh.triangulated_faces()

    assert triangles.shape == (count - 2, 3)
    assert mesh.surface_area == np.testing.assert_allclose(
        mesh.surface_area, 0.5 * count * np.sin(2.0 * np.pi / count),
        rtol=1e-10,
    )


def test_corner_normal_smoothing_fans_respect_angle_and_explicit_sharp_edges():
    vertices = np.asarray([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
        [0.0, -1.0, 0.5],
    ])
    mesh = Mesh(vertices, [(0, 1, 2), (1, 0, 3)])
    face_normals = compute_face_normals(mesh)

    smooth = compute_corner_normals(mesh, split_angle_degrees=60.0)
    np.testing.assert_allclose(smooth[0], smooth[4], atol=1e-10)

    angle_split = compute_corner_normals(mesh, split_angle_degrees=10.0)
    np.testing.assert_allclose(angle_split[0], face_normals[0], atol=1e-10)
    np.testing.assert_allclose(angle_split[4], face_normals[1], atol=1e-10)

    explicit_split = compute_corner_normals(
        mesh, split_angle_degrees=60.0, sharp_edges=[(0, 1)]
    )
    np.testing.assert_allclose(explicit_split[0], face_normals[0], atol=1e-10)
    np.testing.assert_allclose(explicit_split[4], face_normals[1], atol=1e-10)


def test_surface_relief_is_repeatable_across_negative_coordinates_and_seeded():
    source = Mesh.cube(size=(2.0, 2.0, 2.0))
    first = surface_relief(
        source, amplitude=0.025, wavelength=0.3, octaves=4, seed=-731,
        preserve_boundary=False,
    )
    repeated = surface_relief(
        source, amplitude=0.025, wavelength=0.3, octaves=4, seed=-731,
        preserve_boundary=False,
    )
    other_seed = surface_relief(
        source, amplitude=0.025, wavelength=0.3, octaves=4, seed=732,
        preserve_boundary=False,
    )

    np.testing.assert_array_equal(first.vertices, repeated.vertices)
    assert not np.allclose(first.vertices, other_seed.vertices)
    assert np.isfinite(first.vertices).all()
    np.testing.assert_array_equal(source.vertices, Mesh.cube(size=(2.0, 2.0, 2.0)).vertices)
