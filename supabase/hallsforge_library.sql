-- HallsForge remote asset-script library.
-- Run this file once in Supabase Dashboard > SQL Editor.
-- The Render gateway uses SUPABASE_SERVICE_ROLE_KEY; never put that key in the APK.

create table if not exists public.hallsforge_library_scripts (
    id uuid primary key default gen_random_uuid(),
    slug text not null unique
        check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    name text not null check (char_length(name) between 1 and 80),
    category text not null check (char_length(category) between 1 and 50),
    description text not null default '',
    script text not null check (octet_length(script) between 1 and 49152),
    engine_version text not null default '0.12.0',
    version integer not null default 1 check (version >= 1),
    published boolean not null default false,
    sort_order integer not null default 0,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists hallsforge_library_published_engine_order_idx
    on public.hallsforge_library_scripts (published, engine_version, sort_order, name);

create or replace function public.hallsforge_library_scripts_touch()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    if new.script is distinct from old.script then
        new.version = old.version + 1;
    else
        new.version = old.version;
    end if;
    return new;
end;
$$;

drop trigger if exists hallsforge_library_scripts_touch_trigger
    on public.hallsforge_library_scripts;

create trigger hallsforge_library_scripts_touch_trigger
before update on public.hallsforge_library_scripts
for each row execute function public.hallsforge_library_scripts_touch();

alter table public.hallsforge_library_scripts enable row level security;
revoke all on table public.hallsforge_library_scripts from anon, authenticated;
grant select, insert, update, delete on table public.hallsforge_library_scripts to service_role;

-- Starter catalogue. Re-running this file will not overwrite your edits.
insert into public.hallsforge_library_scripts
    (slug, name, category, description, script, engine_version, published, sort_order)
values
(
    'ornate-panel-door',
    'Ornate Panel Door',
    'Architecture',
    'A component-based panel door with real recessed geometry and UV coordinates.',
    $script$from hallsforge import build_asset, export_scene_glb

door = build_asset("door", panel_rows=2, panel_columns=1)
export_scene_glb(door, "output.glb")$script$,
    '0.12.0', true, 10
),
(
    'framed-window',
    'Framed Window',
    'Architecture',
    'A framed window with vertical and horizontal mullions built as separate mesh components.',
    $script$from hallsforge import build_asset, export_scene_glb

window = build_asset("window", vertical_mullions=2, horizontal_mullions=1)
export_scene_glb(window, "output.glb")$script$,
    '0.12.0', true, 20
),
(
    'modern-staircase',
    'Modern Staircase',
    'Architecture',
    'A configurable staircase with twelve steps and supporting rails.',
    $script$from hallsforge import build_asset, export_scene_glb

stairs = build_asset("staircase", step_count=12, include_rails=True)
export_scene_glb(stairs, "output.glb")$script$,
    '0.12.0', true, 30
),
(
    'studio-table',
    'Studio Table',
    'Furniture',
    'A clean furniture base model with a wide top and four supports.',
    $script$from hallsforge import build_asset, export_scene_glb

table = build_asset("table", width=1.6, depth=0.9)
export_scene_glb(table, "output.glb")$script$,
    '0.12.0', true, 40
),
(
    'spur-gear',
    'Spur Gear',
    'Industrial',
    'A geometry-first spur gear block-out with twenty-four teeth.',
    $script$from hallsforge import build_asset, export_scene_glb

gear = build_asset("gear", teeth=24, root_radius=0.3)
export_scene_glb(gear, "output.glb")$script$,
    '0.12.0', true, 50
)
on conflict (slug) do nothing;
