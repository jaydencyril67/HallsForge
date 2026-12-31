import numpy as np
import pytest
import trimesh

from hallsforge import (
    BezierCurve, CatmullRomSpline, GeometryError, Mesh, Metaball, MetaballField,
    SphereField, VoxelVolume, curve_to_tube_mesh, export_glb,
    plane_surface, sphere_surface, to_mesh, validate_glb,
)


def test_mesh_topology_and_area():
    cube = Mesh.cube()
    assert (cube.vertex_count, cube.face_count, len(cube.edges)) == (8, 6, 12)
    assert cube.triangulated_faces().shape == (12, 3)
    assert cube.surface_area == pytest.approx(6.0)


def test_concave_ngon_triangulates():
    v = np.array([[0,0,0],[2,0,0],[2,2,0],[1,1,0],[0,2,0]], float)
    m = Mesh(v, [(0,1,2,3,4)])
    assert m.triangulated_faces().shape == (3,3)
    assert m.surface_area == pytest.approx(3.0)


def test_mesh_validation_rejects_bad_indices():
    with pytest.raises(GeometryError):
        Mesh(np.zeros((3,3)), [(0,1,3)])


def test_bezier_and_catmull_rom_interpolation():
    bezier = BezierCurve([[0,0,0],[1,2,0],[2,0,0]])
    np.testing.assert_allclose(bezier.evaluate(.5), [1,1,0])
    points = np.array([[0,0,0],[1,1,0],[2,0,0],[3,1,0]], float)
    spline = CatmullRomSpline(points)
    for i, point in enumerate(points):
        np.testing.assert_allclose(spline.evaluate(i/3), point)


def test_curve_to_tube_conversion():
    tube = curve_to_tube_mesh(BezierCurve([[0,0,0],[.5,.5,0],[1,0,0]]),
                              radius=.1, samples=8, radial_segments=6)
    assert tube.vertex_count == 50
    assert tube.face_count == 54


def test_parametric_plane_and_sphere():
    plane = plane_surface().tessellate(3,2)
    assert plane.surface_area == pytest.approx(1.0)
    sphere = sphere_surface(2).tessellate(16,8)
    assert sphere.vertex_count == 16*9
    assert sphere.face_count == 16*8


def test_surface_conversion_dispatch():
    assert to_mesh(plane_surface(), u_segments=2, v_segments=2).face_count == 4


def test_volume_sampling_uses_xyz_bounds():
    volume = VoxelVolume.from_function(
        lambda p: p[...,0]+p[...,1]+p[...,2], (-1,1,-2,2,-3,3), (5,7,9))
    assert volume.values.shape == (9,7,5)
    assert volume.shape_xyz == (5,7,9)
    low, high = volume.bounds
    np.testing.assert_allclose(low, [-1,-2,-3])
    np.testing.assert_allclose(high, [1,2,3])


def test_sphere_implicit_field_to_mesh():
    mesh = SphereField(radius=.75).to_mesh((-1,1,-1,1,-1,1), (28,28,28))
    lo, hi = mesh.bounds
    assert lo[0] == pytest.approx(-.75, abs=.08)
    assert hi[0] == pytest.approx(.75, abs=.08)
    assert mesh.face_count > 100


def test_metaballs_blend_and_mesh():
    field = MetaballField([Metaball((-.4,0,0),.7), Metaball((.4,0,0),.7)])
    assert field.evaluate(np.array([[0.,0.,0.]]))[0] > field.iso_level
    assert field.to_mesh((-1.5,1.5,-1,1,-1,1), (32,24,24)).face_count > 100


def test_volume_level_validation():
    with pytest.raises(GeometryError):
        VoxelVolume(np.zeros((3,3,3))).to_mesh(1.0)


def test_implicit_conversion_requires_bounds():
    with pytest.raises(GeometryError):
        to_mesh(SphereField())


def test_glb_export_round_trip(tmp_path):
    path = export_glb(Mesh.cube(), tmp_path/"cube.glb", "Cube")
    assert validate_glb(path)
    loaded = trimesh.load(path, force="scene")
    assert len(loaded.geometry) == 1
    geom = next(iter(loaded.geometry.values()))
    assert len(geom.vertices) == 8 and len(geom.faces) == 12


def test_glb_accepts_uv_coordinates(tmp_path):
    cube = Mesh.cube()
    cube.uvs = np.zeros((cube.vertex_count, 2))
    assert validate_glb(export_glb(cube, tmp_path/"uv.glb"))


def test_glb_validator_rejects_bad_input():
    from hallsforge import ExportError
    with pytest.raises(ExportError):
        validate_glb(b"not a glb")
