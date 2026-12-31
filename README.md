# HallsForge

**A Blender-independent procedural 3D geometry engine.** HallsForge is a modular
Python toolkit for constructing, processing, converting, and exporting geometry
for real-time applications such as Godot.

> **Current milestone: Core 0.2.0.** Primitive generation, transforms, topology
> editing, mesh modifiers, solid Boolean operations, and a hierarchical scene
> graph now extend the first geometry foundation. This remains an early engine
> core, not yet a complete replacement for a mature digital-content application.

## Geometry systems

| System | Current working capabilities |
| --- | --- |
| Mesh | Shared vertices, polygon faces, edge extraction, topology queries, concave simple n-gon triangulation, cube primitive |
| Primitives | Plane, UV sphere, cylinder, cone, torus, cube |
| Transforms | Translation, axis-angle rotation, scale, composed affine transforms, negative-scale winding correction |
| Topology | Face adjacency, triangulation, vertex welding, degenerate-face cleanup |
| Modifiers | Face extrusion, convex closed-solid edge bevel, Catmull-Clark subdivision |
| Curves | Arbitrary-degree Bézier curves and Catmull-Rom interpolating splines |
| Surfaces | Parametric surfaces, plane and sphere helpers, quad tessellation |
| Metaballs | Additive Gaussian implicit fields with smooth blending |
| Volumes | Regular scalar voxel grids and marching-cubes extraction |
| Conversion | Curve-to-tube, surface-to-mesh, volume-to-mesh, implicit-field-to-mesh |
| Boolean | Union, difference, and intersection using the optional Manifold3D backend |
| Scene graph | Parent/child nodes, local transforms, accumulated world transforms, mesh instances |
| Export | glTF 2.0 binary (.glb) export for meshes and scenes, GLB v2 validation |
| CI | Automated tests on pushes and pull requests, plus manual workflow dispatch |

## Important modelling limits in 0.2.0

The edge bevel implementation deliberately supports **closed convex polygon meshes**
and reports unsupported open or concave cases rather than silently producing bad
geometry. Catmull-Clark subdivision supports polygon meshes and manifold boundaries.
The first vertex welding operation uses coordinate tolerance cells; UV seams and
attribute-preserving topology edits need a richer corner-attribute model.

Boolean operations require closed, consistently wound positive-volume solids.
Install the optional native backend with:

    python -m pip install -e ".[booleans]"

The CI job installs this extra and runs the Boolean regression tests.

## Representation and export

HallsForge can represent curves, parametric surfaces, implicit fields, and voxel
volumes before they become polygon meshes. glTF/GLB is mesh-oriented, so these
representations are converted to polygon geometry before export. Volumes use
marching cubes in this milestone. The exporter currently handles geometry and
optional vertex UV coordinates; a full material, texture, animation, and rigging
pipeline remains future work.

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev]"
    # Add Boolean support:
    python -m pip install -e ".[booleans]"

## Quick start

Create and export a cube:

    from hallsforge import Mesh, export_glb

    box = Mesh.cube(size=(2.0, 1.0, 3.0))
    export_glb(box, "assets/box.glb", name="Box")

Create a procedural primitive:

    from hallsforge import uv_sphere, export_glb

    sphere = uv_sphere(radius=1.25, segments=48, rings=24)
    export_glb(sphere, "assets/sphere.glb", name="Sphere")

Build a scene graph and export it:

    from hallsforge import Mesh, Scene, SceneNode, translation_matrix, export_scene_glb

    scene = Scene("My Scene")
    group = SceneNode("Building", transform=translation_matrix((5, 0, 0)))
    group.add_child(SceneNode("Main Block", Mesh.cube((4, 3, 2))))
    scene.add(group)
    export_scene_glb(scene, "assets/building.glb")

Extrude a selected cube face:

    from hallsforge import Mesh, extrude_face

    raised_block = extrude_face(Mesh.cube(), face_index=1, distance=1.0)

## Run tests

    python -m pip install -e ".[dev,booleans]"
    python -m pytest -q

## Source layout

- mesh.py — polygon mesh data and triangulation
- primitives.py — procedural primitive generators
- transforms.py — affine matrix tools and mesh transforms
- topology.py — adjacency and topology editing
- modifiers.py — extrusion, bevel, and Catmull-Clark subdivision
- booleans.py — solid Boolean operations
- scene.py — hierarchical scene graph
- curves.py / surfaces.py — curve and parametric surface systems
- implicit.py / volume.py — implicit fields and volumetric geometry
- conversion.py — representation conversion
- export.py — GLB export and validation

## Roadmap

1. Corner attributes, robust UV workflows, and richer mesh editing.
2. Additional primitives, lofts, sweeps, and surface families.
3. More general bevels, remeshing, subdivision options, and geometry fusion.
4. Materials, texture workflows, and normal/tangent generation.
5. Scene instances, constraints, cameras, lights, and animation tracks.
6. Asset optimization, LOD generation, and stronger Godot import validation.

## License

Apache License 2.0 — see LICENSE.
