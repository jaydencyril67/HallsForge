import numpy as np
import pytest

from hallsforge import BezierCurve, CatmullRomSpline, GeometryError, curve_to_tube_mesh


def test_bezier_curve_interpolates_endpoints_and_quadratic_midpoint():
    curve = BezierCurve([[0, 0, 0], [1, 2, 0], [2, 0, 0]])
    np.testing.assert_allclose(curve.evaluate(0.0), [0, 0, 0])
    np.testing.assert_allclose(curve.evaluate(1.0), [2, 0, 0])
    np.testing.assert_allclose(curve.evaluate(0.5), [1, 1, 0])


def test_catmull_rom_spline_passes_through_control_points():
    points = np.array([[0, 0, 0], [1, 1, 0], [2, 0, 0], [3, 1, 0]], dtype=float)
    spline = CatmullRomSpline(points)
    for index, point in enumerate(points):
        np.testing.assert_allclose(spline.evaluate(index / (len(points) - 1)), point)
    assert spline.sample(20).shape == (20, 3)


def test_curve_parameter_is_checked():
    curve = BezierCurve([[0, 0, 0], [1, 0, 0]])
    with pytest.raises(GeometryError):
        curve.evaluate(1.1)


def test_curve_can_be_converted_to_a_tube_mesh():
    curve = BezierCurve([[0, 0, 0], [0.5, 0.5, 0], [1, 0, 0]])
    tube = curve_to_tube_mesh(curve, radius=0.1, samples=8, radial_segments=6)
    assert tube.vertex_count == 8 * 6 + 2
    assert tube.face_count == 7 * 6 + 12
    assert tube.surface_area > 0
