import numpy as np
import pytest
from hallsforge import GeometryError, Mesh, select_edges, select_faces, select_vertices, snap_selection, transform_gizmo, transform_selection


def test_component_selection_derives_adjacent_components():
    mesh = Mesh.cube()
    vertex = select_vertices(mesh, [0, 1, 2, 3])
    assert vertex.mode == "vertex" and vertex.vertices == (0, 1, 2, 3)
    assert len(vertex.edges) == 4 and vertex.faces == (0,)
    edge = select_edges(mesh, [(0, 1), (1, 2)])
    assert edge.vertices == (0, 1, 2)
    face = select_faces(mesh, [0])
    assert face.vertices == (0, 1, 2, 3) and len(face.edges) == 4


def test_proportional_transform_and_gizmo_descriptor():
    mesh = Mesh.cube()
    selected = select_vertices(mesh, [0])
    moved = transform_selection(mesh, selected, translation=(1, 0, 0), proportional_radius=1.5, falloff="linear")
    assert moved.vertices[0, 0] == pytest.approx(mesh.vertices[0, 0] + 1)
    assert moved.vertices[1, 0] > mesh.vertices[1, 0]
    gizmo = transform_gizmo(mesh, selected)
    assert gizmo["mode"] == "vertex" and len(gizmo["axes"]) == 3 and gizmo["handles"]


def test_grid_and_vertex_snapping_are_selection_scoped():
    mesh = Mesh.cube()
    selected = select_vertices(mesh, [0])
    shifted = Mesh(mesh.vertices + 0.23, mesh.faces)
    snapped = snap_selection(mesh, selected, mode="vertex", targets=shifted)
    assert np.allclose(snapped.vertices[0], shifted.vertices[0])
    grid = snap_selection(mesh, selected, mode="grid", grid_size=0.5)
    assert np.allclose(grid.vertices[0] * 2, np.round(grid.vertices[0] * 2))
    assert np.array_equal(grid.vertices[1:], mesh.vertices[1:])


def test_invalid_component_and_snap_inputs_are_rejected():
    mesh = Mesh.cube()
    with pytest.raises(GeometryError):
        select_vertices(mesh, [0, 0])
    with pytest.raises(GeometryError):
        select_edges(mesh, [(0, 20)])
    with pytest.raises(GeometryError):
        snap_selection(mesh, select_vertices(mesh, [0]), mode="vertex")

from hallsforge import select_edge_loop, select_edge_ring


def test_edge_loop_and_edge_ring_selection_helpers():
    mesh = Mesh.cube()
    seed = tuple(map(int, mesh.edges[0]))
    loop = select_edge_loop(mesh, seed)
    ring = select_edge_ring(mesh, seed)
    assert loop.mode == "edge" and seed in loop.edges
    assert ring.mode == "edge" and seed in ring.edges
    assert len(loop.edges) >= 1 and len(ring.edges) >= 1
