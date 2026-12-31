# HallsForge

**A Blender-independent procedural 3D geometry and modelling engine.** HallsForge is a modular Python toolkit for constructing, editing, refining, repairing, converting, and exporting geometry for real-time applications such as Godot.

> **Current milestone: Core 0.6.0 — Geometry Processing.** This milestone adds local beveling for isolated interior edges on open/concave surfaces, rotation-aware UV packing and seam suggestions, barycentric attribute transfer, adaptive conforming refinement, and conservative topology repair.

## Geometry systems

| System | Current capabilities |
| --- | --- |
| Mesh data | Shared geometric vertices and vertex/face/corner attribute domains |
| Topology | Edge loops/rings, topology reports, face orientation repair, hole filling, duplicate and degenerate face cleanup |
| Vertex editing | Move, exact position-set, nearest-target snapping |
| Edge editing | Edge splitting, quad-strip loop cuts, boundary-loop bridging |
| Face editing | Planar n-gon inset, recessed depth and face extrusion |
| Bevels | Profiled convex-solid clipping bevel; local multi-segment bevel on isolated interior edges of open/concave planar-faced surfaces |
| Modifiers | Attribute-aware Catmull-Clark subdivision |
| UVs | Per-corner seams, LSCM connected charts, sharp-edge seam suggestions, rotated grid/shelf packing |
| Attribute transfer | Nearest-source-triangle barycentric transfer across changed topology |
| Remeshing | Uniform voxel remesh and adaptive conforming edge refinement |
| Shading | Face, vertex and split corner normals; UV-aware tangent frames |
| Curves/surfaces | Bézier and Catmull-Rom curves, parametric and bicubic Bézier patches, lofts and sweeps |
| Implicit/volume | Gaussian metaballs, scalar voxel grids and marching-cubes extraction |
| Boolean | Union, difference and intersection with optional Manifold3D |
| Scene graph | Parent/child transforms and linked shared-mesh instances |
| Export | GLB with UV seams, normals, tangents and custom vertex/face/corner streams |

## Generalized bevel coverage

The default bevel method chooses a kernel based on the source mesh:

- **Closed convex solids:** the clipping-plane bevel kernel remains available for selected edges and per-edge widths.
- **Open or concave surfaces:** the local bevel kernel supports isolated selected *interior manifold edges*, with planar adjacent polygon faces, per-edge widths and up to 32 profile segments.

The local kernel adds a bevel strip and endpoint caps, and transfers vertex, face and corner values (including UVs). It currently rejects selected boundary edges, non-manifold edges, overlapping selected-edge vertices, non-planar adjacent faces, nearly coplanar folds and widths that exceed local clearance. It is a useful generalized path, not yet a complete arbitrary-junction bevel solver. Vertex-corner patch generation for several bevelled edges meeting at one vertex remains future work.

Use bevel_edges(mesh, width, edges=[...], method="auto"). Set method="local" to explicitly request the local edge-strip kernel or method="clip" for the closed-convex clipping kernel.

## UV seam placement and packing

suggest_uv_seams(mesh, sharp_angle_degrees=45) returns boundary edges and manifold folds at or above the selected dihedral threshold. The result can be passed to unwrap_uv(mesh, seams=...).

Connected-chart unwrapping uses LSCM with per-corner chart vertices. Closed components without supplied seams get an automatic spanning-tree cut. Packing now supports rotated grid cells and a rotation-aware shelf heuristic when columns=None. Packing remains deterministic; it does not yet use a full MaxRects optimizer or material-aware texel-density constraints.

## Attribute transfer

transfer_mesh_attributes(source, target) samples the closest source triangle for every target vertex and target face loop. Continuous vertex and corner values use barycentric interpolation; categorical values choose the strongest barycentric contributor. Face-domain values inherit the nearest source face.

Both remesh_voxel and remesh_adaptive transfer attributes by default. A max_distance guard is available to reject transfers that are too far from the source surface. UV seams are sampled per target corner; when a target point lies exactly on a source seam, the nearest-triangle tie may select either side.

## Adaptive remeshing

remesh_adaptive(mesh, target_edge_length) triangulates the input and conformingly splits shared edges that exceed the requested length. A vertex budget and iteration limit prevent unbounded refinement. Optional Laplacian smoothing can preserve boundary vertices.

This version is a refinement remesher: it splits long edges but does not collapse short edges or optimize a target valence. It therefore cannot reduce polygon count, and refinement may increase it substantially. For uniform closed-solid reconstruction use remesh_voxel(mesh, pitch=...), which fills the voxel grid and extracts an isosurface.

Voxel remeshing produces new topology. Attributes are transferred back from the source surface by default, but sharp material boundaries and UV seam ties can require manual correction.

## Topology repair

orient_faces propagates winding consistency through manifold edge adjacency and can orient closed components outward. fill_boundary_loops caps simple directed boundary loops. remove_duplicate_faces, remove_degenerate_faces and merge_vertices provide conservative cleanup. repair_mesh combines these operations and returns both the repaired mesh and a topology report.

Repair rejects non-manifold edges and contradictory/non-orientable components rather than guessing. Hole filling currently requires simple directed loops; branched boundaries, intersecting shells and complex multi-loop repairs need dedicated remeshing/repair algorithms.

## GLB and mesh data

Numeric vertex, face and corner attributes are emitted as glTF custom vertex attributes using HallsForge semantics such as _HF_VERTEX_WEIGHT, _HF_FACE_MATERIAL_ID and _HF_CORNER_COLOR. Face- and corner-domain values are expanded onto the exported triangle-corner layout. Normals and UV-derived tangents are written to standard glTF NORMAL and TANGENT attributes.

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev,booleans]"

SciPy is used by the LSCM UV solver.

## Quick start

Bevel a selected crease on an open folded surface:

    result = bevel_edges(mesh, 0.08, edges=[(4, 9)], segments=4)

Refine long triangles and retain source attributes:

    refined = remesh_adaptive(mesh, target_edge_length=0.15)

Transfer data onto a new topology:

    mapped = transfer_mesh_attributes(source_mesh, remeshed_mesh)

Repair winding and fill simple boundary holes:

    repaired, report = repair_mesh(mesh, orient=True, fill_holes=True)

## Run tests

    python -m pytest -q

## License

Apache License 2.0 — see LICENSE.
