import numpy as np
import pytest

from hallsforge import GeometryError, Metaball, MetaballField, SphereField, VoxelVolume, to_mesh


def test_volume_sampling_and_xyz_bounds():
    volume = VoxelVolume.from_function(
        lambda points: points[..., 0] + points[..., 1] + points[..., 2],
        (-1, 1, -2, 2, -3, 3), (5, 7, 9))
    assert volume.values.shape == (9, 7, 5)
    assert volume.shape_xyz == (5, 7, 9)
    low, high = volume.bounds
    np.testing.assert_allclose(low, [-1, -2, -3])
    np.testing.assert_allclose(high, [1, 2, 3])


def test_sphere_implicit_field_extracts_mesh():
    field = SphereField(center=(0, 0, 0), radius=0.75)
    mesh = field.to_mesh((-1, 1, -1, 1, -1, 1), (28, 28, 28))
    low, high = mesh.bounds
    assert low[0] == pytest.approx(-0.75, abs=0.08)
    assert high[0] == pytest.approx(0.75, abs=0.08)
    assert mesh.face_count > 100


def test_metaball_field_blends_overlapping_balls():
    field = MetaballField([Metaball((-0.4, 0, 0), 0.7), Metaball((0.4, 0, 0), 0.7)])
    midpoint = field.evaluate(np.array([[0.0, 0.0, 0.0]]))
    assert midpoint[0] > field.iso_level
    mesh = field.to_mesh((-1.5, 1.5, -1, 1, -1, 1), (32, 24, 24))
    assert mesh.face_count > 100


def test_volume_level_outside_range_is_rejected():
    volume = VoxelVolume(np.zeros((3, 3, 3)))
    with pytest.raises(GeometryError):
        volume.to_mesh(1.0)


def test_conversion_requires_bounds_for_implicit_field():
    with pytest.raises(GeometryError):
        to_mesh(SphereField())
