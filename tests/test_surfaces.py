import pytest

from hallsforge import GeometryError, ParametricSurface, plane_surface, sphere_surface, to_mesh


def test_plane_surface_tessellation():
    plane = plane_surface()
    mesh = plane.tessellate(u_segments=3, v_segments=2)
    assert mesh.vertex_count == 12
    assert mesh.face_count == 6
    assert mesh.surface_area == pytest.approx(1.0)


def test_wrapped_sphere_surface_tessellation():
    mesh = sphere_surface(2.0).tessellate(u_segments=16, v_segments=8)
    assert mesh.vertex_count == 16 * 9
    assert mesh.face_count == 16 * 8
    low, high = mesh.bounds
    assert low[0] == pytest.approx(-2.0, abs=1e-6)
    assert high[0] == pytest.approx(2.0, abs=1e-6)


def test_conversion_dispatches_parametric_surface():
    mesh = to_mesh(plane_surface(), u_segments=2, v_segments=2)
    assert mesh.face_count == 4


def test_invalid_evaluator_output_is_rejected():
    surface = ParametricSurface(lambda u, v: [u, v])
    with pytest.raises(GeometryError):
        surface.tessellate()
