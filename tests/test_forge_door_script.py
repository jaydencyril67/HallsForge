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
