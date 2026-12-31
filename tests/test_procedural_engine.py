import numpy as np
import pytest

from hallsforge import (
    EvaluationCache, GeometryError, GeometryProject, Mesh, ModifierStack,
    NodeGraph, load_project, save_project, translation_matrix,
)


def test_graph_builds_bevelled_mesh_and_reuses_content_cache():
    graph = NodeGraph("Bevel test", cache=EvaluationCache(max_entries=16))
    source = graph.add_node("primitive.cube", size=(1.0, 1.5, 1.0))
    finish = graph.add_node(
        "modifier.bevel", width=0.08, edges=[(0, 1)], segments=3,
    )
    graph.connect(source, finish, "geometry")

    first = graph.evaluate(finish)
    original_first_vertex = first.vertices[0].copy()
    first.vertices[0] += 100.0
    second = graph.evaluate(finish)

    assert isinstance(second, Mesh)
    assert second.vertex_count > 8
    np.testing.assert_allclose(second.vertices[0], original_first_vertex)
    assert graph.cache.hits >= 2
    assert graph.evaluation_order(finish) == (source, finish)


def test_graph_rejects_cycles_and_missing_required_inputs():
    graph = NodeGraph("Cycle test")
    source = graph.add_node("primitive.cube")
    first = graph.add_node("modifier.subdivision", iterations=1)
    second = graph.add_node("modifier.subdivision", iterations=1)
    with pytest.raises(GeometryError, match="missing required inputs"):
        graph.validate()
    graph.connect(source, first, "geometry")
    graph.connect(first, second, "geometry")
    with pytest.raises(GeometryError, match="cycle"):
        graph.connect(second, first, "geometry")


def test_graph_project_round_trip_preserves_numpy_parameters_and_output(tmp_path):
    graph = NodeGraph("Saved graph")
    source = graph.add_node("primitive.cube", size=(1.0, 2.0, 3.0))
    moved = graph.add_node(
        "modifier.transform", matrix=translation_matrix((2.0, -1.0, 0.5)),
    )
    graph.connect(source, moved, "geometry")
    stack = ModifierStack("Reusable finish")
    stack.add("modifier.subdivision", name="Smooth", iterations=1)
    project = GeometryProject(
        graph, output_node=moved, modifier_stacks={"finish": stack},
        metadata={"authoring_stage": "geometry", "revision": 7},
    )

    expected = project.evaluate()
    path = save_project(project, tmp_path / "asset")
    reopened = load_project(path)
    actual = reopened.evaluate()

    assert path.suffix == ".hfp"
    assert reopened.metadata["revision"] == 7
    assert "finish" in reopened.modifier_stacks
    np.testing.assert_allclose(actual.vertices, expected.vertices)
    assert actual.faces == expected.faces


def test_modifier_stack_is_ordered_non_destructive_and_supports_disable():
    source = Mesh.cube()
    original = source.vertices.copy()
    stack = ModifierStack("Stack test")
    stack.add("modifier.transform", matrix=translation_matrix((3.0, 0.0, 0.0)))
    stack.add("modifier.subdivision", iterations=1)
    stack.add("modifier.bevel", width=0.05, edges=[(0, 1)])
    stack.set_enabled(2, False)

    result = stack.evaluate(source)
    assert result.vertex_count > source.vertex_count
    np.testing.assert_allclose(source.vertices, original)
    assert result.bounds[0][0] > 2.0
    stack.move(1, 0)
    assert stack.modifiers[0].operation == "modifier.subdivision"


def test_registered_operation_requires_namespaced_unique_name():
    graph = NodeGraph("Unknown operation")
    with pytest.raises(GeometryError, match="Unknown graph operation"):
        graph.add_node("not.registered")
