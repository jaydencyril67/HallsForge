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
