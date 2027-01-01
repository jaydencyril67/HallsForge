import numpy as np
import pytest

from hallsforge import (
    GeometryError, Mesh, NodeGraph, plane, project_to_surface,
    retopo_relax, sculpt_brush, subdivide_catmull_clark,
)
from hallsforge.retopology import _closest_point_batch


def _grid(peak=0.0):
    vertices = []
    for y in range(3):
        for x in range(3):
            z = peak if (x, y) == (1, 1) else 0.0
            vertices.append((float(x), float(y), z))
    faces = []
    for y in range(2):
        for x in range(2):
            a = y * 3 + x
            faces.append((a, a + 1, a + 4, a + 3))
    return Mesh(np.asarray(vertices, dtype=float), faces)


def test_feature_aware_subdivision_preserves_selected_crease_edge_point():
    source = Mesh.cube()
    smooth = subdivide_catmull_clark(source)
    creased = subdivide_catmull_clark(source, crease_edges=[(0, 1)])
    ordered = [tuple(map(int, edge)) for edge in source.edges]
    edge_index = ordered.index((0, 1))
    edge_point_index = source.vertex_count + edge_index
    midpoint = (source.vertices[0] + source.vertices[1]) * 0.5
    np.testing.assert_allclose(creased.vertices[edge_point_index], midpoint)
    assert not np.allclose(smooth.vertices[edge_point_index], midpoint)


def test_subdivision_auto_detects_sharp_edges_and_preserves_corner_positions():
    source = Mesh.cube()
    result = subdivide_catmull_clark(source, sharp_angle_degrees=30.0)
    np.testing.assert_allclose(result.vertices[:source.vertex_count], source.vertices)


def test_subdivision_crease_weight_is_validated():
    with pytest.raises(GeometryError):
        subdivide_catmull_clark(Mesh.cube(), crease_edges={(0, 1): 1.5})
    with pytest.raises(GeometryError):
        subdivide_catmull_clark(Mesh.cube(), crease_edges=[(0, 100)])


def test_subdivision_interpolates_uv_and_attributes_with_creases():
    source = Mesh.cube()
    source = Mesh(
        source.vertices, source.faces,
        corner_uvs=np.arange(source.corner_count * 2, dtype=float).reshape(-1, 2),
        vertex_attributes={"weight": np.arange(source.vertex_count, dtype=float)},
        face_attributes={"region": np.arange(source.face_count, dtype=np.int32)},
        corner_attributes={"tag": np.arange(source.corner_count, dtype=np.int32)},
    )
    result = subdivide_catmull_clark(source, iterations=2, crease_edges=[(0, 1)])
    assert result.corner_uvs.shape == (result.corner_count, 2)
    assert result.vertex_attributes["weight"].shape == (result.vertex_count,)
    assert result.face_attributes["region"].shape == (result.face_count,)
    assert result.corner_attributes["tag"].shape == (result.corner_count,)


def test_sculpt_draw_is_local_and_preserves_mesh_topology_and_attributes():
    source = _grid()
    source = Mesh(
        source.vertices, source.faces,
        vertex_attributes={"mask": np.zeros(source.vertex_count)},
        face_attributes={"region": np.arange(source.face_count)},
    )
    result = sculpt_brush(source, (1, 1, 0), 0.9, brush="draw", strength=0.2,
                          preserve_boundary=True)
    assert result.vertex_count == source.vertex_count
    assert result.faces == source.faces
    assert result.vertices[4, 2] > source.vertices[4, 2]
    np.testing.assert_allclose(result.vertices[[0, 1, 2, 3, 5, 6, 7, 8]],
                               source.vertices[[0, 1, 2, 3, 5, 6, 7, 8]])
    np.testing.assert_array_equal(result.face_attributes["region"], source.face_attributes["region"])


def test_sculpt_mask_protects_selected_vertices():
    source = _grid()
    mask = np.zeros(source.vertex_count)
    mask[4] = 1.0
    result = sculpt_brush(source, (1, 1, 0), 2.0, brush="inflate",
                          strength=0.1, vertex_mask=mask, preserve_boundary=False)
    np.testing.assert_allclose(result.vertices[4], source.vertices[4])
    assert np.linalg.norm(result.vertices[1] - source.vertices[1]) > 0.0


def test_sculpt_smooth_reduces_a_local_peak():
    source = _grid(peak=1.0)
    result = sculpt_brush(source, (1, 1, 1), 2.0, brush="smooth",
                          strength=0.5, iterations=2, preserve_boundary=False)
    assert result.vertices[4, 2] < source.vertices[4, 2]
    assert result.faces == source.faces


def test_sculpt_rejects_invalid_mask_and_unknown_brush():
    source = _grid()
    with pytest.raises(GeometryError):
        sculpt_brush(source, (1, 1, 0), 1.0, vertex_mask=np.full(9, 2.0))
    with pytest.raises(GeometryError):
        sculpt_brush(source, (1, 1, 0), 1.0, brush="magic")


def test_project_to_surface_preserves_target_topology_and_snaps_to_reference():
    reference = plane(width=2.0, depth=2.0, segments=(3, 3))
    target = Mesh(
        np.asarray([[0.2, 0.2, 1], [1.8, 0.2, 1],
                    [1.8, 1.8, 1], [0.2, 1.8, 1]], dtype=float),
        [(0, 1, 2, 3)],
        corner_uvs=np.asarray([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float),
        vertex_attributes={"id": np.arange(4)},
    )
    result = project_to_surface(target, reference, max_distance=2.0)
    np.testing.assert_allclose(result.vertices[:, 2], 0.0, atol=1e-8)
    assert result.faces == target.faces
    np.testing.assert_array_equal(result.corner_uvs, target.corner_uvs)
    np.testing.assert_array_equal(result.vertex_attributes["id"], target.vertex_attributes["id"])



def test_project_to_surface_spatial_sampler_matches_exhaustive_exact_projection():
    rng = np.random.default_rng(20270101)
    reference = subdivide_catmull_clark(
        Mesh.cube(size=(2.0, 1.5, 1.0)), iterations=2
    )
    queries = rng.uniform(
        low=np.asarray(reference.bounds[0]) - 0.7,
        high=np.asarray(reference.bounds[1]) + 0.7,
        size=(48, 3),
    )
    target = Mesh(queries, [])
    actual = project_to_surface(target, reference).vertices
    triangles = reference.vertices[reference.triangulated_faces()]
    expected = np.asarray([
        _closest_point_batch(point, triangles)[0] for point in queries
    ])
    np.testing.assert_allclose(actual, expected, atol=1e-8, rtol=1e-8)


def test_project_to_surface_obeys_distance_guard():
    reference = plane(width=1.0, depth=1.0, segments=(1, 1))
    target = Mesh(np.asarray([[0, 0, 5], [1, 0, 5], [0, 1, 5]], dtype=float),
                  [(0, 1, 2)])
    with pytest.raises(GeometryError):
        project_to_surface(target, reference, max_distance=1.0)


def test_retopology_relax_projects_and_rebalances_without_changing_faces():
    reference = plane(width=4.0, depth=4.0, segments=(8, 8), center=(1, 1, 0))
    vertices = _grid().vertices.copy()
    vertices[:, 2] = 0.4
    vertices[4, :2] = (1.6, 1.3)
    target = Mesh(vertices, _grid().faces)
    original_faces = target.faces
    before = np.linalg.norm(target.vertices[4, :2] - np.asarray([1.0, 1.0]))
    result = retopo_relax(target, reference, iterations=3, strength=0.5)
    after = np.linalg.norm(result.vertices[4, :2] - np.asarray([1.0, 1.0]))
    np.testing.assert_allclose(result.vertices[:, 2], 0.0, atol=1e-8)
    assert result.faces == original_faces
    assert after < before


def test_graph_registers_sculpt_and_retopology_projection():
    graph = NodeGraph("Professional modelling")
    source = graph.add_node("primitive.cube")
    sculpt = graph.add_node(
        "modifier.sculpt", center=(0.0, 0.0, 0.5), radius=1.0,
        brush="draw", strength=0.05,
    )
    graph.connect(source, sculpt, "geometry")
    sculpted = graph.evaluate(sculpt)
    assert sculpted.vertex_count == 8

    target_graph = NodeGraph("Surface projection")
    target = target_graph.add_node("primitive.plane", width=1.0, depth=1.0)
    reference = target_graph.add_node("primitive.uv_sphere", radius=1.0)
    projected = target_graph.add_node("geometry.retopo_project", max_distance=2.0)
    target_graph.connect(target, projected, "geometry")
    target_graph.connect(reference, projected, "reference")
    result = target_graph.evaluate(projected)
    assert result.vertex_count == 4
    relaxed = target_graph.add_node("geometry.retopo_relax", iterations=1)
    target_graph.connect(projected, relaxed, "geometry")
    target_graph.connect(reference, relaxed, "reference")
    relaxed_result = target_graph.evaluate(relaxed)
    assert relaxed_result.faces == result.faces
