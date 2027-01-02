# HallsForge generation gateway and isolated worker

The Android client talks to the FastAPI service in `gateway/`. The gateway keeps the GitHub Actions credential server-side, dispatches generation workflows, reads workflow status and streams generated GLBs. The Android APK never receives a GitHub token.

## Deploy on Render

Use the existing Render Web Service with Docker, Dockerfile `server/gateway/Dockerfile`, repository-root build context, and health check `/health`.

Required environment variables:
- `HALLSFORGE_GITHUB_TOKEN`: fine-grained GitHub token restricted to this repository with **Actions read/write**. Scripts up to 48 KB continue through the direct workflow-dispatch input. For larger scripts (up to 1 MB), add **Contents read/write** so the gateway can store the source as a Git blob and dispatch only its SHA. The workflow token needs Contents read to retrieve blob-backed scripts.
- `HALLSFORGE_REPOSITORY`: `jaydencyril67/HallsForge`.
- Existing `HALLSFORGE_*_LIMIT` values as needed.

Render injects `PORT`; the Dockerfile uses it automatically.

## GitHub-hosted Script Library

The starter Script Library is now stored directly in this repository under `server/gateway/default_scripts/`.

- `catalogue.json` defines the public starter catalogue and source-file mapping.
- Each script has its own `.py` file in the same directory.
- The gateway serves the existing Android endpoints without changing their response contract:
  - `GET /v1/library/scripts` — published starter-script metadata compatible with the running engine.
  - `GET /v1/library/scripts/{slug}` — selected starter-script source.

The six shipped starter entries are Forge Door, Ornate Panel Door, Framed Window, Modern Staircase, Studio Table and Spur Gear. Update the source file and catalogue together in GitHub; the next Render deployment will publish the change. The Android app continues to load the library through the same gateway endpoints.

The former Admin Studio, administrator sign-in, administrator tokens and `/v1/admin/...` routes have been removed. The public Script Library is read-only. Ordinary Create → Generate remains unchanged and still sends the user's entered script to `POST /v1/jobs`, which dispatches the existing GitHub Actions generation workflow.

## ImageKit Texture Library

Original JPG, PNG and WebP files are uploaded directly from Android to ImageKit. The Texture Library is folder-first: create a uniquely named folder in the app (folder names are normalized to uppercase and spaces become underscores for ImageKit compatibility), open it, then upload textures into it. Each original is stored at `/HallsForge/Textures/<FOLDER>/<texture-id>.<extension>`. Render issues short-lived upload signatures, verifies the uploaded file's exact folder path and metadata, then synchronizes the folder-aware catalogue at `server/gateway/default_scripts/textures/catalogue.json` in GitHub. The private ImageKit key is never sent to Android or committed to this repository.

Configure these Render environment variables when ImageKit is ready:

- `IMAGEKIT_PUBLIC_KEY`: ImageKit public key.
- `IMAGEKIT_PRIVATE_KEY`: ImageKit private key (server-only secret).
- `IMAGEKIT_URL_ENDPOINT`: HTTPS ImageKit URL endpoint.
- `HALLSFORGE_GITHUB_TOKEN`: fine-grained token with Actions read/write and Contents read/write on this repository.

The Android app imports locally into the folder currently open, then uses persistent WorkManager jobs to upload originals in the background. Jobs wait for connectivity, retry with backoff, and resume after ordinary process death or device reboot. Android force-stop pauses scheduled work until the app is opened again. Folder membership is derived only from the selected folder; the filename is used only for automatic PBR map-role classification. The GitHub catalogue stores folder names, stable ImageKit file IDs, URLs, map roles, dimensions and SHA-256 checksums.

Textured generation sends selected synced texture IDs to the gateway. GitHub Actions reads the catalogue, downloads the original ImageKit files directly, verifies SHA-256 and size limits, and mounts them read-only into the isolated worker. Texture image bytes are transferred directly between Android, ImageKit and the GitHub Actions worker; Render handles only authentication and catalogue synchronization.

## Generation flow

Ordinary generation remains:

1. Android submits the script to Render `POST /v1/jobs`.
2. Render dispatches `.github/workflows/generate-asset.yml` on `main` with the script as workflow input.
3. GitHub Actions runs the isolated HallsForge worker and produces the GLB.
4. Render retrieves the artifact and streams it back to Android.

The worker does not receive database credentials.
