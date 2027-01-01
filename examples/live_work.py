"""Build a geometry-only coupe assembly to exercise HallsForge end-to-end.

Run from the repository root:
    python examples/live_work.py --output artifacts/hallsforge-0.20.0-live-work.glb
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from hallsforge import (
    DEFAULT_CLAY, GeometryProject, Mesh, ModifierStack, NodeGraph,
    Scene, SceneNode, compose_transform, export_scene_glb, load_project,
    polish_mesh, save_project, torus, cylinder, uv_sphere, validate_glb,
)


def _body_section(x, width, bottom=-0.34, shoulder=0.16, crown=0.28):
    profile = [
        (-width, bottom), (width, bottom),
        (0.98 * width, -0.17), (0.82 * width, shoulder),
        (0.50 * width, crown), (-0.50 * width, crown),
        (-0.82 * width, shoulder), (-0.98 * width, -0.17),
    ]
    return [[x, y, z] for y, z in profile]


def _cabin_section(x, width, base=0.18, roof=0.92):
    profile = [
        (-width, base), (width, base),
        (0.94 * width, base + 0.22),
        (0.70 * width, roof - 0.16),
        (0.38 * width, roof), (-0.38 * width, roof),
        (-0.70 * width, roof - 0.16),
        (-0.94 * width, base + 0.22),
    ]
    return [[x, y, z] for y, z in profile]


def _make_project():
    body_profiles = [
        _body_section(-2.25, 0.64, crown=0.23),
        _body_section(-1.85, 0.82, crown=0.28),
        _body_section(-1.10, 0.94, crown=0.30),
        _body_section(0.75, 0.92, crown=0.30),
        _body_section(1.75, 0.80, crown=0.26),
        _body_section(2.25, 0.64, crown=0.20),
    ]
    cabin_profiles = [
        _cabin_section(-1.22, 0.58, roof=0.48),
        _cabin_section(-0.88, 0.72, roof=0.78),
        _cabin_section(-0.32, 0.70, roof=0.98),
        _cabin_section(0.54, 0.64, roof=0.91),
        _cabin_section(1.08, 0.48, roof=0.54),
    ]
    graph = NodeGraph("HallsForge Coupe Live Work")
    base = graph.add_node(
        "geometry.loft", node_id="body_base",
        profiles=body_profiles, cap_ends=True, generate_uvs=True,
        smooth=True, samples_per_span=3,
    )
    final = graph.add_node(
        "modifier.subdivision", node_id="body_finish", iterations=1,
    )
    graph.connect(base, final, "geometry")
    graph.add_node(
        "geometry.loft", node_id="cabin_shell",
        profiles=cabin_profiles, cap_ends=True, generate_uvs=True,
        smooth=True, samples_per_span=2,
    )
    stack = ModifierStack("Body finish stack")
    stack.add("modifier.subdivision", name="Smooth body surface", iterations=1)
    return GeometryProject(
        graph, output_node="body_finish",
        modifier_stacks={"body": stack},
        metadata={
            "title": "HallsForge 0.20.0 Coupe Live Work",
            "description": "Editable procedural coupe assembly with detailed geometry and a neutral clay GLB finish.",
            "units": "metres",
            "geometry_stage": "real mesh geometry with a matte, untextured medium-dark grey vertex-colour finish embedded as `COLOR_0` data",
        },
    )


def build_live_work(output_path="artifacts/hallsforge-0.20.0-live-work.glb",
                    project_path=None):
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    project_file = Path(project_path) if project_path else output.with_suffix(".hfp")

    project = _make_project()
    body = project.evaluate()
    cabin = project.graph.evaluate("cabin_shell")
    save_project(project, project_file)
    reopened = load_project(project_file)
    reopened_body = reopened.evaluate()
    if reopened_body.vertex_count != body.vertex_count:
        raise RuntimeError("Saved project did not reproduce the body mesh.")

    scene = Scene("HallsForge 0.19 Coupe Assembly")
    scene.add(SceneNode("Body Shell", body))
    scene.add(SceneNode("Cabin Shell", cabin))

    tire = torus(major_radius=0.36, minor_radius=0.105,
                 major_segments=48, minor_segments=16)
    wheel_rotation = (np.pi / 2, 0.0, 0.0)
    wheel_positions = [
        (1.34, -0.88, -0.24), (1.34, 0.88, -0.24),
        (-1.40, -0.88, -0.24), (-1.40, 0.88, -0.24),
    ]
    first_wheel = SceneNode(
        "Wheel 01", tire,
        compose_transform(translation=wheel_positions[0], rotation=wheel_rotation),
    )
    scene.add(first_wheel)
    for index, position in enumerate(wheel_positions[1:], start=2):
        scene.add_instance(
            first_wheel, name=f"Wheel {index:02d}",
            transform=compose_transform(translation=position, rotation=wheel_rotation),
        )

    rim = torus(major_radius=0.215, minor_radius=0.035,
                major_segments=40, minor_segments=12)
    first_rim = SceneNode(
        "Rim 01", rim,
        compose_transform(translation=wheel_positions[0], rotation=wheel_rotation),
    )
    scene.add(first_rim)
    for index, position in enumerate(wheel_positions[1:], start=2):
        scene.add_instance(
            first_rim, name=f"Rim {index:02d}",
            transform=compose_transform(translation=position, rotation=wheel_rotation),
        )

    hub = cylinder(radius=0.105, height=0.055, segments=32)
    first_hub = SceneNode(
        "Hub 01", hub,
        compose_transform(translation=wheel_positions[0], rotation=wheel_rotation),
    )
    scene.add(first_hub)
    for index, position in enumerate(wheel_positions[1:], start=2):
        scene.add_instance(
            first_hub, name=f"Hub {index:02d}",
            transform=compose_transform(translation=position, rotation=wheel_rotation),
        )

    # Front/rear lamps are separate editable meshes, not painted textures.
    lamp = uv_sphere(radius=1.0, segments=24, rings=12)
    for label, x, z, sx, sy, sz in (
        ("Front Lamp", 2.12, 0.035, 0.16, 0.27, 0.075),
        ("Rear Lamp", -2.12, 0.035, 0.13, 0.24, 0.07),
    ):
        source = SceneNode(
            f"{label} L", lamp,
            compose_transform(translation=(x, -0.57, z), scale=(sx, sy, sz)),
        )
        scene.add(source)
        scene.add_instance(
            source, name=f"{label} R",
            transform=compose_transform(translation=(x, 0.57, z), scale=(sx, sy, sz)),
        )

    # Simple independent bumpers and side sills retain editable part structure.
    bumper_mesh = polish_mesh(
        Mesh.cube((0.10, 1.48, 0.13)), bevel_ratio=0.01, segments=3
    )
    bumper = SceneNode(
        "Front Bumper", bumper_mesh,
        compose_transform(translation=(2.22, 0, -0.18)),
    )
    scene.add(bumper)
    scene.add(SceneNode(
        "Rear Bumper", bumper_mesh,
        compose_transform(translation=(-2.22, 0, -0.18)),
    ))
    sill = polish_mesh(
        Mesh.cube((2.35, 0.055, 0.10)), bevel_ratio=0.006, segments=3
    )
    for side, y in (("Left", -0.91), ("Right", 0.91)):
        scene.add(SceneNode(
            f"{side} Side Sill", sill,
            compose_transform(translation=(0, y, -0.27)),
        ))

    exported = export_scene_glb(scene, output)
    validate_glb(exported)

    import trimesh
    loaded = trimesh.load(exported, force="scene")
    bounds = np.asarray(loaded.bounds, dtype=float)
    if bounds.shape != (2, 3) or not np.isfinite(bounds).all():
        raise RuntimeError("Live-work GLB has invalid bounds.")
    if len(loaded.geometry) < 5:
        raise RuntimeError("Live-work GLB is missing expected assembly geometry.")

    summary = {
        "asset": str(exported),
        "project": str(project_file),
        "scene_nodes": sum(1 for _ in scene.traverse()),
        "unique_meshes": len(loaded.geometry),
        "body_vertices": body.vertex_count,
        "body_faces": body.face_count,
        "cabin_vertices": cabin.vertex_count,
        "cabin_faces": cabin.face_count,
        "bounds": bounds.tolist(),
        "glb_valid": True,
        "project_round_trip": True,
        "material": {
            "name": DEFAULT_CLAY.name,
            "metallic_factor": DEFAULT_CLAY.metallic_factor,
            "roughness_factor": DEFAULT_CLAY.roughness_factor,
        },
    }
    summary_path = exported.with_suffix(".json")
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="artifacts/hallsforge-0.20.0-live-work.glb")
    parser.add_argument("--project", default=None)
    args = parser.parse_args()
    print(json.dumps(build_live_work(args.output, args.project), indent=2))


if __name__ == "__main__":
    main()
