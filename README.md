# HallsForge

**HallsForge 0.20.0 — Specialised procedural asset generation and geometry realism.**

HallsForge is a Blender-independent, modular Python engine for constructing, editing, refining, repairing, evaluating, saving and exporting production-ready assets for real-time applications such as Godot. Version 0.20.0 adds reusable PBR image maps and scene-level material assignments while retaining the existing geometry systems, exact mesh sharing, UV caching, topology safeguards, LOD tools and lossless attribute handling. Materials support base colour, tangent-space normals, roughness, metallic, occlusion, packed ORM, emissive and opacity maps. Textured meshes without UVs receive a non-destructive export-time unwrap; repeated images are deduplicated in GLB output. The default mode remains neutral clay / textureless for compatibility. Textured mode is an explicit generation option, and imported originals are never automatically downscaled or lossily recompressed.

> **Product direction:** HallsForge is a script-driven 3D asset generator with an Android APK interface. The engine exposes component selection, proportional transforms, snapping, sculpt layers and multiresolution APIs. The Android client focuses on generation, persistent asset management, 3D preview and export rather than direct touch-based mesh editing. Each successful generation is saved automatically to the device's private HallsForge asset library with its GLB, original Python source and creation metadata. The My Assets sidebar provides search, reopen-in-viewer, re-download, source restoration, rename and confirmed deletion. Saved assets remain available after app restarts and are stored separately from the temporary preview cache; they are local to that device rather than cloud-synced.

## Engine capabilities

### Exact mesh sharing without detail loss

Built-in asset assemblies enable exact mesh pooling. Repeated treads, rails, mouldings, fasteners and other identical components can share one finished mesh datablock while retaining separate scene nodes and transforms. Their deterministic UV unwrap is cached by the complete source mesh data, so repeated parts do not need to repeat the unwrap work.

Custom scenes keep the original independent-mesh behavior by default. Opt in with `Scene(..., share_identical_meshes=True)`; call `scene.make_mesh_unique(node)` before editing one pooled component independently.

GLB export also matches final exported geometry across separate nodes. Reuse is allowed only when positions, indices, UVs, normals, tangents, vertex colours, and requested custom streams are byte-identical. World-placement-dependent clay shading is evaluated first, so different orientation or contact shading remains separate. This does not weld vertices, flatten components, quantise geometry, remove bevels, reduce subdivision, or discard attributes. Repeated references reduce duplicate mesh payloads; actual runtime GPU allocation still depends on the consuming renderer and importer.

### 0.20.0 quality-preserving optimization, asset generation and clay presentation

| System | Capabilities |
| --- | --- |
| Core pipeline performance | Convex polygon fan triangulation, vectorized unique-edge extraction, area-weighted normal accumulation, single-pass smoothing-fan construction, vectorized adaptive edge refinement and Laplacian smoothing, vectorized UV-seam-aware tangent accumulation, quality-guarded LOD chain generation and exact NumPy mesh-payload accounting |
| Surface transfer | Exact closest-triangle queries use a conservative centroid spatial index; the index is reused for vertex, face, corner, UV and bevel-data transfer |
| Geometry polishing | Scale-aware, multi-segment bevels on sharp two-face manifold creases; boundary and non-manifold edges are preserved; smooth curved regions remain untouched |
| Geometry-only GLB | Exact attribute-aware vertex reuse compacts identical export records while preserving UV seams, split normals, tangents and custom data; UV-mapped components, no embedded image textures or PBR map payloads |
| Default finish | Multi-value medium-dark-to-light grey `COLOR_0` shading from corner normals, bevel/ridge response, concave-cavity emphasis and component contact occlusion; no GLB material, texture image, sampler or PBR map payload is emitted |
| Physical surface detail | Deterministic, masked multi-octave relief displaces actual mesh vertices; optional adaptive refinement controls detail density |
| Specialised asset builders | Doors, windows, staircases, tables and spur gears are constructed as editable scene components |
| Clay studio preview | Built-in neutral environment, neutral tone mapping, controlled exposure, soft shadows and automatic camera framing |

Polish geometry and export a finished neutral-clay asset:

    from hallsforge import Mesh, polish_mesh, export_glb

    raw = Mesh.cube(size=(2.0, 1.0, 1.0))
    finished = polish_mesh(raw, bevel_ratio=0.012, segments=3)
    export_glb(finished, "finished_asset.glb")


### Reusable PBR texture library and materials

The Android Texture Library imports JPG, PNG and WebP once and keeps each original image in app-private storage. Maps are grouped by material name (for example, `Oak Wood`) and assigned a PBR role. Generation in Textured mode transfers only enabled maps as a short-lived, checksum-verified bundle; the worker remains network-isolated after staging. The Python API reads that bundle through `TextureLibrary.from_environment()`.

```python
from hallsforge import (
    Scene, SceneNode, TextureLibrary, build_asset, export_scene_glb,
)

textures = TextureLibrary.from_environment()
oak = textures.material("Oak Wood")

door = build_asset("door", panel_rows=2, panel_columns=1)
for node in door.traverse():
    if node.mesh is not None:
        node.material = oak

export_scene_glb(door, "textured-door.glb")
```

For a single mesh, pass the material explicitly:

```python
from hallsforge import TextureLibrary, build_asset, export_glb

textures = TextureLibrary.from_environment()
oak = textures.material("Oak Wood")
door = build_asset("door")
export_glb(door, "textured-door.glb", material=oak)
```

A `Material` can be reused on many scene nodes. `SceneNode(..., material=oak)` stores the assignment on the component, and scene instances retain it. Native HFP projects can persist a named `materials` catalogue and `material_assignments` so that the material definitions and external texture references survive a save/reopen cycle.

**Map conventions and safe optimisation**

- Base-colour and emissive maps use glTF sRGB semantics. Normal, roughness, metallic, occlusion, opacity and height are data maps and are interpreted as linear values.
- Normal maps use the OpenGL +Y tangent-space convention exclusively; no DirectX conversion or alternate normal convention is supported.
- Separate AO, roughness and metallic maps are packed into one ORM image using R=AO, G=roughness and B=metallic. Existing prepacked ORM maps are accepted too.
- Opacity is merged into base-colour alpha; alpha mode can be OPAQUE, MASK or BLEND.
- Identical embedded image payloads are deduplicated. Material and decoded image objects are cached during scene export.
- Imported resolution is preserved by default. There is no automatic destructive downscale or quality-reducing compression. The target engine/importer owns GPU texture compression and mipmap generation; Godot can choose platform-appropriate GPU formats when importing the GLB.
- A height/displacement map can be converted to a tangent-space normal map for portable glTF shading. It does not pretend to be true geometric displacement; the original height image remains in the texture library for later workflows.
- TEXTURELESS mode retains the existing geometry-only neutral-clay output, even if a script has attached materials. TEXTURED mode embeds material maps when the script assigns them.

The GLB format carries material references and image payloads; GPU VRAM is allocated by the consuming renderer. HallsForge reports source image dimensions and export payload sizes, not fictitious GPU allocation measurements.

### Specialised asset generators

The 0.20.0 asset library builds component-based scenes. Every component remains a separately addressable scene node with real geometry; identical component shapes reuse one UV-mapped mesh datablock.

    from hallsforge import build_asset, export_scene_glb

    door = build_asset("door", panel_rows=2, panel_columns=1)
    export_scene_glb(door, "door.glb")

    window = build_asset("window", vertical_mullions=2, horizontal_mullions=1)
    export_scene_glb(window, "window.glb")

    stairs = build_asset("staircase", step_count=12, include_rails=True)
    export_scene_glb(stairs, "stairs.glb")

    table = build_asset("table", width=1.6, depth=0.9)
    export_scene_glb(table, "table.glb")

    gear = build_asset("gear", teeth=24, root_radius=0.3)
    export_scene_glb(gear, "gear.glb")

Use asset_generator_names() to discover the built-in recipes. The gear generator is a geometry-first spur-gear block-out, not a manufacturing-grade involute gear solver. Builders are starting systems for extending asset-specific construction, not a claim that every product category has a finished one-click generator.

### Quality-preserving optimization

Default geometry-only GLB exports use the core glTF normalized `UNSIGNED_BYTE` format for `COLOR_0`, reducing colour storage from 16 bytes to 4 bytes per exported vertex. Since a map-free clay asset has no normal-map material, derived tangent frames are skipped by default; pass `include_tangents=True` when a downstream material workflow needs them. Explicit PBR-material exports keep tangents enabled by default. This does not weld vertices by position alone, quantise positions, alter topology, simplify the source mesh or discard UV seams and custom attributes.

`build_lod_chain` composes the existing quadric-error simplifier into progressively lighter mesh levels. It retains boundary and sharp-feature guards by default, checks manifold topology and winding after each reduction, never edits the source mesh, and omits levels that cannot be reduced safely. `mesh_storage_report` reports exact NumPy array payload bytes by mesh domain; it deliberately does not mislabel CPU array sizes or GLB metadata as measured GPU VRAM.

    from hallsforge import build_lod_chain, mesh_storage_report

    levels = build_lod_chain(
        finished, ratios=(0.5, 0.25, 0.125),
        preserve_boundary=True, preserve_sharp=True,
    )
    storage = mesh_storage_report(finished)

HallsForge's default GLB remains geometry-only and map-free. Texture resolution, image compression and mipmap generation are therefore not run against nonexistent texture payloads; those belong to a future explicit texture pipeline. Actual GPU allocation must be measured inside the consuming renderer/device, not inferred from GLB metadata or Python memory counters.

### Geometry-based surface realism

surface_relief adds deterministic, multi-octave displacement directly to vertex positions. It supports masks, boundary protection, seeds and optional adaptive refinement. It creates no bump maps, normal maps or texture images.

    from hallsforge import Mesh, surface_relief, unwrap_uv, export_glb

    source = unwrap_uv(Mesh.cube(size=(1.0, 1.0, 1.0)))
    detailed = surface_relief(
        source,
        amplitude=0.0015,
        wavelength=0.035,
        octaves=4,
        seed=17,
        target_edge_length=0.012,
    )
    export_glb(detailed, "micro-relief-clay.glb")

The displacement is physical geometry and therefore increases vertex count only when refinement is requested. Use small amplitudes and an explicit edge-length/vertex budget on mobile-bound assets.

Add machined channels and local impact dents as further geometry operations:

    from hallsforge import Mesh, surface_grooves, surface_dents

    machined = surface_grooves(
        Mesh.cube(size=(1.0, 1.0, 0.2)),
        spacing=0.04,
        width=0.004,
        depth=0.001,
        direction=(1.0, 0.0, 0.0),
    )
    marked = surface_dents(
        machined,
        centers=[(0.2, 0.0, 0.1), (-0.25, 0.15, 0.1)],
        radii=[0.035, 0.02],
        depths=[0.004, 0.002],
    )

Grooves and dents are also available as modifier.surface_grooves and modifier.surface_dents graph nodes. They preserve UV data, support masks and boundary protection, and can optionally run after adaptive refinement.

### Neutral-clay studio presentation

CLAY_STUDIO supplies map-free preview settings and camera_for_bounds() computes a camera target and orbit distance for an asset. The Android preview uses a built-in neutral environment, ACES tone mapping, controlled exposure and soft contact shadows. These are presentation settings only: no camera, light rig, HDR image or texture payload is inserted into the gameplay GLB.

This provides a high-fidelity studio clay view of shape and surface detail. It is not a claim of full material photorealism without the texture maps and game-side materials that the consuming project supplies.

### Modelling systems

| System | Capabilities |
| --- | --- |
| Feature-aware subdivision | Explicit weighted edge creases, automatic crease detection by dihedral angle, boundary preservation and multi-level crease propagation |
| Sculpting | Draw, inflate, grab, smooth, flatten, pinch, blob, clay, layer, crease and scrape brushes, with vectorized local dynamic-topology edge discovery, vertex masks, boundary protection and optional voxel remeshing per stroke |
| Retopology projection | Project a hand-authored target mesh onto a reference surface using closest-triangle projection and a maximum-distance guard |
| Retopology relaxation | Tangential vertex-spacing relaxation with reprojection, boundary locking and face-flip rejection |
| Automatic quad remeshing | Surface-nets voxel remeshing that generates a new all-quad surface from a closed solid |
| Dynamic-topology sculpting | Local triangle refinement around a brush, with optional closed-solid voxel remeshing after a stroke |
| Mesh simplification | Area-weighted quadric-error collapse with topology, winding, boundary, feature and normal guards |
| Procedural integration | `modifier.sculpt`, `geometry.retopo_project` and `geometry.retopo_relax` are available in node graphs |

Feature-aware subdivision:

    from hallsforge import Mesh, subdivide_catmull_clark

    finished = subdivide_catmull_clark(
        Mesh.cube(),
        iterations=2,
        crease_edges={(0, 1): 1.0},
        sharp_angle_degrees=35.0,
    )

Sculpting:

    from hallsforge import sculpt_brush, uv_sphere

    sculpted = sculpt_brush(
        uv_sphere(),
        center=(0.0, 0.0, 0.5),
        radius=0.75,
        brush="inflate",
        strength=0.04,
    )

Retopology:

    from hallsforge import Mesh, project_to_surface, retopo_relax

    target = Mesh.cube()
    reference = Mesh.cube(size=1.1)
    fitted = project_to_surface(target, reference, max_distance=1.0)
    relaxed = retopo_relax(fitted, reference, iterations=3)

Retopology projection and relaxation preserve the target mesh's connectivity. They support manual retopology workflows; they are not an automatic quad-remesher. Sculpt brushes deform existing vertices and do not add detail geometry by themselves.

### Procedural authoring and evaluation

| System | Capabilities |
| --- | --- |
| Procedural graph | Typed operation sockets, explicit node links, dependency ordering, cycle detection, validation and custom operation registry |
| Evaluation | Deterministic content fingerprints, reusable cached results, defensive copies and bounded cache |
| Modifier stacks | Ordered, enabled/disabled, movable and reusable mesh operations |
| Built-in graph operations | Mesh primitives, lofts, booleans, inset, bevel, subdivision, transforms, adaptive and voxel remeshing |
| Native projects | Editable `.hfp` JSON projects with graph links, parameters, NumPy arrays, mesh source data and modifier stacks |
| Production workflow | Reproducible neutral-clay asset generation, GLB export validation and editable project round-trip |

Create and evaluate a procedural graph:

    from hallsforge import NodeGraph

    graph = NodeGraph("Rounded block")
    source = graph.add_node("primitive.cube", size=(2, 1, 1))
    finish = graph.add_node(
        "modifier.bevel", width=0.08, segments=4,
        edges=[(0, 1), (4, 5)],
    )
    graph.connect(source, finish, "geometry")
    result = graph.evaluate(finish)

Evaluate a modifier stack:

    from hallsforge import Mesh, ModifierStack

    stack = ModifierStack("Product finish")
    stack.add("modifier.bevel", width=0.05, segments=3)
    stack.add("modifier.subdivision", iterations=1)
    finished = stack.evaluate(Mesh.cube())

Save an editable procedural graph:

    from hallsforge import GeometryProject, NodeGraph, save_project

    graph = NodeGraph("My asset")
    output = graph.add_node("primitive.uv_sphere", radius=1.0)
    project = GeometryProject(graph, output_node=output)
    save_project(project, "my_asset.hfp")

Automatic quad remeshing:

    from hallsforge import Mesh, remesh_quads

    quad_mesh = remesh_quads(Mesh.cube(), pitch=0.12)

The quad remesher builds a surface-net dual mesh from a filled voxel field. It requires a closed, consistently oriented solid; use a smaller pitch for more detail. Ambiguous or non-manifold voxel configurations are rejected rather than exported as broken geometry.

Dynamic-topology sculpting:

    from hallsforge import sculpt_brush, uv_sphere

    detailed = sculpt_brush(
        uv_sphere(), center=(0.0, 0.0, 0.5), radius=0.7,
        brush="draw", strength=0.05, dynamic_topology=True,
        detail_size=0.08, max_subdivisions=3,
    )

Dynamic topology is opt-in. It refines long triangles near the active brush region before applying the stroke, transfers existing mesh domains and interpolates an external vertex mask. Detail and vertex budgets are explicit to prevent runaway mesh growth.

Mesh simplification uses the quadric-error metric by default, evaluates an optimal candidate position for each edge and retains the previous shortest-edge strategy through `method="shortest"`. Topology and face-normal guards still decide whether each proposed collapse is legal.

Supported built-in operations are listed in `hallsforge.OPERATIONS.names()`. Python extensions can register additional namespaced operations with `register_operation`.

### Geometry foundation

| System | Capabilities |
| --- | --- |
| Mesh data | Shared geometric vertices and vertex, face and corner attribute domains |
| Topology | Edge loops/rings, topology reports, face orientation repair, hole filling, duplicate and degenerate face cleanup |
| Component selection | Validated vertex, edge and face selection with derived adjacent components |
| Vertex editing | Move, exact position-set and nearest-target snapping |
| Transform workflow | Translation/rotation/scale gizmo descriptors, proportional falloff and grid/vertex snapping |
| Edge editing | Edge splitting, quad-strip loop cuts and boundary-loop bridging |
| Face editing | Planar n-gon inset, recessed depth and face extrusion |
| Bevels | Profiled convex-solid clipping bevel; local multi-segment bevels on connected edges of non-planar open/concave surfaces; one-sided open-boundary bevels |
| Subdivision | Attribute-aware Catmull-Clark subdivision with weighted feature creases |
| UVs | Per-corner seams, LSCM connected charts, sharp-edge seam suggestions and rotated grid/shelf packing |
| Attribute transfer | Nearest-source-triangle barycentric transfer across changed topology |
| Remeshing | Uniform voxel remesh and adaptive conforming edge refinement |
| Shading data | Face, vertex and split corner normals; UV-aware tangent frames |
| Surface finish | Scale-aware crease detection and multi-segment topology-aware edge polishing |
| Export finish | Geometry-only GLB with lossless attribute-aware vertex compaction, medium-dark grey `COLOR_0` vertex colours, UVs, normals and tangents; no default material or map payload |
| Curves and surfaces | Bézier and Catmull-Rom curves, parametric and bicubic Bézier patches, lofts and sweeps |
| Implicit and volume | Gaussian metaballs, scalar voxel grids and marching-cubes extraction |
| Boolean | Union, difference and intersection with optional Manifold3D |
| Scene graph | Parent/child transforms and linked shared-mesh instances |
| Export | GLB with UV seams, normals, tangents and custom vertex/face/corner streams |

## Beveling

The bevel system selects a kernel based on the source mesh:

- **Closed convex solids:** clipping-plane beveling for selected edges and per-edge widths.
- **Open or concave surfaces:** local beveling uses edge-local tangent frames, supports connected edge junctions on non-planar polygon faces, and supports one-sided boundary bevels with a configurable normal depth.

The local kernel transfers vertex, face and corner values, including UVs. Boundary bevel depth defaults to the bevel width; set boundary_depth=0 for a flat inset band. Isolated boundary edges are supported, but connected boundary-edge corner junctions are rejected until a dedicated boundary-corner patch is available. Edges with more than two incident faces are rejected because their branching face fans do not define a unique bevel pairing. Mixed boundary/interior junctions at the same source vertex and ambiguous local tangent frames are also rejected instead of generating non-manifold geometry.

## UVs and attributes

`suggest_uv_seams(mesh, sharp_angle_degrees=45)` returns boundary edges and manifold folds at or above the selected dihedral threshold. `unwrap_uv(mesh, seams=...)` uses connected-chart LSCM unwrapping and rotation-aware MaxRects packing while preserving chart aspect ratios and reserving a gutter around each island. `uv_quality_report(mesh, check_overlaps=True)` measures triangle stretch, UV coverage, flipped/degenerate triangles and overlapping UV triangles. `validate_uv(mesh, check_overlaps=True, require_unit_square=True)` applies explicit atlas checks; overlap testing stays opt-in because stacked UVs are valid in many workflows.

`transfer_mesh_attributes(source, target)` samples the closest source triangle for every target vertex and target face loop. Continuous values are interpolated; categorical values use the strongest barycentric contributor. UV seam ties can still require manual correction.

## Remeshing and topology repair

`remesh_adaptive` performs conforming refinement by splitting long shared edges. It does not collapse short edges or optimize target valence, so it cannot reduce polygon count. `remesh_voxel` reconstructs a triangle surface from a voxel field. `remesh_quads` uses a surface-nets dual construction to generate a new all-quad topology from a closed solid and can transfer source attributes.

`repair_mesh` combines conservative duplicate/degenerate cleanup, orientation repair and simple boundary-loop filling. It rejects non-manifold or contradictory topology rather than guessing. Complex intersecting shells and branched boundary repairs are not supported.

### Component editing, transform gizmos and snapping

`select_vertices`, `select_edges` and `select_faces` create validated selections. Their derived indices can be passed to existing extrusion, inset, loop-cut, bridge and other editing operations. `transform_selection` supports translation, Euler rotation and scale about a pivot, with smooth, linear or constant proportional influence. `transform_gizmo` returns pivot, bounds, axis and handle descriptors for a viewport adapter. `snap_selection` supports grid and nearest-vertex snapping.

These are engine APIs and viewport-adapter primitives. The Android client does not yet include interactive touch-based component picking or draggable transform handles.

### Sculpt layers and multiresolution

`SculptLayerStack` stores additive, opacity-controlled, hideable displacement layers on a fixed topology. Its vertex mask uses 0 for editable and 1 for protected vertices, and supports set, invert and clear operations; strokes automatically use the stack mask unless an explicit brush mask is supplied. `MultiresolutionMesh` manages bounded Catmull-Clark levels and allows sculpt strokes at a chosen level. Optional per-stroke voxel remeshing requires a closed, consistently oriented positive-volume solid and is controlled by `remesh_pitch` and `remesh_max_voxels`.

## Scope and limitations

HallsForge 0.20.0 is a growing geometry engine, not a claim of complete Blender parity. It does not include full Blender Geometry Nodes or dynamic-topology parity, arbitrary branching non-manifold beveling, a native Android mesh-editing viewport, or a full animation/rigging system. The Android library imports and organises image maps, and the Python engine exports standard glTF metallic-roughness PBR materials. HallsForge does not include a full texture-painting or procedural image-authoring application; target-specific GPU compression and runtime mipmap allocation remain the responsibility of the consuming game engine. Neutral grey is stored in `COLOR_0` vertex data rather than an exported PBR material. Beveling supports closed convex edges, supported manifold folds and isolated open-boundary edges; ambiguous mixed junctions and branching non-manifold edge fans are rejected rather than producing invalid topology.

GLB is the exchange target for Godot. The editable `.hfp` project preserves the procedural graph and its parameters so modelling work can be reopened and evaluated again.

The default clay export is geometry-aware rather than a flat constant tint. A balanced studio key/fill/rim model shades face orientation and smooth curves; bevels and convex ridges receive restrained highlights; concave folds and close component junctions receive darker cavity/contact values. Contact falloff is component-scale-aware so small hardware beside a large assembly does not inherit the whole assembly's broad occlusion radius. These are per-corner standard glTF vertex colours derived from the mesh and assembled scene. They do not create or embed textures, normal maps, roughness maps, metallic maps, lights or a PBR material.

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev,booleans]"

SciPy is used by the LSCM UV solver. Manifold3D is optional and provides Boolean operations.

## Run tests and build the live-work asset

The 0.20.0 test suite also checks indexed surface sampling against exhaustive closest-triangle projection, cache LRU eviction and defensive ownership. Existing coverage continues to exercise asset builders, UVs, geometry-only GLB output, physical relief, normals, polygon triangulation, remeshing, sculpt refinement and bevel topology.

    python -m pytest -q
    python examples/live_work.py --output artifacts/hallsforge-0.20.0-live-work.glb
    python benchmarks/geometry_benchmarks.py --output artifacts/hallsforge-0.20.0-benchmarks.json

The automated checks run the Python suite, measure bevel/subdivision/voxel-remesh/GLB-export timing and memory at increasing mesh sizes, build the neutral-clay live-work GLB and editable `.hfp` project, and upload benchmark results. They also assemble and verify an Android debug APK.

## Dynamic script library

The Android app includes a private **Creator Studio** for two administrator identities. Administrators can create drafts, edit or delete scripts, publish approved scripts to the live catalogue, and test scripts through the isolated generation workflow before inspecting the resulting GLB in the built-in 3D viewer. Published generation scripts are retrieved dynamically, so catalogue updates do not require an APK update. The library stores script metadata and source separately from the Android client; administrative credentials and database connection details remain server-side and are not documented or embedded in the APK.

## Android generator app

The `android/` project is the native HallsForge generator interface: paste a Python script, tap Generate, follow generation progress, inspect the returned GLB in the interactive 3D preview, then export it to Downloads. The preview uses Google's `<model-viewer>` 4.4.0 renderer inside the native Android app's WebView; it is not a separate web application.

## License

Apache License 2.0 — see LICENSE.
