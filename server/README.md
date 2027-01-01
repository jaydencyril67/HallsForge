# HallsForge generation gateway and isolated worker

The Android client talks to the FastAPI service in `gateway/`. The gateway keeps the GitHub Actions credential server-side, dispatches `.github/workflows/generate-asset.yml`, reads workflow status and diagnostics, and returns the generated GLB. The Android APK never receives a GitHub token.

## Deploy on Render

Create a **Web Service** directly in the Render Dashboard. Do not use a Blueprint; this repository intentionally does not contain `render.yaml`.

Configure the service:

- Repository: `jaydencyril67/HallsForge`
- Branch: `main`
- Runtime: **Docker**
- Dockerfile path: `server/gateway/Dockerfile`
- Docker build context: repository root (`.`)
- Health check path: `/health`
- Instance type: **Free**
- Region: Frankfurt (or the closest available region)

Add these environment variables in the Render service settings:

- `HALLSFORGE_GITHUB_TOKEN`: fine-grained GitHub token restricted to this repository with **Actions: Read and write** permission.
- `HALLSFORGE_REPOSITORY`: `jaydencyril67/HallsForge`.
- `HALLSFORGE_PER_CLIENT_HOURLY_LIMIT`: `5`.
- `HALLSFORGE_PER_CLIENT_DAILY_LIMIT`: `20`.
- `HALLSFORGE_GLOBAL_HOURLY_LIMIT`: `30`.
- `HALLSFORGE_GLOBAL_DAILY_LIMIT`: `100`.

Render injects `PORT`, which the existing Dockerfile uses automatically. The Android app defaults to `https://hallsforge-gateway.onrender.com`; if the service receives another hostname, update it in the app's Service Settings. Never put the GitHub token in the APK, client source or generation script.

## Local gateway

From the repository root:

```sh
python -m pip install -r server/gateway/requirements.txt
export HALLSFORGE_GITHUB_TOKEN=your_server_side_token
uvicorn app:app --app-dir server/gateway --host 127.0.0.1 --port 8000
```

Check `/health` for service and credential configuration.

## Isolated generation worker

`worker/Dockerfile` builds the runtime image executed by GitHub Actions. Scripts run in a disposable, non-root container with networking disabled, a read-only root filesystem, resource limits and restricted Linux capabilities. Scripts must export `output.glb`; the workflow validates the GLB and limits generated assets to 50 MB.


## Supabase Asset Library

The library runs through this existing gateway. It does not add another hosting service.

1. Create a Supabase project.
2. Open **SQL Editor** in the Supabase Dashboard.
3. Run the complete contents of `supabase/hallsforge_library.sql` from the repository. This creates `public.hallsforge_library_scripts`, enables row-level security, grants table access only to the server-side `service_role`, and inserts five starter scripts for engine `0.12.0`.
4. In the Render dashboard, open the existing HallsForge gateway Web Service and add:
   - `SUPABASE_URL`: the Project URL shown in Supabase Project Settings → API.
   - `SUPABASE_SECRET_KEY` (preferred): create/copy a server-side secret key beginning `sb_secret_` in Supabase Settings → API Keys. A legacy `SUPABASE_SERVICE_ROLE_KEY` is also supported. Never put either key in the APK, send it to users, or commit it to the repository.
   - `HALLSFORGE_LIBRARY_ADMIN_TOKEN`: optional, but recommended if managing scripts through the protected gateway API. Generate a strong value locally with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
5. Save the Render environment variables and allow the existing service to restart. No new Render service is required.

The Android Asset Library uses:

- `GET /v1/library/scripts` — published catalogue metadata for engine `0.12.0`.
- `GET /v1/library/scripts/{slug}` — the full published script selected by the user.

The gateway also provides optional administrator endpoints protected by
`Authorization: Bearer <HALLSFORGE_LIBRARY_ADMIN_TOKEN>`:

- `GET /v1/admin/library/scripts` — list published and unpublished entries.
- `POST /v1/admin/library/scripts` — create an entry.
- `PUT /v1/admin/library/scripts/{slug}` — update entry fields or script source.
- `DELETE /v1/admin/library/scripts/{slug}` — permanently delete an entry.

For everyday management, the simplest route is Supabase Dashboard → Table Editor →
`hallsforge_library_scripts`. Create a row, edit its `script`, set `published` to
`true`, or unpublish/delete it. Script edits increment the database `version`
automatically. The Android catalogue refreshes from the gateway and does not need
an APK update for content changes.

Scripts must target the engine version recorded in `engine_version`. Entries for
other engine versions are intentionally hidden from this app build. Each script
must export `output.glb`; the existing isolated worker still validates the GLB and
runs scripts with networking disabled and resource limits applied.

If the table has not been created or the Render credentials are missing, library
requests return a clear configuration error. The custom script editor and existing
generation path remain usable independently of Supabase.
