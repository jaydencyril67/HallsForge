import numpy as np
import pytest

from hallsforge import GeometryError, Mesh, build_lod_chain, mesh_storage_report, topology_report, uv_sphere


def test_mesh_storage_report_counts_exact_numpy_payloads():
    mesh = Mesh(
        np.zeros((4, 3), dtype=np.float64),
        [(0, 1, 2), (0, 2, 3)],
        vertex_attributes={"weight": np.ones(4, dtype=np.float32)},
    )
    report = mesh_storage_report(mesh)
    assert report["domains"]["vertices"] == mesh.vertices.nbytes
    assert report["domains"]["vertex_attributes"] == mesh.vertex_attributes["weight"].nbytes
    assert report["numpy_payload_bytes"] == mesh.vertices.nbytes + mesh.vertex_attributes["weight"].nbytes
    assert "GPU" in report["note"]


def test_lod_chain_keeps_source_and_only_adds_valid_reductions():
    source = uv_sphere(segments=24, rings=12)
    original_vertices = source.vertices.copy()
    levels = build_lod_chain(
        source, ratios=(0.75, 0.5), min_face_count=24,
        preserve_boundary=False, preserve_sharp=False,
        max_normal_deviation_degrees=60.0,
    )
    np.testing.assert_array_equal(source.vertices, original_vertices)
    assert levels[0] is source
    assert all(
        len(levels[index].triangulated_faces()) < len(levels[index - 1].triangulated_faces())
        for index in range(1, len(levels))
    )
    for level in levels:
        report = topology_report(level)
        assert report["is_manifold"]
        assert report["is_consistently_oriented"]


def test_lod_chain_rejects_bad_ratios():
    with pytest.raises(GeometryError):
        build_lod_chain(Mesh.cube(), ratios=(0.5, 0.6))


def test_lod_chain_does_not_reduce_below_the_minimum_face_budget():
    source = Mesh.cube()
    assert build_lod_chain(source, ratios=(0.5,), min_face_count=12) == [source]
