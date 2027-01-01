import json
import struct

import numpy as np
import pytest

from hallsforge import (
    DEFAULT_CLAY, DEFAULT_POLISHED_METAL, GeometryError, Material, Mesh,
    NodeGraph, export_glb, polish_mesh, topology_report, uv_sphere,
)


def _glb_json(path):
    data = path.read_bytes()
    json_length, chunk_type = struct.unpack_from("<II", data, 12)
    assert chunk_type == 0x4E4F534A
    return json.loads(data[20:20 + json_length])


def test_default_export_embeds_neutral_clay_pbr_material(tmp_path):
    target = export_glb(Mesh.cube(), tmp_path / "metal.glb")
    material = _glb_json(target)["materials"][0]
    pbr = material["pbrMetallicRoughness"]

    assert material["name"] == DEFAULT_CLAY.name
    assert pbr["metallicFactor"] == pytest.approx(0.0)
    assert pbr["roughnessFactor"] == pytest.approx(0.92)
    assert pbr["baseColorFactor"][0] == pytest.approx(0.78, abs=0.01)
    assert pbr["baseColorFactor"][1] == pytest.approx(0.79, abs=0.01)
    assert pbr["baseColorFactor"][2] == pytest.approx(0.81, abs=0.01)
    assert "baseColorTexture" not in pbr
    assert "metallicRoughnessTexture" not in pbr
    assert "normalTexture" not in material
    assert DEFAULT_POLISHED_METAL is DEFAULT_CLAY


def test_material_constructor_defaults_to_neutral_nonmetallic_clay():
    material = Material()
    assert material.name == DEFAULT_CLAY.name
    assert material.base_color == pytest.approx((0.78, 0.79, 0.81, 1.0))
    assert material.metallic_factor == 0.0
    assert material.roughness_factor == pytest.approx(0.92)


def test_export_accepts_custom_pbr_material(tmp_path):
    custom = Material(
        name="Satin Titanium",
        base_color=(0.48, 0.51, 0.55),
        metallic_factor=0.9,
        roughness_factor=0.3,
    )
    target = export_glb(Mesh.cube(), tmp_path / "titanium.glb", material=custom)
    material = _glb_json(target)["materials"][0]
    pbr = material["pbrMetallicRoughness"]

    assert material["name"] == "Satin Titanium"
    assert pbr["metallicFactor"] == pytest.approx(0.9)
    assert pbr["roughnessFactor"] == pytest.approx(0.3)
    assert pbr["baseColorFactor"][3] == pytest.approx(1.0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"base_color": (1.2, 0.0, 0.0)},
        {"base_color": (float("nan"), 0.0, 0.0)},
        {"metallic_factor": -0.1},
        {"roughness_factor": 1.1},
        {"name": ""},
    ],
)
def test_material_rejects_invalid_pbr_values(kwargs):
    with pytest.raises(GeometryError):
        Material(**kwargs)


def test_polish_mesh_adds_multisegment_edge_geometry_and_preserves_topology():
    source = Mesh.cube()
    finished = polish_mesh(source, bevel_ratio=0.012, segments=3)

    assert finished.vertex_count > source.vertex_count
    assert finished.face_count > source.face_count
    report = topology_report(finished)
    assert report["is_manifold"]
    assert report["is_consistently_oriented"]
    np.testing.assert_array_equal(source.vertices, Mesh.cube().vertices)


def test_polish_mesh_leaves_gently_curved_surfaces_untouched():
    source = uv_sphere(radius=1.0, segments=32, rings=16)
    finished = polish_mesh(source, sharp_angle_degrees=35.0)

    assert finished.vertex_count == source.vertex_count
    assert finished.face_count == source.face_count
    np.testing.assert_array_equal(finished.vertices, source.vertices)


def test_polish_modifier_is_available_in_procedural_graphs():
    graph = NodeGraph("Polished asset")
    source = graph.add_node("primitive.cube")
    finish = graph.add_node(
        "modifier.polish", bevel_ratio=0.012, segments=3,
        sharp_angle_degrees=35.0,
    )
    graph.connect(source, finish, "geometry")
    result = graph.evaluate(finish)

    assert isinstance(result, Mesh)
    assert result.vertex_count > Mesh.cube().vertex_count
