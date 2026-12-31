# HallsForge

**A Blender-independent procedural 3D geometry and modelling engine.** HallsForge is a modular Python toolkit for constructing, editing, refining, converting, and exporting geometry for real-time applications such as Godot.

> **Current milestone: Core 0.5.0 — Geometry Core.** This milestone adds connected-chart conformal UV unwrapping, bevel data transfer, topology diagnostics, voxel remeshing, and glTF custom vertex streams for mesh attributes, normals and tangents.

## Geometry and modelling systems

| System | Current working capabilities |
| --- | --- |
| Mesh data | Shared geometric vertices, polygon faces, vertex/face/corner attribute domains |
| Primitives | Cube, plane, UV sphere, cylinder, cone, torus |
| Transforms | Translation, rotation, scaling, composed affine transforms and mirrored winding correction |
| Topology | Face adjacency, edge loops/rings, topology reports, manifold/winding checks, welding and cleanup |
| Vertex editing | Move, position-set, nearest-target vertex snapping |
| Edge editing | Selected-edge splitting, quad-strip loop cuts, boundary-loop bridging |
| Face editing | Planar simple-polygon n-gon inset, recessed depth and face extrusion |
| Modifiers | Attribute-aware Catmull-Clark subdivision; profiled multi-segment bevel with source-data transfer |
| UVs | Per-corner seams, connected chart detection, LSCM unwrap, automatic closed-mesh cuts and island packing |
| Shading data | Face, vertex and split corner normals; UV-aware tangent frames |
| Remeshing | Uniform voxel remesh of closed solids with a voxel budget guard |
| Curves | Arbitrary-degree Bézier curves and Catmull-Rom interpolating splines |
| Surfaces | Parametric surfaces, bicubic Bézier patches, lofts and advanced sweeps |
| Implicit/volume | Gaussian metaballs, scalar voxel grids and marching-cubes extraction |
| Boolean | Union, difference and intersection using optional Manifold3D |
| Scene graph | Parent/child transforms and linked shared-mesh instances |
| Export | GLB with UV seams, standard normals/tangents, custom vertex/face/corner streams and shared scene geometry |
| CI | Full test suite on pushes and pull requests, plus workflow dispatch |

## Connected UV unwrapping

UV connectivity is represented per-corner, independently from the shared geometric vertex graph. Marking a seam therefore creates separate chart vertices without duplicating the source mesh positions.

unwrap_uv constructs each connected chart, opens closed components with a deterministic spanning-tree seam when no seam has been marked, and solves a least-squares conformal mapping (LSCM) system with the chart boundary constrained to a circle. The resulting charts are packed into the unit UV square.

A chart must be topologically disk-like with one boundary loop. Components with multiple holes or handles need additional user-defined seams. The automatic seam strategy is a deterministic starter, not an artistic seam-placement system. Island packing currently uses a regular grid and does not rotate charts to optimize texture usage.

SciPy is a direct dependency because the conformal solver uses sparse least-squares linear algebra.

## Beveling and data transfer

The bevel modifier still uses a clipping-plane construction for closed, consistently wound convex solids. It supports selected edges, per-edge widths, up to 32 segments and a profile control.

Generated bevel geometry now receives transferred vertex, face and corner values, including both legacy vertex UVs and per-corner UV seams. Transfer samples the nearest source surface triangles. This preserves usable data through typical bevels, but categorical attributes at newly created bevel surfaces inherit a nearest source value; it is not a substitute for a full general-purpose topology kernel.

Open and concave bevel inputs remain unsupported and are rejected. Generalized local beveling on arbitrary manifold and non-manifold topology remains a future geometry-core task.

## Mesh attributes and GLB export

Numeric vertex, face and corner attributes are emitted as glTF custom vertex attributes using HallsForge semantics such as _HF_VERTEX_WEIGHT, _HF_FACE_MATERIAL_ID and _HF_CORNER_COLOR. Face- and corner-domain values are expanded to the exported triangle-corner layout as needed. Custom attributes must be numeric scalar, vec2, vec3 or vec4 values.

Normals and UV-derived tangents are also written to the standard glTF NORMAL and TANGENT attributes. Tangents are generated when UV coordinates are present. Attribute names are sanitized into stable glTF semantic identifiers; names that sanitize to the same semantic should be avoided.

## Topology diagnostics

topology_report(mesh) reports boundary and non-manifold edges, shared-edge winding conflicts, face components, isolated vertices and Euler characteristic. validate_topology can enforce manifold, closed-surface and consistent-orientation requirements.

## Voxel remeshing

remesh_voxel(mesh, pitch=...) voxelizes a closed positive-volume solid, fills its interior and extracts a uniform-grid isosurface. It produces new topology and intentionally does not copy source UVs or custom attributes. A configurable voxel budget prevents accidental requests for excessively large grids.

## Scene instancing

Scene instances share the exact same Mesh object in memory while carrying independent transforms. Scene GLB export references the shared glTF geometry from multiple nodes rather than duplicating the geometry payload.

## Boolean backend

Boolean operations require closed, consistently wound positive-volume solids. Install the optional native backend with:

    python -m pip install -e ".[booleans]"

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev,booleans]"

## Quick start

Unwrap and export a connected mesh:

    from hallsforge import uv_sphere, unwrap_uv, export_glb

    sphere = unwrap_uv(uv_sphere(radius=1.25, segments=48, rings=24))
    export_glb(sphere, "assets/sphere.glb")

Add custom domains and export them:

    import numpy as np
    from hallsforge import Mesh, export_glb

    mesh = Mesh.cube()
    mesh = Mesh(mesh.vertices, mesh.faces,
        vertex_attributes={"wear": np.linspace(0, 1, mesh.vertex_count)},
        face_attributes={"material_id": np.arange(mesh.face_count)})
    export_glb(mesh, "assets/annotated_cube.glb")

Inspect and remesh a closed solid:

    from hallsforge import Mesh, topology_report, remesh_voxel

    cube = Mesh.cube()
    print(topology_report(cube))
    remeshed = remesh_voxel(cube, pitch=0.1)

## Run tests

    python -m pytest -q

## Source layout

- mesh.py — polygon mesh and attribute-domain storage
- primitives.py — procedural primitive generators
- transforms.py — affine matrix tools
- topology.py — edge paths, diagnostics, welding, cleanup and extrusion
- editing.py — inset, bridge, loop cut, edge split and vertex snapping
- modifiers.py — beveling and attribute-aware Catmull-Clark
- attributes.py / uv.py — named attributes, seams, LSCM charts and packing
- normals.py — face/vertex/corner normals and tangent generation
- remesh.py — voxel-based solid remeshing
- paths.py / surfaces.py — lofts, sweeps and parametric/Bézier surface patches
- scene.py — hierarchical scene graph and linked instances
- booleans.py / implicit.py / volume.py — Boolean, implicit and volumetric geometry
- export.py — GLB streams and validation

## Roadmap

1. Generalized open/concave beveling for broader manifold topology.
2. Seam-aware robust UV parameterization for multiply connected and high-genus surfaces.
3. Multiple UV sets, improved island packing and seam-aware attribute editing.
4. Adaptive/feature-preserving remeshing, repair and mesh optimization.
5. Full material/image-texture pipeline, richer scene assets and stronger Godot integration.

## License

Apache License 2.0 — see LICENSE.
