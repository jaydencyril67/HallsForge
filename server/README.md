# HallsForge generation gateway and isolated worker

The Android client talks to the FastAPI service in `gateway/`. The gateway keeps the GitHub Actions credential server-side, dispatches generation workflows, reads workflow status and streams generated GLBs. The Android APK never receives a GitHub token.

## Deploy on Render

Use the existing Render Web Service with Docker, Dockerfile `server/gateway/Dockerfile`, repository-root build context, and health check `/health`.

Required environment variables:
- `HALLSFORGE_GITHUB_TOKEN`: fine-grained GitHub token restricted to this repository with Actions read/write.
- `HALLSFORGE_REPOSITORY`: `jaydencyril67/HallsForge`.
- Existing `HALLSFORGE_*_LIMIT` values as needed.

Render injects `PORT`; the Dockerfile uses it automatically.

## Supabase PostgreSQL Asset Library

The gateway now connects directly to Supabase PostgreSQL using **one Render environment variable**:

- `DATABASE_URL`: paste the PostgreSQL connection string from Supabase → Connect → Connection string. Keep it server-side in Render only. Use the Supabase pooler connection string if the direct host is not reachable from Render.
- `HALLSFORGE_ADMIN_1_TOKEN`: private token for the first administrator.
- `HALLSFORGE_ADMIN_1_NAME`: optional display name for administrator 1.
- `HALLSFORGE_ADMIN_2_TOKEN`: a different private token for the second administrator.
- `HALLSFORGE_ADMIN_2_NAME`: optional display name for administrator 2.

Generate two different high-entropy tokens locally and add them as separate Render environment variables. Do not put either token in source control or share them in chat. Only `HALLSFORGE_ADMIN_1_TOKEN` and `HALLSFORGE_ADMIN_2_TOKEN` are accepted; there is no legacy single-token fallback.

No `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, service-role API key, Supabase Storage, or extra hosting service is needed by this implementation.

Run `supabase/hallsforge_library.sql` in Supabase Dashboard → SQL Editor. It creates the table when needed, enables RLS, grants database access to the Supabase service role, inserts the starter catalogue, and promotes the known built-in script compatibility markers from 0.12.0, 0.13.0 and 0.14.0 to 0.15.0 without overwriting their source. The gateway also performs this marker migration on startup. The gateway also ships the **Forge Door** default script and inserts it automatically on startup when its `forge-door` slug is missing; it never overwrites an existing library edit. Re-running the SQL seed does not overwrite existing script edits.

Public Android endpoints:
- `GET /v1/library/scripts` — published metadata compatible with engine 0.15.0.
- `GET /v1/library/scripts/{slug}` — selected published script source.

The Android **Admin Studio** authenticates either administrator through `POST /v1/admin/session` using a Bearer token. The private workspace supports:
- creating unpublished drafts;
- editing and deleting existing scripts;
- publishing compatible scripts to the public catalogue;
- testing scripts through the existing isolated generation workflow and inspecting the resulting GLB in the app's 3D viewer.

Both administrators have equal publishing permissions. Tokens are held in Android app memory for the current session only; they are never stored in Supabase or sent to the generation worker. The gateway endpoints are:
- `POST /v1/admin/session`
- `GET /v1/admin/library/scripts`
- `POST /v1/admin/library/scripts`
- `PUT /v1/admin/library/scripts/{slug}`
- `DELETE /v1/admin/library/scripts/{slug}`

You can also manage rows in Supabase Table Editor. Publish by setting `published` to true; edits increment the script version automatically. The Android catalogue refreshes through the gateway, so content updates do not require an APK update.

The library requires the SQL table to exist before its endpoints can return scripts. The generation worker remains isolated and does not receive database credentials.
