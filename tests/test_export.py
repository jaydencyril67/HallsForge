import struct

import pytest

from hallsforge import ExportError, Mesh, export_glb, validate_glb


def test_cube_exports_to_valid_glb(tmp_path):
    target = export_glb(Mesh.cube(), tmp_path / "cube.glb", name="Test Cube")
    assert target.exists()
    assert target.stat().st_size > 100
    assert validate_glb(target)
    magic, version, length = struct.unpack_from("<4sII", target.read_bytes(), 0)
    assert magic == b"glTF"
    assert version == 2
    assert length == target.stat().st_size


def test_invalid_glb_is_rejected():
    with pytest.raises(ExportError):
        validate_glb(b"not a glb file")


def test_exported_glb_can_be_loaded_as_a_scene(tmp_path):
    import trimesh
    target = export_glb(Mesh.cube(), tmp_path / "roundtrip.glb")
    scene = trimesh.load(target, force="scene")
    assert len(scene.geometry) == 1
    loaded = next(iter(scene.geometry.values()))
    assert len(loaded.vertices) == 8
    assert len(loaded.faces) == 12


def test_exporter_accepts_vertex_uvs(tmp_path):
    import numpy as np
    cube = Mesh.cube()
    uv = np.zeros((cube.vertex_count, 2), dtype=float)
    uv[:, 0] = np.linspace(0.0, 1.0, cube.vertex_count)
    cube.uvs = uv
    target = export_glb(cube, tmp_path / "uv_asset.glb")
    assert validate_glb(target)


def test_default_export_preserves_uvs_without_material_payload(tmp_path):
    import json
    import numpy as np
    cube = Mesh.cube()
    uv = np.column_stack((np.linspace(0.0, 1.0, cube.vertex_count), np.zeros(cube.vertex_count)))
    cube.uvs = uv
    target = export_glb(cube, tmp_path / "geometry_only.glb")
    data = target.read_bytes()
    json_size, kind = struct.unpack_from("<II", data, 12)
    assert kind == 0x4E4F534A
    document = json.loads(data[20:20 + json_size])
    primitive = document["meshes"][0]["primitives"][0]
    assert "TEXCOORD_0" in primitive["attributes"]
    assert "COLOR_0" in primitive["attributes"]
    assert "materials" not in document
    assert "textures" not in document
    assert "images" not in document


def _glb_position_count(path):
    import json
    data = path.read_bytes()
    json_size, kind = struct.unpack_from("<II", data, 12)
    assert kind == 0x4E4F534A
    document = json.loads(data[20:20 + json_size])
    primitive = document["meshes"][0]["primitives"][0]
    accessor = document["accessors"][primitive["attributes"]["POSITION"]]
    return accessor["count"]


def test_export_reuses_identical_corner_records_without_losing_geometry(tmp_path):
    import numpy as np

    mesh = Mesh(
        np.asarray([
            [0, 0, 0], [1, 0, 0], [0, 1, 0],
            [0, 0, 0], [1, 0, 0], [0, 1, 0],
        ], dtype=float),
        [(0, 1, 2), (3, 4, 5)],
        corner_uvs=np.asarray([
            [0, 0], [1, 0], [0, 1],
            [0, 0], [1, 0], [0, 1],
        ], dtype=float),
    )
    target = export_glb(mesh, tmp_path / "deduplicated.glb")
    assert validate_glb(target)
    assert _glb_position_count(target) == 3


def test_export_keeps_uv_seams_when_compacting_identical_positions(tmp_path):
    import numpy as np

    mesh = Mesh(
        np.asarray([
            [0, 0, 0], [1, 0, 0], [0, 1, 0],
            [0, 0, 0], [1, 0, 0], [0, 1, 0],
        ], dtype=float),
        [(0, 1, 2), (3, 4, 5)],
        corner_uvs=np.asarray([
            [0, 0], [1, 0], [0, 1],
            [0.25, 0], [1, 0.25], [0.25, 1],
        ], dtype=float),
    )
    target = export_glb(mesh, tmp_path / "uv_seams.glb")
    assert validate_glb(target)
    assert _glb_position_count(target) == 6
