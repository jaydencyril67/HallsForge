from __future__ import annotations

import os
import runpy
from pathlib import Path

import numpy as np
import pytest

from hallsforge import mesh_storage_report, validate_glb


@pytest.fixture(scope="module")
def forge_door_asset(tmp_path_factory):
    """Build the expensive default asset once for all structural assertions."""
    repository_root = Path(__file__).resolve().parents[1]
    script_path = repository_root / "server" / "gateway" / "default_scripts" / "forge_door.py"
    output_dir = tmp_path_factory.mktemp("forge-door")
    previous_cwd = Path.cwd()
    os.chdir(output_dir)
    try:
        namespace = runpy.run_path(str(script_path))
    finally:
        os.chdir(previous_cwd)
    return namespace, output_dir / "output.glb"


def test_forge_door_default_script_generates_valid_geometry_only_glb(forge_door_asset):
    namespace, output = forge_door_asset
    assert output.is_file()
    # The detailed door must stay practical for mobile storage and GPU memory.
    assert 20 < output.stat().st_size < 24 * 1024 * 1024
    validate_glb(output)

    # Count unique mesh datablocks rather than instances, since shared meshes
    # are uploaded once and referenced by multiple scene nodes.
    unique_meshes = {
        id(node.mesh): node.mesh
        for node, _world_transform in namespace["scene"].mesh_instances()
    }
    assert sum(mesh.vertex_count for mesh in unique_meshes.values()) < 120_000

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


def test_forge_door_uses_sculpted_joinery_and_complete_mechanical_hardware(forge_door_asset):
    namespace, _output = forge_door_asset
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


def test_repeated_swept_details_share_meshes_without_merging_components(forge_door_asset):
    namespace, _output = forge_door_asset
    nodes = [node for node, _world_transform in namespace["scene"].mesh_instances()]

    # Each face retains its own named arch component, while all four identical
    # local curves reference one mesh datablock.
    arches = [node for node in nodes if node.name.endswith("upper arch moulding")]
    assert len(arches) == 4
    assert len({id(node.mesh) for node in arches}) == 1
    assert len({node.name for node in arches}) == 4

    # Matching cove profiles on the two leaves share geometry for every panel
    # side and edge, but remain separate scene nodes at their original places.
    for side in ("Front", "Rear"):
        for panel in ("upper", "lower"):
            for edge in ("left", "right", "top", "bottom"):
                suffix = f"{side} {panel} panel {edge} rounded inner cove"
                matching = [node for node in nodes if suffix in node.name]
                assert len(matching) == 2, suffix
                assert matching[0].mesh is matching[1].mesh, suffix
                assert matching[0] is not matching[1], suffix
                assert not np.array_equal(
                    matching[0].local_transform,
                    matching[1].local_transform,
                ), suffix

    # Compare real mesh-array payloads rather than counting duplicated node
    # references as separate allocations. This is CPU mesh storage accounting,
    # not a fabricated estimate of renderer-specific GPU VRAM.
    swept_nodes = [
        node for node in nodes
        if "rounded inner cove" in node.name
        or node.name.endswith("upper arch moulding")
    ]
    unique_swept_meshes = {id(node.mesh): node.mesh for node in swept_nodes}
    unique_payload = sum(
        mesh_storage_report(mesh)["numpy_payload_bytes"]
        for mesh in unique_swept_meshes.values()
    )
    duplicated_payload = sum(
        mesh_storage_report(node.mesh)["numpy_payload_bytes"]
        for node in swept_nodes
    )
    assert unique_payload < duplicated_payload

def test_forge_door_routes_wood_and_metal_materials_by_component(forge_door_asset):
    namespace, _output = forge_door_asset
    from hallsforge import Material

    wood = Material(name="test wood")
    metal = Material(name="test metal", metallic_factor=1.0)

    choose = namespace["_component_material"]
    assert choose("Left door leaf structural core", wood, metal) is wood
    assert choose("Front frame jamb", wood, metal) is wood
    assert choose("Left door leaf Front upper panel recessed sculpted field", wood, metal) is wood

    for component in (
        "Left door leaf Front handle escutcheon",
        "Left door leaf Front forged curved lever",
        "Left door leaf hinge 1 knuckle 1",
        "Left door leaf hinge 1 leaf plate countersunk screw 1",
        "Right door leaf Front flush bolt faceplate",
        "Left active leaf Front sprung latch bolt",
        "Right passive leaf meeting stile strike plate",
    ):
        assert choose(component, wood, metal) is metal, component

    assert choose("Front jamb compression seal", wood, metal) is None
    # With no texture bundle (or when the generator toggle is OFF), no
    # material is assigned and the exporter retains its neutral-clay path.
    assert choose("Left door leaf structural core", None, None) is None
    assert choose("Left door leaf Front handle escutcheon", None, None) is None

