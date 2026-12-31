# HallsForge

**A Blender-independent procedural 3D geometry engine.** HallsForge is a modular
Python toolkit for constructing, editing, converting, and exporting geometry
for real-time applications such as Godot.

> **Current milestone: Core 0.3.0 — Advanced Modelling.** The engine now includes
> practical mesh editing, loft/sweep surfaces, UV seams, and named mesh attributes.
> It is an evolving geometry engine, not yet a full desktop DCC replacement.

## Geometry and modelling systems

| System | Current working capabilities |
| --- | --- |
| Mesh data | Shared positions, polygon faces, topology, vertex/face/corner attribute domains |
| UVs | Legacy per-vertex UVs, per-corner UVs for seams, planar projection, GLB seam-safe export |
| Primitives | Cube, plane, UV sphere, cylinder, cone, torus |
| Transforms | Translation, rotation, scaling, composed affine transforms and mirrored winding correction |
| Topology | Face adjacency, triangulation, vertex welding, degenerate-face cleanup |
| Vertex editing | Move selections and set individual vertex positions |
| Edge editing | Split selected edges with interpolated vertex and corner data |
| Loop cuts | Continuous quad-strip cuts, stopping at strip boundaries |
| Face editing | Planar face inset with optional recessed depth |
| Modifiers | Face extrusion, Catmull-Clark subdivision, per-edge-width multi-segment bevel |
| Curves | Arbitrary-degree Bézier curves and Catmull-Rom interpolating splines |
| Surfaces | Parametric surfaces, plane and sphere helpers, quad tessellation |
| Loft | Connect aligned 3D profiles; optional closed lofts and end caps |
| Sweep | Sweep a 2D polygon profile along a path using parallel-transport frames |
| Metaballs | Additive Gaussian implicit fields with smooth blending |
| Volumes | Regular scalar voxel grids and marching-cubes extraction |
| Boolean | Union, difference, intersection using optional Manifold3D |
| Scene graph | Parent/child nodes, local/world transforms and mesh instances |
| Export | glTF 2.0 binary (.glb) export for meshes/scenes, corner-UV support and GLB validation |
| CI | Tests on pushes and pull requests, plus workflow dispatch |

## Modelling limits in 0.3.0

The first inset operator works on planar polygon faces. Loop cuts require a
continuous strip of quad faces. Edge splitting works on selected polygon edges.
Loft profiles must have the same number of points in consistent order.

Sweep currently accepts a closed 2D profile and an open sampled path. Its
parallel-transport frames reduce unwanted twisting on curved paths.

The bevel operator supports closed, consistently wound convex polygon meshes.
Its width can be a single value or a map of canonical edge pairs to different
widths. A segment count greater than one creates a faceted rounded profile.
Open and concave bevel inputs are rejected rather than silently producing
unreliable topology.

## Mesh attributes and UVs

Mesh data can hold named attributes on three domains:

- **Vertex:** one value per geometric vertex (for example weights or scalar fields).
- **Face:** one value per polygon (for example material or region identifiers).
- **Corner:** one value per polygon loop (for example per-face normals or seam metadata).

The legacy per-vertex UV array remains available. Per-corner UVs let one shared
geometric vertex use different texture coordinates on adjacent faces. The GLB
exporter expands vertices at export time where needed, preserving UV seams in
the glTF representation.

The current GLB exporter handles geometry and UV coordinates. Named custom
attributes are currently retained in the HallsForge mesh model and editing
operations, but are not yet serialized as custom glTF attributes. Full materials,
textures, tangent generation, animation, and rigging remain future work.

## Boolean backend

Boolean operations require closed, consistently wound positive-volume solids.
Install the optional native backend with:

    python -m pip install -e ".[booleans]"

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev]"
    # Add Boolean support:
    python -m pip install -e ".[booleans]"

## Quick start

Create a primitive and export it:

    from hallsforge import uv_sphere, export_glb

    sphere = uv_sphere(radius=1.25, segments=48, rings=24)
    export_glb(sphere, "assets/sphere.glb", name="Sphere")

Inset a face and split an edge:

    from hallsforge import Mesh, inset_faces, split_edges

    box = Mesh.cube()
    recessed_box = inset_faces(box, face_indices=1, thickness=0.1, depth=0.2)
    refined_box = split_edges(box, edges=[(0, 1)], t=0.5)

Loft between profiles:

    from hallsforge import loft, export_glb

    lower = [(-1,-1,0), (1,-1,0), (1,1,0), (-1,1,0)]
    upper = [(x,y,2) for x,y,_ in lower]
    mesh = loft([lower, upper], cap_ends=True)
    export_glb(mesh, "assets/loft.glb", name="Loft")

Sweep a profile along a path:

    from hallsforge import sweep, export_glb

    profile = [(-0.2,-0.2), (0.2,-0.2), (0.2,0.2), (-0.2,0.2)]
    path = [(0,0,0), (0,0,1), (1,0,2), (2,1,3)]
    mesh = sweep(profile, path)
    export_glb(mesh, "assets/sweep.glb", name="Sweep")

Create UV seams and add named data:

    from hallsforge import Mesh, planar_uv_map, set_attribute

    mesh = planar_uv_map(Mesh.cube(), per_face=True)
    mesh = set_attribute(mesh, "wear", [0.0] * mesh.vertex_count, domain="vertex")

## Run tests

    python -m pip install -e ".[dev,booleans]"
    python -m pytest -q

## Source layout

- mesh.py — polygon mesh, corner UVs and attribute storage
- primitives.py — procedural primitive generators
- transforms.py — affine matrix tools and mesh transforms
- topology.py — adjacency and topology cleanup
- editing.py — inset, loop cut, edge split and vertex editing
- modifiers.py — extrusion, bevel and Catmull-Clark subdivision
- attributes.py — named attribute and UV editing
- paths.py — lofts and parallel-transport sweeps
- booleans.py — solid Boolean operations
- scene.py — hierarchical scene graph
- curves.py / surfaces.py — curve and parametric surface systems
- implicit.py / volume.py — implicit fields and volumetric geometry
- conversion.py — representation conversion
- export.py — GLB export and validation

## Roadmap

1. Robust n-gon inset, boundary-aware loop editing and broader bevel topology.
2. Edge/vertex normals, tangents, split normals and richer mesh attribute interpolation.
3. UV unwrapping, island packing, seam editing and multiple UV layers.
4. More loft/sweep options, surface fitting, patch modelling and remeshing.
5. Materials, textures, cameras, lights and animation tracks.
6. Asset optimization, LOD generation and stronger Godot import validation.

## License

Apache License 2.0 — see LICENSE.
