# HallsForge

**A Blender-independent procedural 3D geometry engine.** HallsForge is a modular
Python toolkit for constructing, processing, converting, and exporting geometry
for real-time applications such as Godot.

> **Current milestone: Core 0.1.0.** Foundational systems are implemented and
> tested. This is an early engine core, not yet a complete replacement for a
> mature digital-content-creation application.

## Core 0.1.0 capabilities

| System | Working baseline |
| --- | --- |
| Mesh | Shared vertices, polygon faces, unique edge extraction, topology queries, concave simple n-gon triangulation, box primitive |
| Curves | Arbitrary-degree Bézier curves and Catmull-Rom interpolating splines |
| Surfaces | Parametric surfaces, plane and sphere helpers, quad tessellation |
| Metaballs | Additive Gaussian implicit fields with smooth blending |
| Volumes | Regular scalar voxel grids and marching-cubes extraction |
| Conversion | Curve-to-tube, surface-to-mesh, volume-to-mesh, implicit-field-to-mesh |
| Export | glTF 2.0 binary (.glb) export, GLB v2 header/chunk validation, optional vertex UVs |
| CI | Automated tests on pushes and pull requests, plus manual workflow dispatch |

## Representation and export

HallsForge can represent curves, parametric surfaces, implicit fields, and voxel
volumes before they become polygon meshes. glTF/GLB is mesh-oriented, so these
representations are converted to polygon geometry before export. Volumes use
marching cubes in this milestone. The initial exporter handles geometry and
optional vertex UV coordinates; full materials, textures, rigging, and animation
are future milestones.

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev]"

## Quick start

    from hallsforge import Mesh, export_glb

    box = Mesh.cube(size=(2.0, 1.0, 3.0))
    export_glb(box, "assets/box.glb", name="Box")

Create and export a parametric sphere:

    from hallsforge import sphere_surface, to_mesh, export_glb

    mesh = to_mesh(sphere_surface(1.25), u_segments=48, v_segments=24)
    export_glb(mesh, "assets/sphere.glb", name="Sphere")

Create blended metaballs:

    from hallsforge import Metaball, MetaballField, to_mesh, export_glb

    field = MetaballField([
        Metaball((-0.4, 0.0, 0.0), 0.8),
        Metaball(( 0.4, 0.0, 0.0), 0.8),
    ])
    mesh = to_mesh(field, bounds=(-1.8,1.8,-1.2,1.2,-1.2,1.2),
                   resolution=(64,40,40))
    export_glb(mesh, "assets/blended.glb", name="Blended Metaballs")

## Run tests

    python -m pytest -q

## Source layout

- mesh.py — polygon topology and triangulation
- curves.py — Bézier and Catmull-Rom curves
- surfaces.py — parametric surface sampling
- implicit.py — implicit fields and metaballs
- volume.py — voxel grids and isosurface extraction
- conversion.py — geometry conversion adapters
- export.py — GLB export and validation

The GitHub Actions workflow tests Python 3.11 and 3.12 for every push and
pull request.

## Roadmap

1. More primitives, topology operations, and mesh editing tools.
2. Robust curve frames, profile sweeps, and additional surface families.
3. Boolean operations, remeshing, subdivision, and geometry fusion.
4. UV tools, material definitions, and texture-coordinate workflows.
5. More volume operators and isosurface extraction methods.
6. Scene graph, transforms, instancing, optimization, and stronger Godot checks.

## License

Apache License 2.0 — see LICENSE.
