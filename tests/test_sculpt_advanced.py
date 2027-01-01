import numpy as np
import pytest
from hallsforge import GeometryError, Mesh, MultiresolutionMesh, SculptLayerStack, sculpt_brush, uv_sphere


@pytest.mark.parametrize("brush", ["blob", "clay", "layer", "crease", "scrape"])
def test_extra_sculpt_brushes_produce_finite_geometry(brush):
    mesh = uv_sphere(radius=1.0, segments=16, rings=8)
    result = sculpt_brush(mesh, (0, 0, 1), 0.8, brush=brush, strength=0.02)
    assert result.vertices.shape == mesh.vertices.shape
    assert np.isfinite(result.vertices).all()


def test_sculpt_layers_support_visibility_and_opacity():
    stack = SculptLayerStack(Mesh.cube())
    stack.add_layer("Raised detail")
    changed = stack.sculpt("Raised detail", center=(0, 0, 0.5), radius=1.0, brush="inflate", strength=0.08)
    assert not np.allclose(changed.vertices, stack.base.vertices)
    stack.set_layer("Raised detail", visible=False)
    assert np.allclose(stack.evaluate().vertices, stack.base.vertices)
    stack.set_layer("Raised detail", visible=True, opacity=0.5)
    assert not np.allclose(stack.evaluate().vertices, stack.base.vertices)


def test_multiresolution_builds_and_sculpts_levels():
    multires = MultiresolutionMesh(Mesh.cube(), max_levels=3)
    multires.subdivide()
    assert multires.level_count == 2
    assert multires.mesh().face_count > Mesh.cube().face_count
    multires.sculpt(center=(0, 0, 0.5), radius=0.8, brush="draw", strength=0.01)
    assert multires.level_count == 2


def test_multiresolution_budget_is_enforced():
    multires = MultiresolutionMesh(Mesh.cube(), max_levels=1)
    with pytest.raises(GeometryError):
        multires.subdivide()

def test_sculpt_layer_stack_mask_protects_and_can_be_inverted():
    mesh = Mesh.cube()
    stack = SculptLayerStack(mesh)
    stack.add_layer("Masked detail")
    stack.set_mask(np.ones(mesh.vertex_count))
    unchanged = stack.sculpt(
        "Masked detail", center=(0, 0, 0.5), radius=2.0,
        brush="inflate", strength=0.1,
    )
    assert np.allclose(unchanged.vertices, mesh.vertices)
    stack.invert_mask()
    changed = stack.sculpt(
        "Masked detail", center=(0, 0, 0.5), radius=2.0,
        brush="inflate", strength=0.1,
    )
    assert not np.allclose(changed.vertices, mesh.vertices)
    stack.clear_mask()
    assert np.allclose(stack.mask, 0.0)
