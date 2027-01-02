# HallsForge PBR Texture Pipeline

**Engine version:** 0.20.0  
**Design basis:** Blender's reusable Image datablocks, Image Texture nodes, Principled BSDF material channels, glTF metallic-roughness export, and Godot's import-time GPU texture compression.

## 1. Design principles borrowed from Blender

HallsForge uses the useful architectural separation found in Blender rather than attempting to embed Blender or copy GPL implementation code:

- **Image datablocks are reusable resources.** One texture image is referenced by many materials and assets; it is not copied into each mesh.
- **Materials are parameter sets plus map references.** A material owns factors and map roles; scene nodes reference a shared material.
- **UVs are mesh data.** Textures are sampled through UV coordinates. HallsForge validates existing UVs and performs a non-destructive export-time unwrap when a textured mesh has no UVs.
- **Colour spaces are semantic.** Base colour and emissive images are colour data (sRGB semantics). Normal, roughness, metallic, occlusion, opacity and height images are numeric data (linear semantics).
- **The target runtime owns GPU allocation.** HallsForge packages standard glTF image/material data; the target engine selects GPU formats, mipmaps and runtime allocations.

Blender references:
- [Image Texture node](https://docs.blender.org/manual/en/latest/render/shader_nodes/textures/image.html)
- [Principled BSDF](https://docs.blender.org/manual/en/latest/render/shader_nodes/shader/principled.html)
- [glTF 2.0 material export](https://docs.blender.org/manual/en/latest/addons/import_export/scene_gltf2.html)

## 2. Texture library and transfer

The Android library retains the imported original JPG, PNG or WebP file and metadata in app-private storage. The app can rename, group, enable/disable and preview maps without rewriting the source image.

For a generation run:
1. The app snapshots enabled, supported PBR maps into a temporary ZIP with a versioned JSON manifest.
2. Each record includes a stable texture ID, material group, map role, MIME type, dimensions, SHA-256 digest and normal-map convention.
3. The app uploads the bundle to the gateway. The gateway validates archive paths, image signatures, checksums, file/pixel limits and per-client upload limits.
4. The gateway stores the archive for six hours and returns a random capability token. Only the token digest is stored in PostgreSQL.
5. The gateway dispatches the bundle ID and token to the existing generation workflow. The workflow downloads the archive from the gateway, refuses redirects to other hosts, verifies it again and stages it inside the job directory.
6. The Docker worker receives the staged files through its existing read-only/network-isolated container boundary. It has no network access while user code runs.

The upload limit is 40 MB, with a 25 MB per-image cap and a 128-map cap. The engine further limits a job to 64 million decoded pixels to prevent unexpectedly large RAM expansion from highly compressed files. Textureless generation does not upload a texture bundle.

## 3. Engine API

`TextureLibrary.from_environment()` reads the verified job manifest. Its `groups`, `list_maps()` and `get()` methods expose the uploaded library. `material(group)` composes the maps for one material group into a reusable PBR `Material`.

```python
from hallsforge import Scene, SceneNode, TextureLibrary, build_asset, export_scene_glb

library = TextureLibrary.from_environment()
wood = library.material("Oak Wood")

door = build_asset("door")
for node in door.traverse():
    if node.mesh is not None:
        node.material = wood

export_scene_glb(door, "door.glb")
```

For a single mesh:

```python
from hallsforge import TextureLibrary, build_asset, export_glb

library = TextureLibrary.from_environment()
wood = library.material("Oak Wood")
export_glb(build_asset("door"), "door.glb", material=wood)
```

Scene nodes carry their own material assignment. Multiple nodes can reuse one `Material` and one mesh datablock. Scene instances preserve their source material. HFP projects can persist a material catalogue and name-to-material assignments for editable project round-trips.

## 4. Map roles and glTF packing

| HallsForge map role | glTF material destination | Interpretation |
| --- | --- | --- |
The Texture Library exposes exactly six map groups. These are the only roles shown in grouping, filtering, search classification, manual organization and generation manifests.

| Texture Library group | glTF material destination | Interpretation |
| --- | --- | --- |
| Normal | `normalTexture` | Tangent-space normal, +Y convention; DirectX inputs are converted on an export copy |
| Displacement | Converted to tangent-space normal when no Normal map is supplied | Portable shading approximation, not physical mesh displacement |
| Albedo/Base Color | `pbrMetallicRoughness.baseColorTexture` | sRGB colour; alpha retained |
| Metallic | B channel of `metallicRoughnessTexture` | Linear data |
| Roughness | G channel of `metallicRoughnessTexture` | Linear data |
| Ambient Occlusion/AO | R channel of `occlusionTexture` or generated packed ORM image | Linear data |

HallsForge can internally pack separate AO, roughness and metallic maps into the standard glTF ORM channels (R=AO, G=roughness, B=metallic). ORM is an export representation, not a selectable or searchable Texture Library group. Other material features such as emissive and opacity remain available to explicit engine-level material definitions, but are not Texture Library map groups and cannot enter a texture bundle. Different source dimensions are reconciled using high-quality LANCZOS resampling to the largest map dimensions; source images are not changed.

DirectX normal maps are converted to glTF's +Y tangent-space convention on an export copy. The source library image remains unchanged.

## 5. Detail preservation and storage optimisation

HallsForge intentionally avoids automatic texture downscaling and lossy recompression. Detail is not silently thrown away to meet a fixed resolution preset.

Efficiency measures that do not require destructive image quality reduction:

- A source image is stored once in the device library and referenced by its material groups.
- Decoded images and PBR materials are cached during each export.
- Identical embedded image payloads are deduplicated in the final GLB.
- Separate AO/roughness/metallic maps can be packed into one ORM image.
- JPEG inputs remain JPEG in GLB when compatible; lossless PNG data remains PNG; WebP is decoded and exported as broadly compatible PNG.
- UV unwrapping runs only on a temporary export mesh if a textured mesh has no UVs; the caller's original mesh is not mutated.
- Textureless mode retains the legacy geometry-only neutral-clay pipeline.

The glTF image itself does not promise a particular GPU format or measured VRAM size. Godot import settings choose platform-appropriate GPU compression and mipmaps. Mipmaps improve distant sampling and bandwidth but increase texture memory; the consuming project must select the right quality/performance preset for its target devices. HallsForge does not claim source-file bytes are the same as runtime VRAM.

Godot references:
- [Importing images](https://docs.godotengine.org/en/stable/tutorials/assets_pipeline/importing_images.html)
- [Texture import options](https://docs.godotengine.org/en/stable/classes/class_resourceimportertexture.html)

## 6. Compatibility and boundaries

- Existing scripts that omit materials continue to export neutral clay geometry as before.
- `HALLSFORGE_TEXTURE_MODE=TEXTURELESS` forces geometry-only output even if script code assigned a material.
- `HALLSFORGE_TEXTURE_MODE=TEXTURED` allows the script's explicit material assignments to be exported.
- Textured mode does not automatically guess which of several material groups belongs on each component. The script assigns materials by scene node or passes one material to `export_glb`.
- Height-to-normal is a portable fallback; it is not a replacement for true mesh displacement or tessellation.
- HallsForge does not include a full texture-painting application or a proprietary GPU texture compressor. Standard glTF images are passed to the consuming engine, which performs platform-specific GPU compression and mipmap generation.
- The gateway keeps the texture bundle for six hours and does not publish the imported source library as a public asset catalogue.

This implementation extends the existing geometry, UV, scene, project and GLB systems. It does not replace them with Blender or change the worker's network isolation.
