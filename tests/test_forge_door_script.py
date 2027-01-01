from __future__ import annotations

import runpy
from pathlib import Path

import numpy as np

from hallsforge import validate_glb


def test_forge_door_default_script_generates_valid_geometry_only_glb(tmp_path, monkeypatch):
    repository_root = Path(__file__).resolve().parents[1]
    script_path = repository_root / "server" / "gateway" / "default_scripts" / "forge_door.py"
    monkeypatch.chdir(tmp_path)

    namespace = runpy.run_path(str(script_path))
    output = tmp_path / "output.glb"

    assert output.is_file()
    assert 20 < output.stat().st_size < 50 * 1024 * 1024
    validate_glb(output)

    instances = list(namespace["scene"].mesh_instances())
    assert len(instances) >= 100
    assert all(
        node.mesh.corner_uvs is not None or node.mesh.uvs is not None
        for node, _world_transform in instances
    )

    # Forge Door must remain a genuinely separate, slim double-leaf assembly.
    nodes = [node for node, _world_transform in instances]
    cores = [node for node in nodes if node.name.endswith("structural core")]
    assert {node.name for node in cores} == {
        "Left door leaf structural core",
        "Right door leaf structural core",
    }
    for node in cores:
        dimensions = np.ptp(node.mesh.vertices, axis=0)
        assert dimensions[0] < 0.70
        assert 0.050 <= dimensions[1] <= 0.065

    names = {node.name for node in nodes}
    assert "Left structural frame jamb" in names
    assert "Right structural frame jamb" in names
    assert "Structural head frame lintel" in names
    assert "Central meeting astragal" in names
    assert any("Left door leaf Front upper panel" in name for name in names)
    assert any("Right door leaf Rear lower panel" in name for name in names)


def test_forge_door_uses_sculpted_joinery_and_complete_mechanical_hardware(tmp_path, monkeypatch):
    repository_root = Path(__file__).resolve().parents[1]
    script_path = repository_root / "server" / "gateway" / "default_scripts" / "forge_door.py"
    monkeypatch.chdir(tmp_path)

    namespace = runpy.run_path(str(script_path))
    nodes = [node for node, _world_transform in namespace["scene"].mesh_instances()]
    names = {node.name for node in nodes}
    cores = [node for node in nodes if node.name.endswith("structural core")]

    assert len(cores) == 2
    assert all(node.mesh.vertex_count > 8 for node in cores)
    assert any("rounded inner cove" in name for name in names)
    assert any("hinge" in name and "countersunk screw" in name for name in names)
    assert any("continuous hinge pin" in name for name in names)
    assert any("compression seal" in name for name in names)
    assert "Right leaf top flush bolt pin" in names
    assert "Right leaf bottom flush bolt pin" in names
    assert any("sprung latch bolt" in name for name in names)
    assert "Meeting stile strike aperture reinforced ring" in names
    assert all(
        node.mesh.corner_uvs is not None or node.mesh.uvs is not None
        for node in nodes
    )
