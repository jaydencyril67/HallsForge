# HallsForge generation gateway and isolated worker

The Android client talks to the FastAPI service in `gateway/`. The gateway keeps the GitHub Actions credential server-side, dispatches generation workflows, reads workflow status and streams generated GLBs. The Android APK never receives a GitHub token.

## Deploy on Render

Use the existing Render Web Service with Docker, Dockerfile `server/gateway/Dockerfile`, repository-root build context, and health check `/health`.

Required environment variables:
- `HALLSFORGE_GITHUB_TOKEN`: fine-grained GitHub token restricted to this repository with Actions read/write. The gateway also reads the checked-out GitHub script catalogue and source files included in the Render image; it does not need GitHub Contents write permission.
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

## Temporary Texture Bundle Storage

Supabase PostgreSQL remains in use only for the temporary texture-bundle delivery path at this stage. The gateway uses the server-side `DATABASE_URL` connection string to store short-lived uploaded ZIP bundles for generation jobs. Texture bundle capability tokens are not stored in the Android app beyond the active request and the texture bundle expires automatically.

Do not remove `DATABASE_URL` or the texture-bundle table until the separate ImageKit.io texture-storage migration is implemented and verified. The old script-library table is no longer read or written by the gateway; existing rows are left untouched as a migration safety measure.

## Generation flow

Ordinary generation remains:

1. Android submits the script to Render `POST /v1/jobs`.
2. Render dispatches `.github/workflows/generate-asset.yml` on `main` with the script as workflow input.
3. GitHub Actions runs the isolated HallsForge worker and produces the GLB.
4. Render retrieves the artifact and streams it back to Android.

The worker does not receive database credentials.
