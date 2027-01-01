# HallsForge Blender Technology Adaptation Audit

**Audit date:** 2027-01-01  
**HallsForge version inspected:** 0.19.0  
**HallsForge source revision:** [58e5c804c0a378b7cb43d6bb201c47b567d5f417](https://github.com/jaydencyril67/HallsForge/commit/58e5c804c0a378b7cb43d6bb201c47b567d5f417)  
**Blender source reference:** [c35d17966fd05539ba55575f70ab0ab8902bbff1](https://github.com/blender/blender/tree/c35d17966fd05539ba55575f70ab0ab8902bbff1)  
**Scope:** sculpting, mesh modelling/topology, retopology/remeshing, UVs, procedural evaluation, performance constraints, and distribution/licensing.

## 1. Executive decision

HallsForge already has a meaningful independent geometry engine. The right strategy is to deepen its current systems rather than replace them with Blender internals.

**Recommended policy:**
- Keep HallsForge's current Apache-2.0 project licence.
- Do not copy Blender core implementation files into the current Apache-2.0 codebase.
- Independently implement selected algorithmic ideas behind clean HallsForge APIs and data structures.
- Preserve HallsForge's NumPy-oriented mesh data, per-vertex/per-face/per-corner attributes, scene instancing, modifier stack, procedural graph, HFP projects, GLB exporter, Android generation workflow, and optimisation safeguards.
- Treat the Blender source and documentation as technical references, not as a source-code donor.

The first high-value improvements should be targeted: eliminate avoidable full-mesh or per-point scans, improve topology-changing sculpt refinement, improve UV packing/chart robustness, and make procedural evaluation more incremental and domain-aware. No Blender runtime, UI, Python API, or wholesale mesh framework is required.

## 2. Licensing and reuse decision

### HallsForge's current licence

The repository metadata, `pyproject.toml`, and root `LICENSE` identify HallsForge as **Apache License 2.0**.

### Blender files inspected

The following Blender source files were checked directly at the pinned Blender revision. Each has an SPDX header identifying it as **GPL-2.0-or-later**:

| Blender subsystem | Inspected source |
|---|---|
| Sculpt dynamic topology | [sculpt_dyntopo.cc](https://github.com/blender/blender/blob/c35d17966fd05539ba55575f70ab0ab8902bbff1/source/blender/editors/sculpt_paint/mesh/sculpt_dyntopo.cc) |
| Sculpt spatial acceleration / PBVH | [pbvh.cc](https://github.com/blender/blender/blob/c35d17966fd05539ba55575f70ab0ab8902bbff1/source/blender/blenkernel/intern/pbvh.cc) |
| BMesh topology kernel | [bmesh_core.cc](https://github.com/blender/blender/blob/c35d17966fd05539ba55575f70ab0ab8902bbff1/source/blender/bmesh/intern/bmesh_core.cc) |
| UV island packing | [uv_pack.cc](https://github.com/blender/blender/blob/c35d17966fd05539ba55575f70ab0ab8902bbff1/source/blender/geometry/intern/uv_pack.cc) |
| UV parametrisation | [uv_parametrizer.cc](https://github.com/blender/blender/blob/c35d17966fd05539ba55575f70ab0ab8902bbff1/source/blender/geometry/intern/uv_parametrizer.cc) |
| Geometry Nodes execution | [geometry_nodes_execute.cc](https://github.com/blender/blender/blob/c35d17966fd05539ba55575f70ab0ab8902bbff1/source/blender/nodes/intern/geometry_nodes_execute.cc) |

Blender's own licensing page says its source is generally GPL-2.0-or-later, while some individual modules have more permissive licences. Blender also documents that contributors must check each file's licence and preserve its attribution. Therefore, the licence of a Blender subsystem must be verified file by file; a repository-wide assumption is not sufficient.

Apache-2.0 and GPLv3 are compatible in the direction that Apache-licensed work may be included in a GPLv3-covered combined work. That does **not** make GPL-covered Blender code suitable for inclusion in a distribution that is represented as Apache-only. Because the inspected files are GPL-2.0-or-later, a GPLv3-compatible distribution may be possible, but that would be a deliberate project-level licensing decision with corresponding source, notice, and distribution obligations. It is not being made by this audit.

| Reuse category | Decision for HallsForge 0.19.0 |
|---|---|
| Copy a reviewed GPL Blender implementation into HallsForge | **Do not do this under the current Apache-only project licence.** Reconsider only after an explicit licensing decision and legal review. |
| Use a Blender file with a permissive SPDX licence | **Potentially reusable, file by file.** Verify its exact SPDX header, dependencies, notices, and compatibility before inclusion. No such module is approved by this audit. |
| Reimplement an algorithm from public technical descriptions and independently designed code | **Preferred.** Keep HallsForge's own implementation, tests, APIs, and data contracts; do not translate or copy Blender source. |
| Run or embed the full Blender application/runtime in HallsForge | **Leave out of scope.** It is unnecessary for the target and would add major deployment, size, lifecycle, and Android integration complexity. |

This is an engineering licence-screening decision, not legal advice. Before distributing any combined or adapted third-party code, re-check the exact files and dependencies and obtain qualified legal advice where necessary.

**Licensing references**
- [Blender software licence](https://www.blender.org/about/license/)
- [Blender licence-header and adaptation guidance](https://developer.blender.org/docs/handbook/guidelines/license_headers/)
- [Apache Software Foundation: Apache 2.0 and GPL compatibility](https://apache.org/licenses/GPL-compatibility.html)
- [Blender licence FAQ](https://www.blender.org/support/faq/)

## 3. HallsForge implementation baseline

The following is based on source inspection, not feature names or prior summaries.

| Area | Existing HallsForge implementation | Verified boundary / gap |
|---|---|---|
| Mesh data | `Mesh` stores NumPy vertex arrays, polygon face index tuples, vertex/face/corner attributes, and per-corner UVs. | Adjacency is reconstructed by operations; there is no persistent edit-mode half-edge/radial topology database. |
| Sculpt | 11 brush modes; radius falloff; vertex masks; boundary protection; orientation guard; optional local topology refinement; optional voxel remesh during a stroke. | Each brush computes distance from the brush centre to the vertex array. The smooth brush uses simple one-ring averaging. The local dynamic-topology path splits eligible long edges but does not perform balanced coarsening or edge flips. |
| Sculpt layers and multiresolution | Non-destructive displacement layers with visibility/opacity and masks; bounded Catmull-Clark multiresolution levels. | Sculpt layers require fixed topology. Multiresolution levels are successively subdivided meshes, not per-face high-resolution subdivision grids. |
| Modelling | Edge split, quad-strip loop cut, planar face inset, loop bridge, face extrusion, bevel, Catmull-Clark subdivision, topology repair, edge collapse, and QEM simplification. | Loop cut is limited to valid quad strips. Operations rebuild mesh data and may rebuild adjacency; local edit transactions are not yet a general shared kernel. |
| Retopology | Exact nearest-triangle surface projection and tangential relaxation of a supplied target mesh, with boundary and normal safeguards. | Retopology projection currently has a per-query scan through reference triangles. Relaxation changes vertex positions but preserves target connectivity; it does not generate a new quad layout. |
| Remeshing | Adaptive conforming edge-split refinement, voxel/marching-cubes remesh, and all-quad surface-nets remesh. Attribute transfer is supported. | Adaptive refinement does not coarsen or optimise edge flow. Surface-nets quads are not equivalent to a feature-aware quad-flow retopology result. |
| UVs | Seam marking/suggestion, per-corner chart connectivity, LSCM unwrap, rotation-aware MaxRects island packing, stretch/flip/degenerate reporting, optional overlap detection. | The unwrap path requires each chart to have one simple boundary loop. The packer places expanded island bounding rectangles rather than testing the full island silhouettes; there is no pinned-island workflow yet. |
| Procedural system | Typed operation registry, geometry sockets, DAG validation/cycle detection, evaluation order, LRU content cache, custom operations, ordered modifier stack, and HFP project serialisation. | Geometry nodes currently have one primary geometry output. Evaluation is recursive and whole-graph validation is repeated; there is no general field/value system over mesh domains or explicit dirty-subgraph propagation. |

### Existing strengths that must remain

- Attribute-aware operations and preservation of corner UV seams.
- Manifold, winding, face-normal, and boundary checks around topology edits.
- Exact mesh sharing and lossless export matching.
- UV generation caching for repeated identical parts.
- Quality-guarded simplification and LOD generation.
- Bounded voxel/vertex budgets.
- HFP project persistence and custom operation registration.
- Existing Android asset-generation and asset-library workflows.

The current storage report measures NumPy payload bytes, not actual GPU allocation or device VRAM. New performance work must keep that distinction explicit.

## 4. Blender technology comparison and classification

### A. Sculpting: PBVH, dynamic topology, and multiresolution

**Blender pattern reviewed:** PBVH partitions geometry into spatially local nodes so sculpt queries and updates can concentrate on affected regions. Blender's sculpt system also has distinct storage approaches for ordinary mesh sculpting, dynamic topology, and multiresolution grids.

**HallsForge starting point:** masked local brushes and bounded local edge refinement are already present. The most obvious cost is that a brush starts by measuring every vertex against one brush centre. The topology refinement path only splits, so repeated strokes can accumulate unnecessary density. The smooth operation also needs stronger shape-preserving behaviour.

**Decision: INDEPENDENTLY ADAPT.**
1. Add a HallsForge-owned spatial query structure for radius/region selection, with explicit invalidation after geometry changes. Keep exact distance filtering after broad-phase candidate retrieval.
2. Make brush strokes represent a sampled path, not only one isolated centre. Accumulate/interpolate samples and weights deterministically; support per-sample strength/radius inputs in the engine API before any Android UI work.
3. Improve smoothing with a shape-aware tangential relaxation approach and boundary/feature constraints, rather than relying only on uniform vertex averaging.
4. Upgrade local refinement to be budgeted and balanced. Add collapse/coarsening and carefully guarded edge flips only where local topology and feature tests allow them. Preserve masks and all attribute domains.
5. Revisit multiresolution storage only after profiling demonstrates a benefit. A per-face grid hierarchy is a possible future direction, not an automatic replacement for the current bounded mesh levels.

**Do not copy:** PBVH or dynamic-topology source files directly. Build HallsForge's own spatial index and topology operations.

### B. Modelling: BMesh concepts and topology editing

**Blender pattern reviewed:** BMesh separates topology editing from its performance-oriented mesh representation. It stores persistent vertex/edge/face-loop connectivity and builds modelling operations from validated local topology edits (Euler-style primitives), with higher-level operations composed from those primitives.

**HallsForge starting point:** the current NumPy mesh representation is efficient for bulk geometry processing and export. Modelling functions already preserve attribute domains, but adjacency is reconstructed and operation-specific topology rebuilding is repeated.

**Decision: INDEPENDENTLY ADAPT.**
1. Keep the existing `Mesh` and its vertex/face/corner data contract as the primary storage and interchange representation.
2. Introduce a separate, short-lived or revision-cached topology workspace for editing: edge-to-face incidence, vertex neighbours, corner/face relationships, boundary flags, and feature flags.
3. Build shared local edit primitives (split edge, collapse edge, split face, join/bridge, dissolve) with invariant checks and attribute interpolation in one place.
4. Add atomic edit transactions: validate the candidate local result, commit once, or leave the source mesh unchanged.
5. Make loop/ring traversal operate on the shared topology workspace instead of rebuilding independent dictionaries.

A pointer-heavy BMesh clone is not recommended. The valuable idea is separation of a local-edit representation from the performance-oriented array mesh, not copying Blender's representation wholesale.

**Decision for current array mesh:** LEAVE ITS CORE STORAGE CONTRACT UNCHANGED.

### C. UVs: chart construction, parameterisation, and packing

**Blender pattern reviewed:** Blender's UV systems separate parametrisation from packing, support seam-driven chart construction, and expose packing controls that go beyond placing axis-aligned bounding boxes.

**HallsForge starting point:** HallsForge already implements LSCM and a rotation-aware MaxRects packer, with useful validation. The single-boundary-loop chart requirement and bounding-rectangle packing are the clearest current limitations.

**Decision: INDEPENDENTLY ADAPT.**
1. Improve chart splitting so charts with holes and handles can be cut into valid single-boundary charts automatically where safe, or report exactly which additional cuts are required.
2. Add a shape-aware island collision stage using actual UV island polygons/triangles, retaining a fast bounding-box broad phase.
3. Add pinned/fixed island support and stable incremental packing so moving one island need not rearrange the whole atlas.
4. Add deterministic rotation search and configurable packing objectives (density, texel-scale consistency, and gutter safety).
5. Extend quality reporting with per-island distortion, boundary/gutter checks, and reproducible diagnostics.

Retain the existing LSCM baseline, per-corner UV storage, explicit seam attributes, and current validation as regression gates. Do not replace it with Blender's GPL UV implementation.

### D. Procedural systems: fields, lazy evaluation, and dependency updates

**Blender pattern reviewed:** Geometry Nodes uses typed field values evaluated in a geometry/domain context. The dependency/evaluation architecture aims to avoid recomputing unrelated results, and geometry can contain multiple component kinds.

**HallsForge starting point:** the typed DAG, custom operation registry, content hashing, caching, modifier stack, and serialisable project model are already useful foundations.

**Decision: INDEPENDENTLY ADAPT.**
1. Introduce immutable field/value expressions as a layer above the current graph, with explicit domain and type metadata (for example point, edge, face, corner, scalar, vector, boolean, and material parameter).
2. Evaluate fields in vectorised batches against HallsForge attribute arrays. Do not use per-element Python callbacks for the hot path.
3. Add explicit node input/output socket specifications and multiple named outputs while preserving existing geometry-operation registrations.
4. Track node parameter/input revisions and invalidate only affected downstream subgraphs.
5. Use structural sharing or copy-on-write for immutable cached geometry values to reduce deep-copy overhead without allowing callers to mutate cached results.
6. Add optional parallel evaluation only for independent operations that declare themselves safe and whose memory cost fits an explicit budget.

Preserve `NodeGraph`, `OperationRegistry`, `ModifierStack`, and HFP compatibility. Any persisted graph-schema change needs a versioned migration and round-trip tests.

### E. Retopology and remeshing

**Decision: INDEPENDENTLY ADAPT, beginning with acceleration.**

The attribute-transfer subsystem already has an exact nearest-surface sampler with a conservative spatial-index broad phase. The retopology projection code should be assessed for reuse of that HallsForge-owned sampler so projection and attribute transfer share one exact query implementation. This is a higher-confidence first improvement than immediately writing a new automatic quad-flow solver.

The current surface-nets quad remesher remains useful for voxel-based all-quad output, but should be described accurately. A future edge-flow-aware retopology algorithm would be a substantial separate effort and should not be smuggled into a simple remesher refactor.

## 5. Systems to leave untouched during this project

These are explicit scope fences:

- **HallsForge product identity and workflow:** no Blender branding, UI clone, runtime embedding, or dependency on Blender being installed.
- **Android client:** keep its current script-driven generation, asset management, preview, and export role. Engine algorithm upgrades do not automatically imply a mobile mesh-editing UI.
- **Mesh interchange and export contracts:** no silent removal or quantisation of positions, topology, normals, corner UVs, or custom attributes.
- **Scene instances and mesh sharing:** retain exact-data matching and make-unique semantics.
- **HFP project files:** maintain backwards-compatible loading or provide an explicit migration.
- **Existing asset generators and texture library:** do not rewrite them as part of the sculpt/modelling/UV/procedural audit.
- **CI triggers:** retain the current push, pull-request, and workflow-dispatch triggers.

## 6. Implementation sequence

Work in small, independently testable phases. No Blender source code is copied in these phases.

| Phase | Work | Acceptance criteria |
|---|---|---|
| 0 — Audit and guardrails | Record this audit, preserve Apache-2.0, pin source references, establish behaviour/performance baselines. | Documentation committed; no engine behaviour or licence changed; existing CI remains green. |
| 1 — Shared spatial queries | Reuse/generalise HallsForge's exact spatial surface sampler for retopology; add a reusable brush-region query index and invalidation strategy. | Accelerated results match exhaustive exact results within numerical tolerance; no missed candidates; benchmarks cover repeated queries and mesh scaling. |
| 2 — Sculpt quality | Stroke-sample API, improved shape-preserving smooth/relax, balanced local topology refinement, mask/attribute preservation. | Brush output is deterministic; no inverted/degenerate faces; budgets enforced; boundaries/features and masks retained; density does not grow without bound. |
| 3 — Modelling kernel | Shared topology workspace, atomic local edit primitives, cached incidence/traversal, stronger loop/ring and non-manifold tests. | Every edit either commits a valid result or leaves input unchanged; UV seams/custom attributes survive; local operation scaling improves on large meshes. |
| 4 — UV quality | Multi-boundary chart handling, shape-aware packing, pinning and stable incremental repacking. | No new UV overlap/gutter regressions; deterministic layouts; stretch/flip/degenerate checks remain active; packing density is measured on fixed fixtures. |
| 5 — Procedural evaluation | Field/domain values, richer socket metadata, dirty-subgraph evaluation, safe sharing, and benchmarks. | Existing graphs and HFP files continue to load; only dependent nodes re-evaluate; cache results remain immutable to callers; parallelism remains opt-in and budgeted. |

## 7. Verification and benchmark requirements

Every phase must add tests before or alongside the implementation. At minimum:

- **Sculpt:** brush locality, mask falloff, stroke interpolation, boundary/feature protection, normal orientation, topology budgets, attribute transfer, determinism.
- **Modelling:** split/collapse inverse-style tests where possible, manifold and non-manifold inputs, boundary handling, loop/ring traversal, transaction rollback, UV and attribute continuity.
- **UV:** closed and open charts, holes/handles, flipped/degenerate triangles, exact island overlap, real gutters, pinned islands, deterministic packing, and atlas bounds.
- **Procedural:** type/domain validation, cycle rejection, multi-output dependencies, dirty propagation, cache invalidation, defensive ownership, HFP save/load migration.
- **Performance:** time and peak memory across several mesh sizes; repeated brush/retopology queries; topology operations on local versus global edits; UV pack density and time; graph cold/warm/partially-dirty evaluation.

The current geometry benchmark records timings and Python/process memory observations. Extend it rather than replacing it. Report CPU memory separately from estimated GPU memory; do not claim actual Android VRAM savings from NumPy payload measurements.

## 8. Audit conclusion

**The project should proceed with independent HallsForge implementations inspired by documented geometry concepts, not Blender source transplantation.**

The immediate implementation target is Phase 1: use the exact accelerated surface-query machinery already present in HallsForge more consistently, then establish reusable spatial-query infrastructure for repeated sculpt and retopology work. That gives a measurable speed/architecture improvement while carrying comparatively low topology and licensing risk.

**Changes made by this audit:** documentation only. No Blender source was copied, no project licence was changed, and no existing engine, Android, or asset workflow was modified.
