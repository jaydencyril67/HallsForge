import numpy as np
import pytest

from hallsforge import (
    GeometryError, Mesh, NodeGraph, collapse_edge, mesh_quality_report,
    simplify_mesh, smooth_mesh, topology_report,
)


def _grid_with_peak():
    vertices = []
    for y in range(3):
        for x in range(3):
            z = 1.0 if (x, y) == (1, 1) else 0.0
            vertices.append((float(x), float(y), z))
    faces = []
    for y in range(2):
        for x in range(2):
            a = y * 3 + x
            faces.append((a, a + 1, a + 4, a + 3))
    return Mesh(np.asarray(vertices), faces)


def test_mesh_quality_report_describes_cube_and_triangle_quality():
    report = mesh_quality_report(Mesh.cube())
    assert report["vertex_count"] == 8
    assert report["face_count"] == 6
    assert report["triangle_count"] == 12
    assert report["surface_area"] == pytest.approx(6.0)
    assert report["edge_length_min"] == pytest.approx(1.0)
    assert report["edge_length_max"] == pytest.approx(1.0)
    assert report["degenerate_triangle_count"] == 0
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]


def test_mesh_quality_report_flags_non_manifold_topology():
    points = np.asarray([
        [0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1]
    ], dtype=float)
    mesh = Mesh(points, [(0, 1, 2), (1, 0, 3), (0, 1, 4)])
    report = mesh_quality_report(mesh)
    assert report["non_manifold_edge_count"] == 1
    assert not report["is_manifold"]


def test_taubin_smoothing_reduces_shrinkage_and_keeps_boundary_fixed():
    mesh = _grid_with_peak()
    laplacian = smooth_mesh(
        mesh, iterations=1, factor=0.5, method="laplacian",
        preserve_boundary=True, preserve_sharp=False,
    )
    taubin = smooth_mesh(
        mesh, iterations=1, factor=0.5, method="taubin", mu=-0.53,
        preserve_boundary=True, preserve_sharp=False,
    )
    boundary = [0, 1, 2, 3, 5, 6, 7, 8]
    np.testing.assert_allclose(taubin.vertices[boundary], mesh.vertices[boundary])
    assert taubin.vertices[4, 2] > laplacian.vertices[4, 2]
    assert taubin.vertices[4, 2] < mesh.vertices[4, 2]


def test_smoothing_preserves_uvs_and_all_attribute_domains():
    source = _grid_with_peak()
    source = Mesh(
        source.vertices, source.faces,
        corner_uvs=np.arange(source.corner_count * 2, dtype=float).reshape(-1, 2),
        vertex_attributes={"weight": np.arange(source.vertex_count, dtype=float)},
        face_attributes={"region": np.arange(source.face_count, dtype=np.int32)},
        corner_attributes={"mask": np.arange(source.corner_count, dtype=float)},
    )
    smoothed = smooth_mesh(
        source, preserve_boundary=False, preserve_sharp=False,
        method="laplacian", factor=0.1,
    )
    np.testing.assert_array_equal(smoothed.corner_uvs, source.corner_uvs)
    np.testing.assert_array_equal(smoothed.vertex_attributes["weight"], source.vertex_attributes["weight"])
    np.testing.assert_array_equal(smoothed.face_attributes["region"], source.face_attributes["region"])
    np.testing.assert_array_equal(smoothed.corner_attributes["mask"], source.corner_attributes["mask"])


def test_smoothing_rejects_non_manifold_mesh():
    points = np.asarray([
        [0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1]
    ], dtype=float)
    mesh = Mesh(points, [(0, 1, 2), (1, 0, 3), (0, 1, 4)])
    with pytest.raises(GeometryError):
        smooth_mesh(mesh)


def test_collapse_edge_preserves_manifold_topology_and_attribute_domains():
    source = Mesh.cube()
    source = Mesh(
        source.vertices, source.faces,
        corner_uvs=np.arange(source.corner_count * 2, dtype=float).reshape(-1, 2),
        vertex_attributes={"weight": np.arange(source.vertex_count, dtype=float)},
        face_attributes={"region": np.arange(source.face_count, dtype=np.int32)},
        corner_attributes={"loop_id": np.arange(source.corner_count, dtype=np.int32)},
    )
    result = collapse_edge(
        source, (0, 1), preserve_boundary=False, preserve_sharp=False,
        max_normal_deviation_degrees=89.0,
    )
    assert result.face_count == 10
    assert result.vertex_count == source.vertex_count - 1
    assert topology_report(result)["is_manifold"]
    assert topology_report(result)["is_consistently_oriented"]
    assert result.corner_uvs.shape == (result.corner_count, 2)
    assert result.vertex_attributes["weight"].shape == (result.vertex_count,)
    assert result.face_attributes["region"].shape == (result.face_count,)
    assert result.corner_attributes["loop_id"].shape == (result.corner_count,)


def test_collapse_edge_blocks_boundary_and_sharp_feature_damage():
    plane = Mesh(
        np.asarray([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], dtype=float),
        [(0, 1, 2), (0, 2, 3)],
    )
    with pytest.raises(GeometryError):
        collapse_edge(plane, (0, 2), preserve_boundary=True)


def test_collapse_edge_enforces_valid_edge_indices():
    with pytest.raises(GeometryError):
        collapse_edge(Mesh.cube(), (0, 99))


def test_simplify_mesh_reduces_faces_without_breaking_closed_topology():
    result = simplify_mesh(
        Mesh.cube(), 10, max_collapses=4, preserve_boundary=False,
        preserve_sharp=False, max_normal_deviation_degrees=89.0,
    )
    assert result.face_count <= 10
    report = topology_report(result)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]


def test_simplify_mesh_keeps_feature_vertices_when_requested():
    result = simplify_mesh(Mesh.cube(), 4, max_collapses=4, preserve_boundary=False)
    assert result.face_count == 12


def test_graph_exposes_smoothing_and_simplification_modifiers():
    graph = NodeGraph("Advanced geometry nodes")
    source = graph.add_node("primitive.cube")
    smooth = graph.add_node(
        "modifier.smooth", method="laplacian", factor=0.1,
        preserve_sharp=False,
    )
    graph.connect(source, smooth, "geometry")
    result = graph.evaluate(smooth)
    assert isinstance(result, Mesh)

    reduced_graph = NodeGraph("Simplification graph")
    source = reduced_graph.add_node("primitive.cube")
    reduced = reduced_graph.add_node(
        "modifier.simplify", target_face_count=10, max_collapses=4,
        preserve_boundary=False, preserve_sharp=False,
        max_normal_deviation_degrees=89.0,
    )
    reduced_graph.connect(source, reduced, "geometry")
    reduced_result = reduced_graph.evaluate(reduced)
    assert reduced_result.face_count <= 10



def test_quadric_simplification_reduces_geometry_and_keeps_valid_topology():
    source = Mesh.cube()
    result = simplify_mesh(
        source, 10, max_collapses=4, preserve_boundary=False,
        preserve_sharp=False, max_normal_deviation_degrees=89.0,
        method="quadric",
    )
    assert result.face_count <= 10
    report = topology_report(result)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]


def test_simplification_rejects_unknown_strategy():
    with pytest.raises(GeometryError):
        simplify_mesh(Mesh.cube(), 8, method="unknown")
