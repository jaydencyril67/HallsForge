# HallsForge

**A Blender-independent procedural 3D geometry and modelling engine.** HallsForge is a modular Python toolkit for constructing, editing, converting, and exporting geometry for real-time applications such as Godot.

> **Current milestone: Core 0.4.0 — Geometry & Surface Studio.** The engine now includes more topology editing, UV chart workflows, normal/tangent generation, bicubic surface patches, advanced loft/sweep controls, and linked scene instances. It is an evolving geometry engine, not yet a full desktop DCC replacement.

## Geometry and modelling systems

| System | Current working capabilities |
| --- | --- |
| Mesh data | Shared positions, polygon faces, vertex/face/corner attribute domains |
| Primitives | Cube, plane, UV sphere, cylinder, cone, torus |
| Transforms | Translation, rotation, scaling, composed affine transforms and mirrored winding correction |
| Topology | Face adjacency, edge-loop tracing, edge-ring traversal, triangulation, vertex welding, degenerate-face cleanup |
| Vertex editing | Move, position-set, nearest-target vertex snapping |
| Edge editing | Selected-edge splitting, quad-strip loop cuts, boundary-loop bridging with intermediate rings |
| Face editing | Planar simple-polygon n-gon inset, optional recessed depth, face extrusion |
| Modifiers | Catmull-Clark subdivision with attribute interpolation; profile-controlled multi-segment bevel |
| UVs | Per-corner UV seams, island discovery, per-face planar chart unwrap, regular-grid island packing |
| Shading data | Face, area-weighted vertex, split corner normals and UV-aware per-corner tangent frames |
| Curves | Arbitrary-degree Bézier curves and Catmull-Rom interpolating splines |
| Surfaces | Parametric surfaces, plane/sphere helpers, bicubic Bézier surface patches |
| Loft | Aligned profiles, closed lofts, caps and smooth Catmull-Rom profile interpolation |
| Sweep | Parallel-transport frames, independent twist and taper controls, optional end caps |
| Metaballs | Additive Gaussian implicit fields with smooth blending |
| Volumes | Regular scalar voxel grids and marching-cubes extraction |
| Boolean | Union, difference, intersection using optional Manifold3D |
| Scene graph | Parent/child transforms, shared-mesh linked instances and world-space instances |
| Export | glTF 2.0 binary (.glb), UV-seam-safe geometry, shared scene geometry and GLB validation |
| CI | Tests on pushes and pull requests, plus workflow dispatch |

## Geometry limits in 0.4.0

Inset supports planar, simple polygons, including concave n-gons. Self-intersecting, materially non-planar, or over-inset faces are rejected. Loop cuts traverse continuous quad strips. Edge-loop tracing follows the straightest continuation through adjacent quads; edge-ring traversal crosses opposite edges in quad faces. Bridge operations require two ordered boundary loops with matching vertex counts.

The current bevel kernel supports closed, consistently wound convex meshes. It supports per-edge widths, up to 32 segments and a profile control, but does not yet handle arbitrary open or concave topology. It rejects unsupported inputs rather than silently returning unreliable geometry.

## UV workflow

UV seam tags are stored as per-corner metadata, so marking seams does not duplicate geometric vertices. Island discovery follows shared edges unless a seam is marked or UV coordinates are discontinuous. The current unwrap operation creates independent planar charts per polygon, then packs them on a regular grid. This is a reliable starter unwrap, not yet an angle-based or least-squares conformal unwrap for large connected charts.

UVs remain per-corner capable and GLB export expands vertices only where a seam requires it. Named custom attributes, computed normals and tangents are available in HallsForge's mesh model; custom glTF attribute serialization and tangent export are future work.

## Normals and tangents

Normal helpers calculate winding-aware face normals, area-weighted smooth vertex normals, and per-corner normals split by angle and explicit sharp edges. Tangents are generated per corner from UV derivatives and retain separate frames across UV discontinuities. They are returned as data arrays; the current exporter does not yet serialize custom tangent streams.

## Scene instancing

Scene instances share the exact same Mesh object in memory while carrying independent transforms. Scene GLB export reuses one glTF geometry for nodes that reference the same mesh datablock.

## Boolean backend

Boolean operations require closed, consistently wound positive-volume solids. Install the optional native backend with:

    python -m pip install -e ".[booleans]"

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev]"
    # Add Boolean support:
    python -m pip install -e ".[booleans]"

## Quick start

Create, unwrap and export a surface:

    from hallsforge import uv_sphere, unwrap_uv, export_glb

    sphere = unwrap_uv(uv_sphere(radius=1.25, segments=48, rings=24))
    export_glb(sphere, "assets/sphere.glb", name="Sphere")

Bridge two mesh boundaries:

    from hallsforge import Mesh, bridge_loops

    lower = [(-1,-1,0), (1,-1,0), (1,1,0), (-1,1,0)]
    upper = [(x,y,2) for x,y,_ in lower]
    caps = Mesh(lower + upper, [(3,2,1,0), (4,5,6,7)])
    solid = bridge_loops(caps, [0,1,2,3], [4,5,6,7], segments=2)

Build a bicubic surface patch:

    import numpy as np
    from hallsforge import BezierSurfacePatch, export_glb

    controls = np.zeros((4,4,3))
    for j in range(4):
        for i in range(4):
            controls[j,i] = [i/3, j/3, 0.15*np.sin(i*np.pi/3)*np.sin(j*np.pi/3)]
    patch = BezierSurfacePatch(controls).tessellate(32, 32)
    export_glb(patch, "assets/patch.glb", name="Bezier Patch")

Build a tapered, twisting sweep:

    from hallsforge import sweep, export_glb

    profile = [(-0.2,-0.2), (0.2,-0.2), (0.2,0.2), (-0.2,0.2)]
    path = [(0,0,0), (0,0,1), (1,0,2), (2,1,3)]
    mesh = sweep(profile, path, twist=1.2, scale=[1.0, 0.8, 0.6, 0.4])
    export_glb(mesh, "assets/sweep.glb", name="Sweep")

## Run tests

    python -m pip install -e ".[dev,booleans]"
    python -m pytest -q

## Source layout

- mesh.py — polygon mesh, corner UVs and named attribute storage
- primitives.py — procedural primitive generators
- transforms.py — affine transforms and winding correction
- topology.py — adjacency, edge paths, welding and extrusion
- editing.py — inset, bridge, loop cut, edge split, vertex editing/snapping
- modifiers.py — bevel and attribute-aware Catmull-Clark subdivision
- attributes.py / uv.py — named attributes, UV seams, islands, unwrapping and packing
- normals.py — face/vertex/corner normals and tangent generation
- paths.py — loft and parallel-transport sweep surfaces
- surfaces.py — parametric and bicubic Bézier surface patches
- booleans.py — solid Boolean operations
- scene.py — hierarchical scene graph and linked mesh instances
- curves.py / implicit.py / volume.py — curves, implicit fields and volume data
- conversion.py / export.py — representation conversion and GLB export

## Roadmap

1. Generalized open/concave beveling and richer vertex/edge attribute domains.
2. Connected-chart UV unwrapping, island rotation/packing heuristics and multiple UV sets.
3. Custom glTF attribute/tangent export, materials, textures and shader-ready mesh streams.
4. More advanced surface fitting, remeshing, geometry nodes and asset optimization.
5. Cameras, lights, animation tracks and stronger Godot import validation.

## License

Apache License 2.0 — see LICENSE.
