import numpy as np
import pytest
import trimesh

from hallsforge import EvaluationCache, GeometryError, Mesh, subdivide_catmull_clark
from hallsforge.transfer import _sample_surface


def test_spatial_surface_sampler_matches_exhaustive_exact_projection():
    source = Mesh.cube()
    source = subdivide_catmull_clark(source, iterations=2)
    rng = np.random.default_rng(20270101)
    queries = rng.uniform(-1.15, 1.15, size=(48, 3))

    reference = trimesh.Trimesh(
        vertices=source.vertices,
        faces=source.triangulated_faces(),
        process=False,
    )
    expected_points, expected_distances, _ = trimesh.proximity.closest_point_naive(
        reference, queries
    )
    triangle_ids, triangle_vertices, weights = _sample_surface(
        source, queries, chunk_size=7
    )
    actual_points = np.einsum(
        "ni,nij->nj", weights, source.vertices[triangle_vertices]
    )
    actual_distances = np.linalg.norm(actual_points - queries, axis=1)

    np.testing.assert_allclose(actual_points, expected_points, atol=1e-9, rtol=1e-9)
    np.testing.assert_allclose(actual_distances, expected_distances, atol=1e-9, rtol=1e-9)
    assert np.all(triangle_ids >= 0)
    assert np.all(triangle_ids < len(source.triangulated_faces()))
    assert np.all(weights >= -1e-12)
    np.testing.assert_allclose(weights.sum(axis=1), 1.0, atol=1e-12)

    empty_ids, empty_vertices, empty_weights = _sample_surface(
        source, np.empty((0, 3), dtype=float)
    )
    assert empty_ids.shape == (0,)
    assert empty_vertices.shape == (0, 3)
    assert empty_weights.shape == (0, 3)

    with pytest.raises(GeometryError, match="target sample"):
        _sample_surface(source, queries, max_distance=0.0)


def test_evaluation_cache_uses_lru_eviction_and_keeps_defensive_copies():
    cache = EvaluationCache(max_entries=2)
    cache.put("oldest", {"values": [1, 2]})
    cache.put("recent", {"values": [3, 4]})

    assert cache.get("oldest") == {"values": [1, 2]}
    cache.put("newest", {"values": [5, 6]})

    assert cache.get("recent") is None
    retrieved = cache.get("oldest")
    retrieved["values"][0] = 999
    assert cache.get("oldest") == {"values": [1, 2]}
    assert cache.size == 2
    assert cache.hits == 3
    assert cache.misses == 1
