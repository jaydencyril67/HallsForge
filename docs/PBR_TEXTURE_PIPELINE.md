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

## 2. Texture library, folders and ImageKit transfer

The Android Texture Library behaves like a file manager. Create a folder first, with a unique uppercase name (spaces are converted to underscores for ImageKit compatibility), then open that folder and upload JPG, PNG or WebP originals into it. The selected folder is the only source of texture grouping; there is no manually editable material-group field. Repeated image bytes are treated as duplicates within the same folder, while the same image may be stored in another folder.

Original images are retained unchanged in app-private storage and uploaded directly to ImageKit using short-lived credentials issued by Render. The remote path is:

`/HallsForge/Textures/<FOLDER>/<texture-id>.<extension>`

The gateway verifies the returned ImageKit file ID, URL, filename, size and exact folder path before saving the catalogue record to `server/gateway/default_scripts/textures/catalogue.json` in GitHub. The record stores `folder_name`; the engine-facing `map_group` is set from that same folder name. PBR map role remains separate and is inferred from the image filename.

For a generation run:
1. Android sends the selected, synced ImageKit texture IDs to the gateway.
2. GitHub Actions reads the folder-aware catalogue and downloads the original files directly from ImageKit.
3. The worker verifies each image's SHA-256 digest, file size, decoded pixel budget and folder name, then stages files under `textures/<FOLDER>/<texture-id>/`.
4. The verified manifest is mounted read-only into the isolated worker. User scripts run without network access.

Each image is limited to 25 MB, a generation can select at most 128 maps, and the worker enforces a 100 MB aggregate image limit and 64-million decoded-pixel budget. Textureless generation does not download or stage textures.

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
The Texture Library keeps folder membership separate from PBR map role. The six map roles below are used for automatic filename classification and filtering; the containing folder supplies the material group passed to `TextureLibrary`.

| PBR map role | glTF material destination | Interpretation |
| --- | --- | --- |
| Normal | `normalTexture` | Tangent-space normal, OpenGL +Y convention |
| Displacement | Converted to tangent-space normal when no Normal map is supplied | Portable shading approximation, not physical mesh displacement |
| Albedo/Base Color | `pbrMetallicRoughness.baseColorTexture` | sRGB colour; alpha retained |
| Metallic | B channel of `metallicRoughnessTexture` | Linear data |
| Roughness | G channel of `metallicRoughnessTexture` | Linear data |
| Ambient Occlusion/AO | R channel of `occlusionTexture` or generated packed ORM image | Linear data |

HallsForge can internally pack separate AO, roughness and metallic maps into the standard glTF ORM channels (R=AO, G=roughness, B=metallic). ORM is an export representation, not a selectable or searchable Texture Library group. Other material features such as emissive and opacity remain available to explicit engine-level material definitions, but are not Texture Library map groups and cannot enter a texture bundle. Different source dimensions are reconciled using high-quality LANCZOS resampling to the largest map dimensions; source images are not changed.

All normal maps use the OpenGL +Y tangent-space convention.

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
