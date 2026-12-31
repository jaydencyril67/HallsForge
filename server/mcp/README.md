# HallsForge remote MCP gateway

This service connects ChatGPT to the existing HallsForge generator. It does not
replace the Android app, the HallsForge engine, or the GitHub Actions worker.

## Request flow

1. ChatGPT authenticates to this MCP server using OAuth 2.1 through Auth0.
2. `generate_asset` checks the user's `generate:write` permission and dispatches
   `.github/workflows/generate-asset.yml` on `main`.
3. GitHub Actions runs the supplied script in the existing restricted,
   network-disabled Docker worker.
4. `get_generation_status` reads the workflow run and its individual steps.
5. `get_generation_error` retrieves the failed job logs, including the script
   traceback.
6. `get_generation_result` retrieves the successful GLB artifact and returns a
   signed, 15-minute download URL.

The Android APK remains on its current direct-to-GitHub Actions flow. The gateway
does not store the GitHub token in ChatGPT or in the APK. Generation references
are signed, bound to the authenticated Auth0 subject, and expire after 30 days.
No database or persistent disk is required.

## Tools exposed

| Tool | Permission | Purpose |
| --- | --- | --- |
| `generate_asset(script)` | `generate:write` | Dispatch a generation |
| `get_generation_status(generation_id)` | `generate:read` | Read run and step status |
| `get_generation_error(generation_id)` | `generate:read` | Read relevant failure logs |
| `get_generation_result(generation_id)` | `generate:read` | Retrieve a signed GLB download link |

Treat `generation_id` as a private capability. Do not post it publicly or share
it with another account.

## Required environment variables

- `PUBLIC_BASE_URL`: the public HTTPS origin of the deployed service, with no
  trailing slash (for example, `https://hallsforge-mcp.onrender.com`).
- `AUTH0_DOMAIN`: your Auth0 tenant domain, without the scheme.
- `AUTH0_AUDIENCE`: the API identifier configured in Auth0 (recommended:
  `https://hallsforge-mcp`).
- `GITHUB_TOKEN`: a fine-grained token restricted to
  `jaydencyril67/HallsForge`, with Actions read and write access.
- `HALLSFORGE_SIGNING_SECRET`: a long random secret used to sign generation
  references and short-lived download URLs.
- `GITHUB_REPOSITORY`, `GITHUB_WORKFLOW_FILE`, and `GITHUB_WORKFLOW_REF`
  default to the HallsForge repository, `generate-asset.yml`, and `main`.

Never commit real values to this repository or paste tokens into ChatGPT.

## Auth0 setup

Create an Auth0 API for HallsForge:

1. Set its Identifier to `https://hallsforge-mcp` (or use the exact value you
   later set as `AUTH0_AUDIENCE`).
2. Enable RBAC and enable adding permissions to the access token.
3. Add the permissions `generate:read` and `generate:write`.
4. Create or select an application that supports Authorization Code with PKCE.
5. Configure the ChatGPT callback URL exactly as shown by ChatGPT when adding
   the custom MCP server. Do not guess the callback URL.
6. Authorize the application for the HallsForge API and both permissions.

The gateway validates Auth0 access-token signatures using the tenant JWKS and
checks issuer, audience, expiry, subject, and permissions on each MCP request.
The public OAuth protected-resource metadata endpoint is
`/.well-known/oauth-protected-resource`; the MCP endpoint is `/mcp`.

## Deploy on Render

The repository-root `render.yaml` defines a Docker web service whose root
directory is only `server/mcp`. The gateway does not deploy the Android project
or run the HallsForge worker as a persistent service.

1. Connect the existing `jaydencyril67/HallsForge` repository to Render.
2. Create the service from the repository's Blueprint using `render.yaml`.
3. Add the Auth0 values and fine-grained GitHub token as private environment
   variables in the Render dashboard.
4. Set `PUBLIC_BASE_URL` to the exact HTTPS service origin Render assigns.
5. Generate a strong random `HALLSFORGE_SIGNING_SECRET` and store it only in
   Render's environment settings.
6. Wait for the deployment to become healthy. Check `/health` and then
   `/.well-known/oauth-protected-resource`.

The free Render service may sleep when idle, so the first request after inactivity
can take longer. Do not expect the gateway to keep an always-on live connection
while the free service is asleep.

## Local development

From `server/mcp`:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export PUBLIC_BASE_URL=http://localhost:10000
export AUTH0_DOMAIN=YOUR_AUTH0_TENANT
export AUTH0_AUDIENCE=https://hallsforge-mcp
export GITHUB_TOKEN=YOUR_FINE_GRAINED_GITHUB_TOKEN
export HALLSFORGE_SIGNING_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uvicorn app:app --host 127.0.0.1 --port 10000
```

The MCP transport uses Streamable HTTP. For ChatGPT, use the public endpoint
`https://YOUR-SERVICE/mcp` and configure OAuth when adding the custom MCP server.
