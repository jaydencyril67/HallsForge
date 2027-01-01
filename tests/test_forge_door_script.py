from __future__ import annotations

import runpy
from pathlib import Path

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
