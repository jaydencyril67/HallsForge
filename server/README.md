# HallsForge GitHub Actions worker

This directory contains the isolated Docker worker used by the `generate-asset.yml` GitHub Actions workflow. The Android app dispatches that workflow directly, monitors its run, and downloads the generated GLB artifact. There is no separately hosted generation API.

## Worker image

`worker/Dockerfile` builds the runtime image used for script execution. The workflow builds this image as part of each generation job, so no persistent API server or Docker host needs to be deployed.

For a local image build from the repository root:

```sh
docker build -f server/worker/Dockerfile -t hallsforge-worker:0.1.0 .
```

The worker executes user scripts in a disposable, non-root container with networking disabled, a read-only root filesystem, resource limits, and restricted Linux capabilities. Scripts must export `output.glb`; the workflow validates and uploads the result as a short-lived Actions artifact.

## Optional ChatGPT gateway

The optional remote MCP gateway lives in `server/mcp/`. It is a separate web
service that dispatches the same `generate-asset.yml` workflow used by the APK.
It does not replace the worker image or create a second script-execution path.
The gateway uses Auth0 OAuth for user identity and keeps its GitHub Actions token
in the deployment host's private environment.

See [server/mcp/README.md](mcp/README.md) for its tools, security model, and
Render deployment configuration. The Android app remains independent of this
gateway.
