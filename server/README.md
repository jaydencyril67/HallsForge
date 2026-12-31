# Legacy HallsForge FastAPI Generation Service

This optional API implementation is retained for compatibility and development experiments. **The current Android APK does not connect to this service.** The APK dispatches GitHub Actions jobs and downloads their GLB artifacts directly, so this service does not need to be deployed to use HallsForge on Android.

The API can still accept HallsForge Python scripts, execute them in a disposable restricted Docker worker, validate the GLB output, and make the result available for download.

## Script contract

A submitted script imports the installed HallsForge package and must export its final asset to the exact filename `output.glb` in the working directory:

```python
from hallsforge import Mesh, export_glb

mesh = Mesh.cube(size=(2.0, 1.0, 1.0))
export_glb(mesh, "output.glb", name="My First HallsForge Asset")
```

The worker checks the GLB structure. The maximum script size is 64 KB and the maximum generated asset size is 50 MB.

## Build and run

Run these commands on a Linux server with Docker Engine and the Docker Compose plugin installed. Set the data path to an absolute path on that same Docker host:

```sh
cd server
cp .env.example .env
mkdir -p data
export HALLSFORGE_DATA_HOST_PATH="$(pwd)/data"
# Edit .env and replace HALLSFORGE_API_TOKEN with a long random secret.
docker compose --profile build-only build worker-image
docker compose build api
docker compose up -d api
```

The API listens on `127.0.0.1:8080`. Put it behind HTTPS using a trusted reverse proxy before connecting an Android device. Do not expose port 8080 directly to the public internet.

## API

All endpoints except health require `Authorization: Bearer <token>`.

- `GET /v1/health` — service health.
- `POST /v1/generations` — JSON body `{"script":"..."}`; returns a generation ID.
- `GET /v1/generations/{id}` — queued/running/completed/failed status, stage, progress and logs.
- `GET /v1/generations/{id}/asset` — downloads the generated GLB after completion.

Progress is stage-based because the current geometry engine does not expose internal per-operation telemetry. The Android app animates a shimmer while the job is active and displays server stages.

## Isolation and current deployment limits

Every script runs in a separate non-root worker container with networking disabled, a read-only root filesystem, a 1 GB memory limit, one CPU quota, a PID limit, dropped Linux capabilities and a 64 MB temporary filesystem. The API only mounts that job's output directory into the worker. Keep Docker and the host patched.

The initial API keeps active job metadata in memory, so restarting the API loses the in-memory status index. Completed GLB files remain in the data directory. This is a first deployable vertical slice, not yet a multi-node queue or multi-user account system. Use HTTPS, keep the bearer token private, and restrict server access. The API's Docker socket access is powerful; run it only on a server dedicated to this service.
