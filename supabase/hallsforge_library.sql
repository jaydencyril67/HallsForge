-- HallsForge temporary texture-bundle storage.
-- The Script Library is now source-controlled in server/gateway/default_scripts/.
-- Existing hallsforge_library_scripts rows are intentionally left untouched; this file
-- no longer creates, seeds, or manages the retired administrator-backed script catalogue.

-- Short-lived texture bundles uploaded by the Android client for one
-- generation run. The bearer capability is stored only as a SHA-256 digest.
-- The gateway deletes expired rows during uploads and rejects expired reads.
create table if not exists public.hallsforge_texture_bundles (
    bundle_id text primary key check (bundle_id ~ '^[0-9a-f]{32}$'),
    token_hash text not null check (token_hash ~ '^[0-9a-f]{64}$'),
    archive_sha256 text not null check (archive_sha256 ~ '^[0-9a-f]{64}$'),
    archive bytea not null check (octet_length(archive) between 1 and 41943040),
    client_hash text,
    created_at timestamptz not null default now(),
    expires_at timestamptz not null
);

create index if not exists hallsforge_texture_bundles_expiry_idx
    on public.hallsforge_texture_bundles (expires_at);
create index if not exists hallsforge_texture_bundles_client_created_idx
    on public.hallsforge_texture_bundles (client_hash, created_at desc);

alter table public.hallsforge_texture_bundles enable row level security;
revoke all on table public.hallsforge_texture_bundles from anon, authenticated;
grant select, insert, update, delete on public.hallsforge_texture_bundles to service_role;
