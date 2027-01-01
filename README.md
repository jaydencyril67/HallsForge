# HallsForge

**HallsForge 0.14.0 — Specialised procedural asset generation and geometry realism.**

HallsForge is a Blender-independent, modular Python engine for constructing, editing, refining, repairing, evaluating, saving and exporting production-ready assets for real-time applications such as Godot. Version 0.14.0 improves the existing geometry pipeline with vectorized UV-aware tangent generation, seam-preserving tangent accumulation, stable fallback frames for degenerate UV triangles, and repeatable benchmarks for UV unwrap, corner normals and tangent generation. It preserves the existing generators, APIs, UV workflow, texture-free GLB export and clay-preview direction; no new feature categories are introduced. HallsForge exports grey, untextured geometry with UV coordinates and standard vertex colours; default GLBs contain no material, texture or image payload. Image maps and final game materials remain under the consuming project's control.

> **Product direction:** HallsForge is a script-driven 3D asset generator with an Android APK interface. The engine exposes component selection, proportional transforms, snapping, sculpt layers and multiresolution APIs. The Android client currently focuses on generation, preview and export rather than direct touch-based mesh editing.

## Engine capabilities

### 0.14.0 asset generation, surface realism and clay presentation

| System | Capabilities |
| --- | --- |
| Core pipeline performance | Convex polygon fan triangulation, vectorized unique-edge extraction, area-weighted normal accumulation, single-pass smoothing-fan construction, vectorized adaptive edge refinement and Laplacian smoothing, vectorized UV-seam-aware tangent accumulation |
| Geometry polishing | Scale-aware, multi-segment bevels on sharp two-face manifold creases; boundary and non-manifold edges are preserved; smooth curved regions remain untouched |
| Geometry-only GLB | UV-mapped mesh components with normals and tangents; no embedded image textures or PBR map payloads |
| Default finish | Multi-value medium-dark-to-light grey `COLOR_0` shading from corner normals, bevel/ridge response, concave-cavity emphasis and component contact occlusion; no GLB material, texture image, sampler or PBR map payload is emitted |
| Physical surface detail | Deterministic, masked multi-octave relief displaces actual mesh vertices; optional adaptive refinement controls detail density |
| Specialised asset builders | Doors, windows, staircases, tables and spur gears are constructed as editable scene components |
| Clay studio preview | Built-in neutral environment, neutral tone mapping, controlled exposure, soft shadows and automatic camera framing |

Polish geometry and export a finished neutral-clay asset:

    from hallsforge import Mesh, polish_mesh, export_glb

    raw = Mesh.cube(size=(2.0, 1.0, 1.0))
    finished = polish_mesh(raw, bevel_ratio=0.012, segments=3)
    export_glb(finished, "finished_asset.glb")


### Specialised asset generators

The 0.14.0 asset library builds component-based scenes. Every component is a real mesh, receives its own UV unwrap, and remains separately addressable in the scene graph.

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
| Sculpting | Draw, inflate, grab, smooth, flatten, pinch, blob, clay, layer, crease and scrape brushes, with vertex masks, boundary protection and optional voxel remeshing per stroke |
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
| Export finish | Geometry-only GLB with medium-dark grey `COLOR_0` vertex colours, UVs, normals and tangents; no default material or map payload |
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

`suggest_uv_seams(mesh, sharp_angle_degrees=45)` returns boundary edges and manifold folds at or above the selected dihedral threshold. `unwrap_uv(mesh, seams=...)` supports connected-chart LSCM unwrapping and deterministic island packing.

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

HallsForge 0.14.0 is a growing geometry engine, not a claim of complete Blender parity. It does not include full Blender Geometry Nodes or dynamic-topology parity, arbitrary non-manifold beveling, a native Android mesh-editing viewport, or a full animation/rigging system. Image texture authoring, PBR map generation and final game-material assignment remain outside the HallsForge export pipeline. The GLB carries UV coordinates so the consuming game can assign its own maps. Neutral grey is stored in `COLOR_0` vertex data rather than an exported PBR material. Polishing is deliberately conservative and does not bevel open boundary or non-manifold edges.

GLB is the exchange target for Godot. The editable `.hfp` project preserves the procedural graph and its parameters so modelling work can be reopened and evaluated again.

The default clay export is now geometry-aware rather than a flat constant tint. A fixed studio key/fill model shades face orientation and smooth curves; bevels and convex ridges receive restrained highlights; concave folds and close component junctions receive darker cavity/contact values. These are per-corner standard glTF vertex colours derived from the mesh and assembled scene. They do not create or embed textures, normal maps, roughness maps, metallic maps, lights or a PBR material.

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev,booleans]"

SciPy is used by the LSCM UV solver. Manifold3D is optional and provides Boolean operations.

## Run tests and build the live-work asset

The 0.14.0 test suite covers the existing asset builders, per-component UVs, geometry-only GLB output, seeded physical relief, smoothing-fan normals, polygon triangulation and remeshing. The upgrade adds faster paths inside existing operations rather than new generator categories.

    python -m pytest -q
    python examples/live_work.py --output artifacts/hallsforge-0.14.0-live-work.glb
    python benchmarks/geometry_benchmarks.py --output artifacts/hallsforge-0.14.0-benchmarks.json

The CI workflow runs the Python suite, measures bevel/subdivision/voxel-remesh/GLB-export timing and memory at increasing mesh sizes, builds the neutral-clay live-work GLB and editable `.hfp` project, and uploads benchmark results. Ordinary pushes and pull requests also assemble and verify an Android debug APK.

## Signed Android releases

Run **HallsForge Android Release APK** from the repository's GitHub Actions tab and enable `publish_release`. The workflow calculates the next published Android app semantic version automatically, increments Android's `versionCode`, builds a signed release APK, validates the APK signature/package/version, uploads the APK and SHA-256 checksum, and publishes a GitHub Release.

The release workflow uses these GitHub Actions repository secrets:

- `ANDROID_RELEASE_KEYSTORE_BASE64` — Base64-encoded permanent Android release keystore.
- `ANDROID_RELEASE_KEYSTORE_PASSWORD` — keystore password.
- `ANDROID_RELEASE_KEY_ALIAS` — private signing-key alias.
- `ANDROID_RELEASE_KEY_PASSWORD` — optional; defaults to the keystore password.

Add the secrets under **HallsForge → Settings → Secrets and variables → Actions**. A secret stored only in another repository is not automatically available to HallsForge. Use the same permanent signing keystore for every release so Android recognizes each APK as an update to the installed app. Never commit the keystore or passwords to the repository.

The signed publishing workflow is the APK release workflow and is manual-dispatch only, so ordinary pushes and pull requests do not publish releases.

## Live Supabase Asset Library

The Android app includes a private **Creator Studio** for two administrator identities. Administrators can create drafts, edit or delete scripts, publish approved scripts to the live catalogue, and test scripts through the isolated generation workflow before inspecting the resulting GLB in the built-in 3D viewer. Configure `HALLSFORGE_ADMIN_1_TOKEN` and `HALLSFORGE_ADMIN_2_TOKEN` (plus optional display-name variables) on Render. The Android app reads published generation scripts dynamically through the HallsForge gateway. The gateway connects directly to Supabase PostgreSQL using one server-side Render variable, `DATABASE_URL`; no Supabase API key is placed in the APK.

Run [`supabase/hallsforge_library.sql`](supabase/hallsforge_library.sql) once in Supabase SQL Editor. In Render, set `DATABASE_URL` to the PostgreSQL connection string from Supabase → Connect → Connection string. Keep it private. If Render cannot reach the direct database host, use the Supabase pooler connection string. Set both `HALLSFORGE_ADMIN_1_TOKEN` and `HALLSFORGE_ADMIN_2_TOKEN` for protected management endpoints.

The Android app fetches published catalogue metadata from `GET /v1/library/scripts` and the selected source from `GET /v1/library/scripts/{slug}`. Only published scripts matching engine version `0.14.0` appear. Manage rows through Supabase Table Editor; script edits do not require an APK update.


## Android generator app and HallsForge gateway

The `android/` project is the native HallsForge generator interface: paste a Python script, tap Generate, watch GitHub Actions step progress and the live shimmer, inspect the returned GLB in the interactive 3D preview, then export it to Downloads. The preview uses Google's `<model-viewer>` 4.4.0 renderer inside the native Android app's WebView; it is not a separate web application.

The APK calls the HallsForge gateway. The gateway holds the private GitHub Actions credential server-side, dispatches [`.github/workflows/generate-asset.yml`](.github/workflows/generate-asset.yml), polls generation and streams the GLB back. The APK never receives or stores a GitHub token.

### Deploy the generation gateway

Create a **Web Service** directly in the Render Dashboard; this repository intentionally has no Render Blueprint or `render.yaml` file. Connect `jaydencyril67/HallsForge` and select the `main` branch. Configure the service as follows:

| Render setting | Value |
| --- | --- |
| Name | `hallsforge-gateway` |
| Language/runtime | Docker |
| Dockerfile path | `server/gateway/Dockerfile` |
| Docker build context | `.` (repository root) |
| Health check path | `/health` |
| Instance type | Free |
| Region | Frankfurt (or the closest available region) |

Add these environment variables manually in Render:

- `HALLSFORGE_GITHUB_TOKEN`: required private fine-grained GitHub token, restricted to this repository with **Actions: Read and write** permission.
- `HALLSFORGE_REPOSITORY`: `jaydencyril67/HallsForge`.
- `HALLSFORGE_PER_CLIENT_HOURLY_LIMIT`: `5`.
- `HALLSFORGE_PER_CLIENT_DAILY_LIMIT`: `20`.
- `HALLSFORGE_GLOBAL_HOURLY_LIMIT`: `30`.
- `HALLSFORGE_GLOBAL_DAILY_LIMIT`: `100`.

Do not put the GitHub token in the APK, app settings, client source or user script. Render injects `PORT`; the Dockerfile already starts Uvicorn on that port. The Android app defaults to `https://hallsforge-gateway.onrender.com`; if Render assigns a different hostname, update the URL in the app's Service Settings.

Render Free web services can spin down after 15 minutes without inbound traffic and take about a minute to wake. Their local filesystem is ephemeral, so the gateway keeps no job state or generated assets there. GitHub Actions is the source of truth for job status and generated files. Artifact downloads use an 8 MiB in-memory spool threshold and stream the GLB response instead of loading the full archive and asset into RAM.

The gateway uses GitHub Actions workflow-run history as its durable quota ledger, so limits continue to apply after Render sleeps or restarts. It enforces 5 jobs per client network per hour, 20 per client network per day, 30 jobs globally per hour and 100 globally per day by default. The client identifier stored in a workflow run name is a keyed HMAC digest derived from the trusted `CF-Connecting-IP` header and the server-side GitHub token; the raw IP address is not written to GitHub. The single-instance lock serializes quota checks and dispatches on the Render Free service. Do not scale this configuration to multiple instances without adding a shared atomic rate-limit store.

The workflow checks out the HallsForge engine, builds the existing `server/worker/Dockerfile` worker image and runs the script in a disposable non-root container with networking disabled, a read-only root filesystem, memory/CPU/process limits and a four-minute script execution limit. Scripts must export `output.glb`; generated assets are limited to 50 MB. Generated GLBs are retained as GitHub Actions artifacts for **90 days** (the maximum configurable duration for this public repository), not indefinitely. Download and export assets before their artifacts expire.

To change the default quotas, edit the four `HALLSFORGE_*_LIMIT` environment variables in the Render service settings. A Render Free service still has cold starts, shared workspace usage limits and no guaranteed always-on availability; it is suitable for testing and hobby use rather than production-critical uptime.


## License

Apache License 2.0 — see LICENSE.
