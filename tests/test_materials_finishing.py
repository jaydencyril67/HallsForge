import json
import struct

import numpy as np
import pytest

from hallsforge import (
    DEFAULT_CLAY, DEFAULT_POLISHED_METAL, GeometryError, Material, Mesh,
    NodeGraph, SceneNode, export_glb, polish_mesh, topology_report, uv_sphere,
)
from hallsforge.shading import scene_ambient_occlusion


def _glb_json(path):
    data = path.read_bytes()
    json_length, chunk_type = struct.unpack_from("<II", data, 12)
    assert chunk_type == 0x4E4F534A
    return json.loads(data[20:20 + json_length])


def test_default_export_contains_grey_vertex_colour_without_materials_or_maps(tmp_path):
    target = export_glb(Mesh.cube(), tmp_path / "clay.glb")
    document = _glb_json(target)
    primitive = document["meshes"][0]["primitives"][0]
    colour = document["accessors"][primitive["attributes"]["COLOR_0"]]
    buffer_view = document["bufferViews"][colour["bufferView"]]
    glb_bytes = target.read_bytes()
    binary_start = 20 + struct.unpack_from("<I", glb_bytes, 12)[0] + 8
    byte_offset = binary_start + buffer_view.get("byteOffset", 0) + colour.get("byteOffset", 0)
    colours = np.frombuffer(
        glb_bytes, dtype="<f4", count=colour["count"] * 4, offset=byte_offset
    ).reshape((-1, 4))

    assert "materials" not in document
    assert "textures" not in document
    assert "images" not in document
    assert "material" not in primitive
    assert colour["type"] == "VEC4"
    assert colour["componentType"] == 5126
    assert colour["count"] == document["accessors"][primitive["attributes"]["POSITION"]]["count"]
    assert np.allclose(colours[:, 3], DEFAULT_CLAY.base_color[3])
    assert len(np.unique(np.round(colours[:, :3], 4), axis=0)) >= 4
    assert float(np.ptp(colours[:, :3].mean(axis=1))) > 0.12
    assert float(colours[:, :3].min()) < DEFAULT_CLAY.base_color[0] * 0.70
    assert float(colours[:, :3].max()) > DEFAULT_CLAY.base_color[0] * 0.85
    assert DEFAULT_POLISHED_METAL is DEFAULT_CLAY


def test_material_constructor_defaults_to_neutral_nonmetallic_clay():
    material = Material()
    assert material.name == DEFAULT_CLAY.name
    assert material.base_color == pytest.approx((0.46, 0.47, 0.49, 1.0))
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


def test_scene_contact_occlusion_darkens_nearby_component_vertices():
    target_mesh = Mesh.cube()
    blocker_mesh = Mesh.cube(size=0.2)
    target = SceneNode("Target", target_mesh)
    blocker_transform = np.eye(4, dtype=float)
    blocker_transform[:3, 3] = (0.6, 0.6, 0.6)
    blocker = SceneNode("Nearby Blocker", blocker_mesh)

    occlusion = scene_ambient_occlusion([
        (target, np.eye(4, dtype=float)),
        (blocker, blocker_transform),
    ])

    assert occlusion[id(target)].shape == (target_mesh.vertex_count,)
    assert float(occlusion[id(target)].min()) < 0.80
    assert np.all(occlusion[id(target)] <= 1.0)
    assert np.all(occlusion[id(target)] >= 0.66)


def test_scene_contact_occlusion_is_calculated_per_shared_mesh_placement():
    shared_mesh = Mesh.cube()
    near_target = SceneNode("Near target", shared_mesh)
    far_transform = np.eye(4, dtype=float)
    far_transform[:3, 3] = (10.0, 0.0, 0.0)
    far_target = SceneNode("Far target", shared_mesh, far_transform)

    blocker_transform = np.eye(4, dtype=float)
    blocker_transform[:3, 3] = (0.6, 0.6, 0.6)
    blocker = SceneNode("Nearby blocker", Mesh.cube(size=0.2), blocker_transform)

    occlusion = scene_ambient_occlusion([
        (near_target, np.eye(4, dtype=float)),
        (far_target, far_transform),
        (blocker, blocker_transform),
    ])

    assert occlusion[id(near_target)].min() < 0.80
    assert occlusion[id(far_target)].min() > 0.95


def test_curved_geometry_gets_continuous_directional_clay_values(tmp_path):
    target = export_glb(
        uv_sphere(radius=1.0, segments=24, rings=12),
        tmp_path / "curved-clay.glb",
    )
    document = _glb_json(target)
    primitive = document["meshes"][0]["primitives"][0]
    accessor = document["accessors"][primitive["attributes"]["COLOR_0"]]
    buffer_view = document["bufferViews"][accessor["bufferView"]]
    data = target.read_bytes()
    binary_start = 20 + struct.unpack_from("<I", data, 12)[0] + 8
    offset = binary_start + buffer_view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    values = np.frombuffer(
        data, dtype="<f4", count=accessor["count"] * 4, offset=offset
    ).reshape((-1, 4))

    assert len(np.unique(np.round(values[:, :3], 4), axis=0)) > 20
    assert float(np.ptp(values[:, :3].mean(axis=1))) > 0.08
