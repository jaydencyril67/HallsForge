# HallsForge generation gateway and isolated worker

The Android client talks to the FastAPI service in `gateway/`. The gateway keeps the GitHub Actions credential server-side, dispatches `.github/workflows/generate-asset.yml`, reads workflow status and diagnostics, and returns the generated GLB. The Android APK never receives a GitHub token.

## Deploy on Render

Deploy the root `render.yaml` blueprint. Configure these environment variables:

- `HALLSFORGE_GITHUB_TOKEN`: fine-grained GitHub token restricted to `jaydencyril67/HallsForge` with repository **Actions: Read and write** permission.
- `HALLSFORGE_REPOSITORY`: defaults to `jaydencyril67/HallsForge`.

The blueprint creates `hallsforge-gateway`, matching the Android app's default URL `https://hallsforge-gateway.onrender.com`. The URL can be changed in Service Settings. Never put the GitHub token in the APK, client source or generation script.

The gateway currently limits submissions to five per network address per hour using in-memory state. This is a starting safeguard, not production-grade abuse prevention. Keep public rollout restricted until persistent rate limiting, account-level quotas, monitoring and operational alerts are implemented.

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
