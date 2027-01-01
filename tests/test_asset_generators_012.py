import json
import struct

import numpy as np
import pytest

from hallsforge import (
    CLAY_STUDIO, GeometryError, Mesh, NodeGraph, Scene,
    asset_generator_names, build_asset, export_scene_glb, plane,
    surface_relief, topology_report, unwrap_uv, validate_glb,
)


def _glb_json(path):
    data = path.read_bytes()
    size, kind = struct.unpack_from("<II", data, 12)
    assert kind == 0x4E4F534A
    return json.loads(data[20:20 + size])


@pytest.mark.parametrize("kind", asset_generator_names())
def test_specialised_asset_generators_return_uv_mapped_editable_scenes(kind, tmp_path):
    scene = build_asset(kind)
    assert isinstance(scene, Scene)
    nodes = list(scene.traverse())
    assert nodes
    mesh_nodes = [node for node in nodes if node.mesh is not None]
    assert mesh_nodes
    assert all(node.mesh.corner_uvs is not None for node in mesh_nodes)
    assert all(node.mesh.vertex_count >= 4 for node in mesh_nodes)

    target = export_scene_glb(scene, tmp_path / f"{kind}.glb")
    assert validate_glb(target)
    document = _glb_json(target)
    assert "images" not in document
    assert "textures" not in document
    assert document["materials"][0]["name"] == "HallsForge Neutral Clay"
    for mesh_record in document["meshes"]:
        for primitive in mesh_record["primitives"]:
            assert "TEXCOORD_0" in primitive["attributes"]


def test_asset_generator_rejects_unknown_names():
    with pytest.raises(GeometryError, match="available generators"):
        build_asset("spaceship")


def test_surface_relief_is_deterministic_physical_geometry_and_preserves_uvs():
    source = unwrap_uv(plane(width=2.0, depth=2.0, segments=(12, 12)))
    first = surface_relief(
        source, amplitude=0.025, wavelength=0.38, octaves=3, seed=42
    )
    repeat = surface_relief(
        source, amplitude=0.025, wavelength=0.38, octaves=3, seed=42
    )
    different = surface_relief(
        source, amplitude=0.025, wavelength=0.38, octaves=3, seed=43
    )

    np.testing.assert_array_equal(first.corner_uvs, source.corner_uvs)
    np.testing.assert_allclose(first.vertices, repeat.vertices, atol=0.0)
    assert not np.allclose(first.vertices, different.vertices)
    assert not np.allclose(first.vertices, source.vertices)
    assert topology_report(first)["boundary_edge_count"] == topology_report(source)["boundary_edge_count"]


def test_surface_relief_protects_open_boundaries_and_honours_vertex_mask():
    source = plane(width=2.0, depth=2.0, segments=(8, 8))
    mask = np.ones(source.vertex_count, dtype=float)
    mask[40] = 0.0
    result = surface_relief(
        source, amplitude=0.03, wavelength=0.45, seed=7, mask=mask,
        preserve_boundary=True,
    )
    report = topology_report(source)
    boundary = sorted({vertex for edge in report["boundary_edges"] for vertex in edge})
    np.testing.assert_array_equal(result.vertices[boundary], source.vertices[boundary])
    np.testing.assert_array_equal(result.vertices[40], source.vertices[40])
    assert not np.allclose(result.vertices, source.vertices)


def test_surface_relief_validates_mask_and_detail_parameters():
    mesh = plane(segments=(2, 2))
    with pytest.raises(GeometryError):
        surface_relief(mesh, mask=np.zeros(mesh.vertex_count - 1))
    with pytest.raises(GeometryError):
        surface_relief(mesh, wavelength=0.0)
    with pytest.raises(GeometryError):
        surface_relief(mesh, octaves=0)


def test_surface_relief_is_available_in_procedural_node_graphs():
    graph = NodeGraph("Fine surface finish")
    source = graph.add_node("primitive.plane", width=2.0, depth=2.0, segments=(8, 8))
    detail = graph.add_node(
        "modifier.surface_relief",
        amplitude=0.01,
        wavelength=0.35,
        octaves=2,
        seed=11,
    )
    graph.connect(source, detail, "geometry")
    result = graph.evaluate(detail)
    assert isinstance(result, Mesh)
    assert not np.allclose(result.vertices, graph.evaluate(source).vertices)


def test_clay_studio_profile_frames_objects_without_changing_the_glb(tmp_path):
    bounds = np.asarray(((-1.0, -0.5, 0.0), (1.0, 0.5, 2.0)))
    camera = CLAY_STUDIO.camera_for_bounds(bounds)
    assert camera["target"] == pytest.approx((0.0, 0.0, 1.0))
    assert camera["distance"] > 2.0
    settings = CLAY_STUDIO.to_dict()
    assert settings["environment"] == "neutral"
    assert settings["tone_mapping"] == "aces"
    assert "texture" not in settings
    with pytest.raises(GeometryError):
        CLAY_STUDIO.camera_for_bounds(np.zeros((2, 3)))
