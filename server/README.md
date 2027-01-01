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
- `HALLSFORGE_LIBRARY_ADMIN_TOKEN`: optional, recommended only if using the protected administrator endpoints. Generate a strong token locally; never share it in chat.

No `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, service-role API key, Supabase Storage, or extra hosting service is needed by this implementation.

Run the complete `supabase/hallsforge_library.sql` once in Supabase Dashboard → SQL Editor. It creates the table, enables RLS, grants database access to the Supabase service role used by the database connection, and inserts five starter catalogue rows. Re-running it will not overwrite existing script edits.

Public Android endpoints:
- `GET /v1/library/scripts` — published metadata compatible with engine 0.12.0.
- `GET /v1/library/scripts/{slug}` — selected published script source.

Optional administrator endpoints use `Authorization: Bearer <HALLSFORGE_LIBRARY_ADMIN_TOKEN>`:
- `GET /v1/admin/library/scripts`
- `POST /v1/admin/library/scripts`
- `PUT /v1/admin/library/scripts/{slug}`
- `DELETE /v1/admin/library/scripts/{slug}`

You can also manage rows in Supabase Table Editor. Publish by setting `published` to true; edits increment the script version automatically. The Android catalogue refreshes through the gateway, so content updates do not require an APK update.

The library requires the SQL table to exist before its endpoints can return scripts. The generation worker remains isolated and does not receive database credentials.
