# HallsForge

**A Blender-independent procedural 3D geometry and modelling engine.** HallsForge is a modular Python system for constructing, editing, refining, repairing, evaluating, saving, and exporting geometry for real-time applications such as Godot.

> **Current milestone: Core 0.9.0 — Professional Modelling.** HallsForge now adds weighted feature creases for Catmull-Clark, localized mask-aware sculpt brushes, and surface-projected retopology relaxation.

> **Product direction:** HallsForge is a script-driven 3D asset generator with an Android APK interface. The APK submits jobs to GitHub Actions, which runs the engine in a restricted worker and returns a GLB artifact. It is not intended to be a Blender-style manual editor.

## 0.9.0 — Professional modelling

| System | New capabilities |
| --- | --- |
| Feature-aware subdivision | Explicit weighted edge creases, automatic crease detection by dihedral angle, boundary preservation and multi-level crease propagation |
| Sculpting | Local draw, inflate, grab, smooth, flatten and pinch brushes with radial falloff, vertex masks and optional boundary protection |
| Retopology projection | Project a hand-authored target mesh onto a reference surface using closest-triangle projection and a maximum-distance guard |
| Retopology relaxation | Tangential vertex-spacing relaxation with reprojection, boundary locking and face-flip rejection |
| Procedural integration | modifier.sculpt, geometry.retopo_project and geometry.retopo_relax are available in node graphs |

Feature-aware subdivision example:

    from hallsforge import Mesh, subdivide_catmull_clark

    finished = subdivide_catmull_clark(
        Mesh.cube(),
        iterations=2,
        crease_edges={(0, 1): 1.0},
        sharp_angle_degrees=35.0,
    )

Sculpting example:

    from hallsforge import sculpt_brush, uv_sphere

    sculpted = sculpt_brush(
        uv_sphere(),
        center=(0.0, 0.0, 0.5),
        radius=0.75,
        brush="inflate",
        strength=0.04,
    )

Retopology example:

    from hallsforge import Mesh, project_to_surface, retopo_relax

    target = Mesh.cube()
    reference = Mesh.cube(size=1.1)
    fitted = project_to_surface(target, reference, max_distance=1.0)
    relaxed = retopo_relax(fitted, reference, iterations=3)

Retopology projection and relaxation preserve the target mesh's connectivity. They support manual retopology workflows; they are not an automatic quad-remesher. Sculpt brushes deform existing vertices and do not add detail geometry by themselves.

## 0.8.0 — Advanced geometry

| System | New capabilities |
| --- | --- |
| Mesh quality | Edge-length, triangle-area, aspect-ratio, minimum-angle, topology and component diagnostics |
| Surface smoothing | Laplacian and Taubin smoothing with optional boundary and sharp-feature protection |
| Topology reduction | Link-condition edge collapse with manifold/orientation checks, face-normal deviation guard and per-domain data preservation |
| Simplification | Shortest-edge iterative reduction with boundary/feature preservation and a hard collapse budget |
| Procedural integration | modifier.smooth and modifier.simplify are available in node graphs and modifier stacks |

Example: smooth a surface without moving its boundary or sharp features:

    from hallsforge import Mesh, smooth_mesh, mesh_quality_report

    source = Mesh.cube()
    smoothed = smooth_mesh(source, iterations=2, method="taubin")
    print(mesh_quality_report(smoothed))

Example: reduce a triangulated mesh conservatively:

    from hallsforge import Mesh, simplify_mesh

    reduced = simplify_mesh(
        Mesh.cube(), target_face_count=8,
        preserve_boundary=False, preserve_sharp=False,
    )

The simplifier may stop above the requested face count when the remaining collapses would violate topology or shape constraints. It does not force invalid geometry.

## 0.7.0 — Procedural authoring and evaluation

| System | Current capabilities |
| --- | --- |
| Procedural graph | Typed operation sockets, explicit node links, dependency ordering, cycle detection, validation, custom operation registry |
| Evaluation | Deterministic content fingerprints, reusable cached results, defensive copies, bounded cache |
| Modifier stacks | Ordered, enabled/disabled, movable and reusable mesh operations |
| Built-in graph operations | Mesh primitives, lofts, booleans, inset, bevel, subdivision, transforms, adaptive and voxel remeshing |
| Native projects | Versioned .hfp JSON projects with graph links, parameters, NumPy arrays, mesh source data and modifier stacks |
| Production test | Reproducible geometry-only coupe assembly, GLB export validation and editable project round-trip |
| Existing geometry core | Mesh, topology, UVs, attributes, curves, surfaces, implicit fields, voxel volumes, scene graph and GLB |

Example: create a cube, bevel it, and evaluate the graph:

    from hallsforge import NodeGraph

    graph = NodeGraph("Rounded block")
    source = graph.add_node("primitive.cube", size=(2, 1, 1))
    finish = graph.add_node(
        "modifier.bevel", width=0.08, segments=4,
        edges=[(0, 1), (4, 5)],
    )
    graph.connect(source, finish, "geometry")
    result = graph.evaluate(finish)

A modifier stack can be evaluated without changing the source mesh:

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

Supported built-in operations are listed in hallsforge.OPERATIONS.names(). Python extensions can register additional namespaced operations with register_operation.

## Geometry systems

| System | Current capabilities |
| --- | --- |
| Mesh data | Shared geometric vertices and vertex/face/corner attribute domains |
| Topology | Edge loops/rings, topology reports, face orientation repair, hole filling, duplicate and degenerate face cleanup |
| Vertex editing | Move, exact position-set, nearest-target snapping |
| Edge editing | Edge splitting, quad-strip loop cuts, boundary-loop bridging |
| Face editing | Planar n-gon inset, recessed depth and face extrusion |
| Bevels | Profiled convex-solid clipping bevel; local multi-segment bevel on isolated interior edges of open/concave planar-faced surfaces |
| Subdivision | Attribute-aware Catmull-Clark subdivision |
| UVs | Per-corner seams, LSCM connected charts, sharp-edge seam suggestions, rotated grid/shelf packing |
| Attribute transfer | Nearest-source-triangle barycentric transfer across changed topology |
| Remeshing | Uniform voxel remesh and adaptive conforming edge refinement |
| Shading data | Face, vertex and split corner normals; UV-aware tangent frames |
| Curves/surfaces | Bézier and Catmull-Rom curves, parametric and bicubic Bézier patches, lofts and sweeps |
| Implicit/volume | Gaussian metaballs, scalar voxel grids and marching-cubes extraction |
| Boolean | Union, difference and intersection with optional Manifold3D |
| Scene graph | Parent/child transforms and linked shared-mesh instances |
| Export | GLB with UV seams, normals, tangents and custom vertex/face/corner streams |

## Generalized bevel coverage

The default bevel method chooses a kernel based on the source mesh:

- **Closed convex solids:** the clipping-plane bevel kernel remains available for selected edges and per-edge widths.
- **Open or concave surfaces:** the local bevel kernel supports isolated selected *interior manifold edges*, with planar adjacent polygon faces, per-edge widths and up to 32 profile segments.

The local kernel adds a bevel strip and endpoint caps, and transfers vertex, face and corner values (including UVs). It currently rejects selected boundary edges, non-manifold edges, overlapping selected-edge vertices, non-planar adjacent faces, nearly coplanar folds and widths that exceed local clearance. It is not yet a complete arbitrary-junction bevel solver.

## UVs and attributes

suggest_uv_seams(mesh, sharp_angle_degrees=45) returns boundary edges and manifold folds at or above the selected dihedral threshold. unwrap_uv(mesh, seams=...) supports connected-chart LSCM unwrapping and deterministic island packing.

transfer_mesh_attributes(source, target) samples the closest source triangle for every target vertex and target face loop. Continuous values are interpolated; categorical values use the strongest barycentric contributor. UV seam ties can still require manual correction.

## Remeshing and topology repair

remesh_adaptive performs conforming refinement by splitting long shared edges. It does not yet collapse short edges or optimize target valence, so it cannot reduce polygon count. remesh_voxel reconstructs a surface from a voxel field and can transfer source attributes.

repair_mesh combines conservative duplicate/degenerate cleanup, orientation repair and simple boundary-loop filling. It rejects non-manifold or contradictory topology rather than guessing. Complex intersecting shells and branched boundary repairs remain future work.

## Current scope and limitations

HallsForge is a growing geometry engine, not a claim of complete Blender parity. Version 0.9.0 adds weighted feature-aware subdivision, localized sculpt deformation and surface-projected retopology tools. It does not yet include a desktop modelling UI, full Blender Geometry Nodes parity, a dynamic-topology sculpting suite, automatic quad remeshing, a general-purpose arbitrary-junction bevel solver, full quadric-error simplification, or a complete material/shader editor. The live-work asset is geometry-only; material authoring and texture workflows are later milestones.

GLB is the exchange target for Godot. The editable .hfp project preserves the procedural graph and its parameters so the modelling work can be reopened and evaluated again.

## Install

Requires Python 3.11 or newer.

    python -m pip install -e ".[dev,booleans]"

SciPy is used by the LSCM UV solver. Manifold3D is optional and provides Boolean operations.

## Run tests and build the live-work asset

    python -m pytest -q
    python examples/live_work.py --output artifacts/hallsforge-09-live-work.glb

The CI workflow runs the test suite, builds the geometry-only live-work GLB and editable .hfp project, and uploads them as the hallsforge-0.9.0-live-work Actions artifact.


## Signed Android releases

Run **HallsForge Android Release APK** from the repository's GitHub Actions tab and enable `publish_release`. The workflow calculates the next published semantic version automatically (starting at `1.0.0`), increments Android's `versionCode`, builds a signed release APK, validates the APK signature/package/version, uploads the APK and SHA-256 checksum, and publishes a GitHub Release tagged `vX.Y.Z`.

The release workflow uses these GitHub Actions repository secrets:

- `ANDROID_RELEASE_KEYSTORE_BASE64` — Base64-encoded permanent Android release keystore.
- `ANDROID_RELEASE_KEYSTORE_PASSWORD` — keystore password.
- `ANDROID_RELEASE_KEY_ALIAS` — private signing-key alias.
- `ANDROID_RELEASE_KEY_PASSWORD` — optional; defaults to the keystore password.

Add the secrets under **HallsForge → Settings → Secrets and variables → Actions**. A secret stored only in another repository is not automatically available to HallsForge. Use the same permanent signing keystore for every release so Android recognizes each APK as an update to the installed app. Never commit the keystore or passwords to the repository.

The unsigned/debug APK artifact workflow has been removed. The signed publishing workflow is the only APK release workflow and is manual-dispatch only, so ordinary pushes and pull requests do not publish releases.

## Android generator app and GitHub Actions engine

The `android/` project is the native HallsForge generator interface: paste a Python script, tap Generate, watch GitHub Actions step progress and the live shimmer, inspect the returned GLB in the interactive 3D preview, then export it to Downloads. The preview uses Google's `<model-viewer>` 4.4.0 renderer inside the native Android app's WebView; it is not a separate web application.

The APK calls the GitHub REST API directly. It dispatches [`.github/workflows/generate-asset.yml`](.github/workflows/generate-asset.yml), polls that workflow run, and downloads its short-lived GLB artifact. **No separately hosted FastAPI generation server is required by the Android app.**

### Connect the Android app

Create a fine-grained personal access token limited to the `jaydencyril67/HallsForge` repository and grant repository **Actions: Read and write** permission. Enter it in the app's GitHub settings. The Android app stores the token encrypted using Android Keystore; it is never passed into the generation container or included in the user script. Do not hard-code the token or commit it to the repository.

The workflow checks out the HallsForge engine, builds the existing `server/worker/Dockerfile` worker image, and runs the script in a disposable non-root container with networking disabled, a read-only root filesystem, memory/CPU/process limits and a four-minute script execution limit. Scripts must export `output.glb`; generated assets are limited to 50 MB. The workflow stores the GLB as a one-day Actions artifact for the APK to retrieve.

The `server/app/` FastAPI service and `server/Dockerfile` are retained as a legacy, optional API implementation and are not used by the Android app. Its tests remain in CI, but there is no need to deploy that API to use HallsForge from the APK.

## License

Apache License 2.0 — see LICENSE.
