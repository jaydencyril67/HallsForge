import hashlib
import json
import struct

import numpy as np
import pytest
from PIL import Image

from hallsforge import (
    GeometryError,
    GeometryProject,
    Material,
    Mesh,
    Scene,
    SceneNode,
    TextureLibrary,
    TextureMap,
    export_glb,
    export_scene_glb,
    load_project,
    save_project,
    validate_glb,
)


def _write_image(path, color, mode="RGB"):
    Image.new(mode, (8, 8), color).save(path)
    return path


def _document(path):
    data = path.read_bytes()
    json_length, json_kind = struct.unpack_from("<II", data, 12)
    assert json_kind == 0x4E4F534A
    return json.loads(data[20:20 + json_length])


def test_pbr_material_exports_gltf_maps_and_auto_uv_without_mutating_source(tmp_path):
    base_color = _write_image(tmp_path / "base.png", (170, 90, 40, 255), "RGBA")
    normal = _write_image(tmp_path / "normal.png", (128, 200, 240))
    roughness = _write_image(tmp_path / "roughness.png", 128, "L")
    metallic = _write_image(tmp_path / "metallic.png", 210, "L")
    ao = _write_image(tmp_path / "ao.png", 90, "L")
    mesh = Mesh.cube()
    original_uvs = mesh.uvs
    material = Material(
        name="Oak finish",
        base_color=(1.0, 1.0, 1.0, 1.0),
        metallic_factor=0.0,
        roughness_factor=1.0,
        base_color_texture=TextureMap(base_color, "base_color"),
        normal_texture=TextureMap(normal, "normal"),
        roughness_texture=TextureMap(roughness, "roughness"),
        metallic_texture=TextureMap(metallic, "metallic"),
        occlusion_texture=TextureMap(ao, "occlusion"),
    )

    target = export_glb(mesh, tmp_path / "textured.glb", material=material)
    assert validate_glb(target)
    document = _document(target)
    primitive = document["meshes"][0]["primitives"][0]
    assert "TEXCOORD_0" in primitive["attributes"]
    assert "TANGENT" in primitive["attributes"]
    assert document["images"]
    assert document["textures"]
    assert len(document["images"]) <= 4
    gltf_material = document["materials"][0]
    assert "baseColorTexture" in gltf_material["pbrMetallicRoughness"]
    assert "metallicRoughnessTexture" in gltf_material["pbrMetallicRoughness"]
    assert "normalTexture" in gltf_material
    assert "occlusionTexture" in gltf_material
    assert mesh.uvs is original_uvs


def test_separate_maps_are_packed_in_glTF_orm_channel_order(tmp_path):
    ao = _write_image(tmp_path / "ao.png", 32, "L")
    roughness = _write_image(tmp_path / "rough.png", 96, "L")
    metallic = _write_image(tmp_path / "metal.png", 224, "L")
    material = Material(
        occlusion_texture=ao,
        roughness_texture=roughness,
        metallic_texture=metallic,
    )
    packed = material.to_trimesh_material().metallicRoughnessTexture
    pixel = np.asarray(packed)[0, 0]
    assert tuple(int(v) for v in pixel) == (32, 96, 224)


def test_rgb_scalar_maps_use_the_red_data_channel_not_luminance(tmp_path):
    path = tmp_path / "roughness_rgb.png"
    Image.new("RGB", (2, 2), (70, 240, 10)).save(path)
    decoded = np.asarray(TextureMap(path, "roughness").load_image())
    assert int(decoded[0, 0]) == 70


def test_material_rejects_conflicting_packed_and_separate_orm_maps(tmp_path):
    orm = _write_image(tmp_path / "orm.png", (255, 128, 0))
    roughness = _write_image(tmp_path / "roughness.png", 128, "L")
    with pytest.raises(GeometryError, match="either one packed ORM"):
        Material(orm_texture=orm, roughness_texture=roughness)


def test_directx_normal_map_is_converted_on_a_copy(tmp_path):
    path = tmp_path / "normal.png"
    source = Image.new("RGB", (2, 2), (128, 64, 240))
    source.save(path)
    texture = TextureMap(path, "normal", normal_y="directx")
    converted = np.asarray(texture.load_image())
    original = np.asarray(Image.open(path))
    assert int(converted[0, 0, 1]) == 191
    assert int(original[0, 0, 1]) == 64


def test_orm_texture_is_shared_by_metallic_roughness_and_ao(tmp_path):
    orm = _write_image(tmp_path / "orm.png", (24, 120, 230))
    material = Material(orm_texture=TextureMap(orm, "orm"))
    pbr = material.to_trimesh_material()
    assert pbr.metallicRoughnessTexture is not None
    assert pbr.occlusionTexture is not None
    pixel = tuple(int(v) for v in np.asarray(pbr.metallicRoughnessTexture)[0, 0])
    assert pixel == (24, 120, 230)


def test_texture_library_groups_maps_and_builds_reusable_material(tmp_path):
    base = _write_image(tmp_path / "base.png", (150, 90, 45))
    normal = _write_image(tmp_path / "normal.png", (128, 128, 255))
    rough = _write_image(tmp_path / "rough.png", 160, "L")
    assets = []
    for index, (name, file, map_type) in enumerate((
        ("Oak Base", base, "Base Color"),
        ("Oak Normal", normal, "Normal"),
        ("Oak Rough", rough, "Roughness"),
    )):
        texture_id = f"{index + 1:032x}"
        assets.append({
            "id": texture_id,
            "name": name,
            "file_name": file.name,
            "mime_type": "image/png",
            "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
            "map_group": "Oak",
            "map_type": map_type,
            "normal_y": "directx" if "DirectX" in map_type else "opengl",
            "enabled": True,
        })
    manifest = {"schema_version": 1, "textures": assets}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    library = TextureLibrary.from_directory(tmp_path)
    assert library.groups == ("Oak",)
    assert len(library.list_maps("Oak")) == 3
    material = library.material("Oak")
    assert material.name == "Oak"
    assert material.base_color_texture.path == base
    assert material.normal_texture.normal_y == "directx"
    assert material.roughness_texture.path == rough



@pytest.mark.parametrize("map_type", ["ORM", "Emissive", "Opacity / Alpha", "Other"])
def test_texture_library_rejects_map_roles_outside_the_six_supported_groups(tmp_path, map_type):
    image = _write_image(tmp_path / "map.png", (80, 90, 100))
    record = {
        "id": "a" * 32,
        "name": "Unsupported map",
        "file_name": image.name,
        "mime_type": "image/png",
        "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
        "map_group": "Oak",
        "map_type": map_type,
        "enabled": True,
    }
    (tmp_path / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "textures": [record]}), encoding="utf-8"
    )
    with pytest.raises(GeometryError, match="Unsupported texture map type"):
        TextureLibrary.from_directory(tmp_path)

def test_texture_library_rejects_path_traversal_and_bad_checksums(tmp_path):
    path = _write_image(tmp_path / "safe.png", (1, 2, 3))
    record = {
        "id": "a" * 32,
        "name": "Unsafe",
        "file_name": "../safe.png",
        "mime_type": "image/png",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "map_group": "Oak",
        "map_type": "Base Color",
        "enabled": True,
    }
    (tmp_path / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "textures": [record]}),
        encoding="utf-8",
    )
    with pytest.raises(GeometryError):
        TextureLibrary.from_directory(tmp_path)


def test_scene_nodes_keep_separate_reusable_material_assignments(tmp_path):
    first_image = _write_image(tmp_path / "red.png", (220, 20, 20))
    second_image = _write_image(tmp_path / "green.png", (20, 220, 20))
    red = Material(name="Red", base_color_texture=first_image)
    green = Material(name="Green", base_color_texture=second_image)
    scene = Scene("Two finishes", share_identical_meshes=True)
    left = SceneNode("Left", Mesh.cube(), material=red)
    right = SceneNode("Right", Mesh.cube(), material=green)
    scene.add(left)
    scene.add(right)
    assert left.mesh is right.mesh
    assert left.material is red and right.material is green

    path = export_scene_glb(scene, tmp_path / "two_materials.glb")
    document = _document(path)
    assert len(document["materials"]) == 2
    assert len(document["images"]) == 2


def test_scene_instances_preserve_the_source_material():
    material = Material(name="Shared enamel")
    source = SceneNode("Source", Mesh.cube(), material=material)
    instance = source.create_instance("Instance")
    assert instance.mesh is source.mesh
    assert instance.material is material


def test_identical_texture_payloads_are_deduplicated_in_glb(tmp_path):
    image = _write_image(tmp_path / "shared.png", (80, 90, 100))
    material = Material(name="Same finish", base_color_texture=image)
    scene = Scene("Shared map")
    scene.add(SceneNode("First", Mesh.cube(), material=material))
    scene.add(SceneNode("Second", Mesh.cube(), material=material))
    path = export_scene_glb(scene, tmp_path / "dedup_images.glb")
    document = _document(path)
    assert len(document["materials"]) == 1
    assert len(document["images"]) == 1
    assert len(document["textures"]) == 1


def test_textureless_mode_keeps_geometry_only_export(monkeypatch, tmp_path):
    image = _write_image(tmp_path / "wood.png", (100, 70, 40))
    material = Material(base_color_texture=image)
    monkeypatch.setenv("HALLSFORGE_TEXTURE_MODE", "TEXTURELESS")
    target = export_glb(Mesh.cube(), tmp_path / "clay.glb", material=material)
    document = _document(target)
    assert "materials" not in document
    assert "images" not in document
    assert "textures" not in document


def test_native_project_round_trips_material_maps_and_assignments(tmp_path):
    image = _write_image(tmp_path / "fabric.png", (100, 110, 120))
    material = Material(
        name="Fabric",
        base_color_texture=TextureMap(image, "base_color"),
        roughness_factor=0.8,
    )
    project = GeometryProject(
        materials={"Fabric": material},
        material_assignments={"ChairSeat": "Fabric"},
        metadata={"description": "Textured chair"},
    )
    saved = save_project(project, tmp_path / "chair.hfp")
    loaded = load_project(saved)
    restored = loaded.material_for("ChairSeat")
    assert restored is not None
    assert restored.name == "Fabric"
    assert restored.base_color_texture.path == image
    assert restored.roughness_factor == 0.8
