-- HallsForge remote asset-script library.
-- Run in Supabase Dashboard > SQL Editor. Safe to re-run for engine compatibility migrations.
-- The Render gateway connects with its server-side DATABASE_URL. Never put it in the APK.

create table if not exists public.hallsforge_library_scripts (
    id uuid primary key default gen_random_uuid(),
    slug text not null unique check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    name text not null check (char_length(name) between 1 and 80),
    category text not null check (char_length(category) between 1 and 50),
    description text not null default '',
    script text not null check (octet_length(script) between 1 and 49152),
    engine_version text not null default '0.20.0',
    version integer not null default 1 check (version >= 1),
    published boolean not null default false,
    sort_order integer not null default 0,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

alter table public.hallsforge_library_scripts
    alter column engine_version set default '0.20.0';

-- Keep shipped starter assets visible after engine upgrades. Only the six
-- known built-in slugs are promoted; administrator-created scripts are untouched.
update public.hallsforge_library_scripts
set engine_version = '0.20.0'
where slug in ('ornate-panel-door','framed-window','modern-staircase',
              'studio-table','spur-gear','forge-door')
  and engine_version in ('0.12.0','0.13.0','0.14.0','0.15.0','0.16.0','0.17.0','0.18.0','0.19.0');

create index if not exists hallsforge_library_published_engine_order_idx
    on public.hallsforge_library_scripts (published, engine_version, sort_order, name);

create or replace function public.hallsforge_library_scripts_touch()
returns trigger language plpgsql as $$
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

drop trigger if exists hallsforge_library_scripts_touch_trigger on public.hallsforge_library_scripts;
create trigger hallsforge_library_scripts_touch_trigger
before update on public.hallsforge_library_scripts
for each row execute function public.hallsforge_library_scripts_touch();

alter table public.hallsforge_library_scripts enable row level security;
revoke all on table public.hallsforge_library_scripts from anon, authenticated;
grant select, insert, update, delete on public.hallsforge_library_scripts to service_role;

insert into public.hallsforge_library_scripts
    (slug, name, category, description, script, engine_version, published, sort_order)
values
('ornate-panel-door','Ornate Panel Door','Architecture','A component-based panel door with real recessed geometry and UV coordinates.',
$script$from hallsforge import build_asset, export_scene_glb
door = build_asset("door", panel_rows=2, panel_columns=1)
export_scene_glb(door, "output.glb")$script$,'0.20.0',true,10),
('framed-window','Framed Window','Architecture','A framed window with vertical and horizontal mullions built as separate mesh components.',
$script$from hallsforge import build_asset, export_scene_glb
window = build_asset("window", vertical_mullions=2, horizontal_mullions=1)
export_scene_glb(window, "output.glb")$script$,'0.20.0',true,20),
('modern-staircase','Modern Staircase','Architecture','A configurable staircase with twelve steps and supporting rails.',
$script$from hallsforge import build_asset, export_scene_glb
stairs = build_asset("staircase", step_count=12, include_rails=True)
export_scene_glb(stairs, "output.glb")$script$,'0.20.0',true,30),
('studio-table','Studio Table','Furniture','A clean furniture base model with a wide top and four supports.',
$script$from hallsforge import build_asset, export_scene_glb
table = build_asset("table", width=1.6, depth=0.9)
export_scene_glb(table, "output.glb")$script$,'0.20.0',true,40),
('spur-gear','Spur Gear','Industrial','A geometry-first spur gear block-out with twenty-four teeth.',
$script$from hallsforge import build_asset, export_scene_glb
gear = build_asset("gear", teeth=24, root_radius=0.3)
export_scene_glb(gear, "output.glb")$script$,'0.20.0',true,50),
('forge-door','Forge Door','Architecture','A precision-sculpted double-leaf architectural door with deep panel joinery, rounded moulding profiles, detailed hinges, cross-recessed fasteners, latch and shoot-bolt hardware, compression seals, and UV-mapped physical geometry.',
$script$
"""Forge Door — slim dual-leaf architectural entrance for HallsForge 0.15.0.

A matched pair of independent, slim door leaves inside a fully modelled frame.
The design uses layered casing, recessed and raised panels, precision beads,
subtle fluting, a centre astragal, paired lever hardware and real hinges.
All detail is mesh geometry with UV coordinates: no image textures, materials,
or PBR payloads are authored by this script.
"""
from __future__ import annotations

import math
from functools import lru_cache
import numpy as np

from hallsforge import (
    BezierCurve,
    GeometryError,
    Mesh,
    Scene,
    SceneNode,
    SculptLayerStack,
    compose_transform,
    cylinder,
    export_scene_glb,
    polish_mesh,
    plane,
    remesh_adaptive,
    surface_dents,
    surface_grooves,
    surface_relief,
    sweep,
    torus,
    unwrap_uv,
    uv_sphere,
)

# Overall dimensions in metres. The two leaves are independently modelled.
OPENING_WIDTH = 1.34
HEIGHT = 2.28
LEAF_GAP = 0.012
LEAF_WIDTH = (OPENING_WIDTH - LEAF_GAP) / 2.0
LEAF_CENTRES = (-((LEAF_WIDTH + LEAF_GAP) / 2.0),
                 (LEAF_WIDTH + LEAF_GAP) / 2.0)
LEAF_THICKNESS = 0.058
HALF_THICKNESS = LEAF_THICKNESS / 2.0
FRAME_WIDTH = 0.115
FRAME_DEPTH = 0.155
FRAME_OUTER_WIDTH = OPENING_WIDTH + FRAME_WIDTH * 2.0
FRAME_HEIGHT = HEIGHT + 0.13
FRONT = -1
BACK = 1

scene = Scene("HallsForge Forge Door | Slim Double Leaf Architectural Entry", share_identical_meshes=True)


def _finish_component_surface(name, mesh):
    """Finish the principal wood surfaces and machine screw recesses efficiently.

    Bevelled mouldings, swept handles, hinge barrels, pins and other fittings
    already have their real cross-section geometry. Applying a dense sculpt
    pass to every tiny part was redundant and multiplied asset-build time.
    Broad structural wood surfaces keep physical grain and shallow wear;
    screw heads retain their cross-recess machining.
    """
    label = name.casefold()
    if "sculpted field" in label:
        return mesh

    screw_head = "screw" in label
    primary_surface = any(token in label for token in (
        "structural core", "frame jamb", "frame lintel",
    ))
    if not (screw_head or primary_surface):
        return mesh

    dimensions = np.ptp(mesh.vertices, axis=0)
    diagonal = float(np.linalg.norm(dimensions))
    if diagonal < 1e-6:
        return mesh
    seed = sum((index + 1) * ord(character)
               for index, character in enumerate(name)) % 1000003

    if screw_head:
        # Keep the cross-drive recess, but avoid noise displacement on the
        # already segmented screw head and shaft.
        slot_spacing = max(0.0075, min(0.011, diagonal * 0.75))
        slot_width = min(0.0018, slot_spacing * 0.20)
        slot_depth = min(0.0011, max(0.00035, diagonal * 0.09))
        for direction in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)):
            mesh = surface_grooves(
                mesh, spacing=slot_spacing, width=slot_width,
                depth=slot_depth, direction=direction,
                preserve_boundary=False, max_vertices=2400,
            )
        return mesh

    # Only broad structural members need additional surface tessellation.
    # The smaller raised rails, beads and mouldings retain their bevelled,
    # separately-authored geometry without an expensive remesh/surface pass.
    groove_spacing = max(0.018, min(0.105, diagonal * 0.055))
    if diagonal >= 0.20:
        target_edge = max(0.028, min(0.050, diagonal / 46.0))
        try:
            mesh = remesh_adaptive(
                mesh, target_edge, max_iterations=5,
                max_vertices=2400, transfer_attributes=True,
            )
        except GeometryError:
            # Preserve the finished source mesh if a thin member cannot refine.
            pass

    amplitude = min(0.00072, max(0.00016, diagonal * 0.00030))
    wavelength = max(0.018, min(0.085, diagonal * 0.055))
    mesh = surface_relief(
        mesh, amplitude=amplitude, wavelength=wavelength,
        octaves=4, persistence=0.48, seed=seed,
        preserve_boundary=False, max_vertices=9000,
    )
    grain_width = min(0.010, max(0.0025, diagonal * 0.0045))
    grain_depth = min(0.0008, max(0.00022, diagonal * 0.00038))
    grain_axis = (1.0, 0.0, 0.0) if dimensions[2] >= dimensions[0] else (0.0, 0.0, 1.0)
    mesh = surface_grooves(
        mesh, spacing=groove_spacing,
        width=min(grain_width, groove_spacing * 0.22),
        depth=grain_depth, direction=grain_axis,
        preserve_boundary=False, max_vertices=9000,
    )
    if diagonal > 0.20:
        x0, y0, z0 = mesh.bounds[0]
        x1, y1, z1 = mesh.bounds[1]
        radius = max(0.018, min(0.055, diagonal * 0.025))
        mesh = surface_dents(
            mesh,
            centers=(
                (x0 + (x1-x0)*0.28, y0, z0 + (z1-z0)*0.31),
                (x1 - (x1-x0)*0.28, y1, z0 + (z1-z0)*0.69),
            ),
            radii=(radius, radius*0.82), depths=(0.00038, 0.00028),
            preserve_boundary=False, max_vertices=9000,
        )
    return mesh

def add_mesh(name, mesh, position=(0.0, 0.0, 0.0),
             rotation=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), *,
             map_uv=True):
    mesh = _finish_component_surface(name, mesh)
    if map_uv and mesh.corner_uvs is None and mesh.uvs is None:
        mesh = unwrap_uv(mesh, padding=0.025)
    node = SceneNode(
        name,
        mesh,
        compose_transform(
            translation=position,
            rotation=rotation,
            scale=scale,
        ),
    )
    scene.add(node)
    return node


@lru_cache(maxsize=256)
def _cached_box_mesh(size, bevel, segments):
    """Reuse identical finished box meshes across the multi-part door."""
    mesh = Mesh.cube(size=size)
    if bevel > 0.0:
        mesh = polish_mesh(
            mesh,
            bevel_ratio=bevel,
            segments=segments,
            sharp_angle_degrees=34.0,
            profile=0.46,
        )
    return unwrap_uv(mesh, padding=0.025)


def add_box(name, size, position, *, rotation=(0.0, 0.0, 0.0),
            bevel=0.012):
    label = name.casefold()
    primary_structure = any(token in label for token in (
        "structural core", "structural frame", "frame jamb",
        "frame lintel", "outer casing",
    ))
    screw_head = "screw" in label
    precision_detail = any(token in label for token in (
        "flute", "bead", "hinge", "escutcheon", "slider",
        "faceplate", "flush bolt", "strike", "latch",
    ))
    # Keep broad structural pieces softly multi-segmented. Repeated trim and
    # hardware dimensions share an identical bevelled, UV-mapped local mesh;
    # this avoids polishing and unwrapping the same geometry hundreds of times.
    bevel_segments = 3 if primary_structure else (1 if precision_detail else 2)
    if screw_head or primary_structure:
        # These pieces receive name-specific sculpting below, so they must keep
        # their own mesh rather than sharing the geometry cache.
        mesh = Mesh.cube(size=size)
        if bevel > 0.0:
            mesh = polish_mesh(
                mesh,
                bevel_ratio=bevel,
                segments=bevel_segments,
                sharp_angle_degrees=34.0,
                profile=0.46,
            )
    else:
        size_key = tuple(float(value) for value in size)
        mesh = _cached_box_mesh(size_key, float(bevel), bevel_segments)
    return add_mesh(name, mesh, position, rotation)


def add_cylinder(name, radius, length, position, *, side_axis=False,
                 axis=None, segments=32, bevel=False):
    mesh = cylinder(radius=radius, height=length, segments=segments)
    if bevel:
        mesh = polish_mesh(mesh, bevel_ratio=0.008, segments=2)
    rotation = (0.0, 0.0, 0.0)
    if side_axis:
        rotation = (-FRONT * math.pi / 2.0, 0.0, 0.0)
    elif axis == "x":
        rotation = (0.0, math.pi / 2.0, 0.0)
    elif axis == "y":
        rotation = (-math.pi / 2.0, 0.0, 0.0)
    elif axis not in (None, "z"):
        raise GeometryError("Cylinder axis must be 'x', 'y', or 'z'.")
    return add_mesh(name, mesh, position, rotation)


def add_front_torus(name, major, minor, position, side):
    mesh = torus(
        major_radius=major,
        minor_radius=minor,
        major_segments=40,
        minor_segments=10,
    )
    return add_mesh(
        name,
        mesh,
        position,
        (-side * math.pi / 2.0, 0.0, 0.0),
    )


def add_swept_curve(name, points, radius, *, sides=14, samples=32,
                    profile_depth=0.72, taper=False):
    """Sweep an oval, optionally tapered cross-section along a curve."""
    curve = BezierCurve(np.asarray(points, dtype=float))
    profile = np.asarray([
        (
            radius * math.cos(2.0 * math.pi * index / sides),
            radius * profile_depth * math.sin(2.0 * math.pi * index / sides),
        )
        for index in range(sides)
    ], dtype=float)
    taper_scale = 1.0
    if taper:
        parameters = np.linspace(0.0, 1.0, samples)
        taper_scale = np.interp(
            parameters, (0.0, 0.10, 0.24, 0.76, 0.91, 1.0),
            (0.62, 0.90, 1.00, 0.98, 0.84, 0.56),
        )
    mesh = sweep(
        profile, curve.sample(samples), cap_ends=True,
        path_samples=samples, generate_uvs=True, scale=taper_scale,
    )
    return add_mesh(name, mesh)


def add_sculpted_field(name, width, height, center_x, center_z, side, seed):
    """Create a true displaced panel field, not a flat decorative texture."""
    detail = plane(width, height, segments=(26, 30))
    sculpt_layers = SculptLayerStack(detail)
    sculpt_layers.add_layer("Pressed panel crown")
    detail = sculpt_layers.sculpt(
        "Pressed panel crown",
        center=(0.0, 0.0, 0.0),
        radius=min(width, height) * 0.48,
        brush="inflate",
        strength=0.00048,
        preserve_boundary=True,
    )
    detail = surface_relief(
        detail,
        amplitude=0.00034,
        wavelength=0.075,
        octaves=3,
        persistence=0.48,
        seed=seed,
        preserve_boundary=True,
        max_vertices=16000,
    )
    detail = surface_grooves(
        detail,
        spacing=0.105,
        width=0.006,
        depth=0.0007,
        direction=(1.0, 0.0, 0.0),
        preserve_boundary=True,
        max_vertices=16000,
    )
    detail = surface_dents(
        detail,
        centers=(
            (-width * 0.28, -height * 0.22, 0.0),
            (width * 0.25, height * 0.24, 0.0),
        ),
        radii=(0.023, 0.018),
        depths=(0.00035, 0.00025),
        preserve_boundary=True,
        max_vertices=16000,
    )
    detail = unwrap_uv(detail, padding=0.025)
    rotation = (
        math.pi / 2.0 if side == FRONT else -math.pi / 2.0,
        0.0,
        0.0,
    )
    y = side * (HALF_THICKNESS + 0.0045)
    return add_mesh(
        name,
        detail,
        (center_x, y, center_z),
        rotation,
        map_uv=False,
    )


def add_panel(leaf_label, panel_label, center_x, center_z, panel_width,
              panel_height, side, seed, *, crest=False):
    side_label = "Front" if side == FRONT else "Rear"
    name = f"{leaf_label} {side_label} {panel_label}"
    half_w = panel_width / 2.0
    half_h = panel_height / 2.0
    rail = 0.034
    trim_depth = 0.026
    trim_y = side * (HALF_THICKNESS + 0.018)
    field_width = panel_width - 2.0 * rail - 0.018
    field_height = panel_height - 2.0 * rail - 0.018

    # Four raised moulding members give the recessed field a real stepped rim.
    add_box(
        name + " outer left moulding",
        (rail, trim_depth, panel_height),
        (center_x - half_w + rail / 2.0, trim_y, center_z),
        bevel=0.055,
    )
    add_box(
        name + " outer right moulding",
        (rail, trim_depth, panel_height),
        (center_x + half_w - rail / 2.0, trim_y, center_z),
        bevel=0.055,
    )
    add_box(
        name + " upper moulding",
        (panel_width - rail * 1.6, trim_depth, rail),
        (center_x, trim_y, center_z + half_h - rail / 2.0),
        bevel=0.055,
    )
    add_box(
        name + " lower moulding",
        (panel_width - rail * 1.6, trim_depth, rail),
        (center_x, trim_y, center_z - half_h + rail / 2.0),
        bevel=0.055,
    )

    # A finer bead sits inside the main moulding and catches the clay lighting.
    bead = 0.010
    bead_y = side * (HALF_THICKNESS + 0.010)
    bead_x = half_w - 0.061
    bead_z = half_h - 0.061
    add_box(
        name + " inner left bead",
        (bead, 0.014, panel_height - 0.12),
        (center_x - bead_x, bead_y, center_z),
        bevel=0.035,
    )
    add_box(
        name + " inner right bead",
        (bead, 0.014, panel_height - 0.12),
        (center_x + bead_x, bead_y, center_z),
        bevel=0.035,
    )
    add_box(
        name + " inner upper bead",
        (panel_width - 0.12, 0.014, bead),
        (center_x, bead_y, center_z + bead_z),
        bevel=0.035,
    )
    add_box(
        name + " inner lower bead",
        (panel_width - 0.12, 0.014, bead),
        (center_x, bead_y, center_z - bead_z),
        bevel=0.035,
    )

    add_sculpted_field(
        name + " recessed sculpted field",
        field_width,
        field_height,
        center_x,
        center_z,
        side,
        seed,
    )

    # Continuous rounded cove rolls the panel shoulder into the recessed field.
    cove_y = side * (HALF_THICKNESS + 0.036)
    cove_half_w = field_width * 0.5 - 0.008
    cove_half_h = field_height * 0.5 - 0.008
    cove_paths = (
        ("left", (
            (center_x-cove_half_w, cove_y, center_z-cove_half_h),
            (center_x-cove_half_w-0.003, cove_y+side*0.002, center_z-cove_half_h*0.38),
            (center_x-cove_half_w-0.003, cove_y+side*0.002, center_z+cove_half_h*0.38),
            (center_x-cove_half_w, cove_y, center_z+cove_half_h),
        )),
        ("right", (
            (center_x+cove_half_w, cove_y, center_z-cove_half_h),
            (center_x+cove_half_w+0.003, cove_y+side*0.002, center_z-cove_half_h*0.38),
            (center_x+cove_half_w+0.003, cove_y+side*0.002, center_z+cove_half_h*0.38),
            (center_x+cove_half_w, cove_y, center_z+cove_half_h),
        )),
        ("top", (
            (center_x-cove_half_w, cove_y, center_z+cove_half_h),
            (center_x-cove_half_w*0.38, cove_y+side*0.002, center_z+cove_half_h+0.003),
            (center_x+cove_half_w*0.38, cove_y+side*0.002, center_z+cove_half_h+0.003),
            (center_x+cove_half_w, cove_y, center_z+cove_half_h),
        )),
        ("bottom", (
            (center_x-cove_half_w, cove_y, center_z-cove_half_h),
            (center_x-cove_half_w*0.38, cove_y+side*0.002, center_z-cove_half_h-0.003),
            (center_x+cove_half_w*0.38, cove_y+side*0.002, center_z-cove_half_h-0.003),
            (center_x+cove_half_w, cove_y, center_z-cove_half_h),
        )),
    )
    for edge_name, edge_path in cove_paths:
        add_swept_curve(
            name + " " + edge_name + " rounded inner cove",
            edge_path, 0.0034, sides=14, samples=28, profile_depth=0.68,
        )

    if crest:
        # Fine diamond crest and a small machined ring in the upper field.
        crest_y = side * (HALF_THICKNESS + 0.036)
        add_box(
            name + " diamond crest outer",
            (0.145, 0.018, 0.145),
            (center_x, crest_y, center_z + 0.12),
            rotation=(0.0, math.pi / 4.0, 0.0),
            bevel=0.035,
        )
        add_box(
            name + " diamond crest inner",
            (0.105, 0.014, 0.105),
            (center_x, crest_y + side * 0.014, center_z + 0.12),
            rotation=(0.0, math.pi / 4.0, 0.0),
            bevel=0.025,
        )
        add_front_torus(
            name + " crest machined ring",
            0.035,
            0.0045,
            (center_x, side * (HALF_THICKNESS + 0.052), center_z + 0.12),
            side,
        )
        add_mesh(
            name + " crest centre boss",
            uv_sphere(radius=1.0, segments=20, rings=10),
            (center_x, side * (HALF_THICKNESS + 0.057), center_z + 0.12),
            scale=(0.012, 0.007, 0.012),
        )


def add_face_stiles_and_reeds(leaf_label, center_x, side):
    side_label = "Front" if side == FRONT else "Rear"
    face_y = side * (HALF_THICKNESS + 0.014)
    edge_x = LEAF_WIDTH / 2.0 - 0.041

    for sign, edge_name in ((-1, "outer"), (1, "meeting")):
        x = center_x + sign * edge_x
        add_box(
            f"{leaf_label} {side_label} {edge_name} full-height stile",
            (0.052, 0.022, HEIGHT - 0.12),
            (x, face_y, HEIGHT / 2.0),
            bevel=0.055,
        )
        # Three fine, individually modelled flutes give the stiles a designed
        # architectural rhythm while keeping the leaf itself visually slim.
        for flute_index, offset in enumerate((-0.014, 0.0, 0.014), start=1):
            add_box(
                f"{leaf_label} {side_label} {edge_name} flute {flute_index}",
                (0.0035, 0.009, HEIGHT - 0.34),
                (x + offset, side * (HALF_THICKNESS + 0.027), HEIGHT / 2.0),
                bevel=0.025,
            )


def add_leaf_rails(leaf_label, center_x, side):
    side_label = "Front" if side == FRONT else "Rear"
    y = side * (HALF_THICKNESS + 0.012)
    rail_depth = 0.022
    rail_width = LEAF_WIDTH - 0.10

    for label, z, h in (
        ("top", HEIGHT - 0.105, 0.058),
        ("middle", 1.015, 0.072),
        ("bottom", 0.105, 0.058),
    ):
        add_box(
            f"{leaf_label} {side_label} {label} cross rail",
            (rail_width, rail_depth, h),
            (center_x, y, z),
            bevel=0.055,
        )
        if label != "middle":
            add_box(
                f"{leaf_label} {side_label} {label} rail bead",
                (rail_width - 0.035, 0.010, 0.008),
                (center_x, side * (HALF_THICKNESS + 0.026), z),
                bevel=0.025,
            )


def add_hardware(leaf_label, center_x, side, toward_outer):
    side_label = "Front" if side == FRONT else "Rear"
    handle_x = center_x - toward_outer * 0.168
    handle_z = 1.12
    face_y = side * (HALF_THICKNESS + 0.045)

    add_box(
        f"{leaf_label} {side_label} handle escutcheon",
        (0.094, 0.020, 0.225),
        (handle_x, side * (HALF_THICKNESS + 0.026), handle_z),
        bevel=0.055,
    )
    add_box(
        f"{leaf_label} {side_label} escutcheon inset",
        (0.061, 0.012, 0.177),
        (handle_x, side * (HALF_THICKNESS + 0.039), handle_z),
        bevel=0.045,
    )
    add_cylinder(
        f"{leaf_label} {side_label} lock cylinder",
        0.026,
        0.018,
        (handle_x, side * (HALF_THICKNESS + 0.056), handle_z - 0.060),
        side_axis=True,
        segments=32,
    )
    add_front_torus(
        f"{leaf_label} {side_label} lock bezel",
        0.033,
        0.0045,
        (handle_x, side * (HALF_THICKNESS + 0.067), handle_z - 0.060),
        side,
    )
    add_cylinder(
        f"{leaf_label} {side_label} keyway",
        0.0045,
        0.003,
        (handle_x, side * (HALF_THICKNESS + 0.071), handle_z - 0.060),
        side_axis=True,
        segments=16,
    )

    # A curved, tapered-looking lever with a raised pivot collar.
    add_front_torus(
        f"{leaf_label} {side_label} lever pivot collar",
        0.023,
        0.0045,
        (handle_x, side * (HALF_THICKNESS + 0.070), handle_z + 0.035),
        side,
    )
    lever_y = side * (HALF_THICKNESS + 0.082)
    points = [
        (handle_x, lever_y, handle_z + 0.035),
        (handle_x + toward_outer * 0.025, lever_y + side * 0.008,
         handle_z + 0.050),
        (handle_x + toward_outer * 0.075, lever_y + side * 0.006,
         handle_z + 0.045),
        (handle_x + toward_outer * 0.105, lever_y - side * 0.007,
         handle_z + 0.025),
    ]
    add_swept_curve(
        f"{leaf_label} {side_label} forged curved lever",
        points,
        0.011,
        sides=16,
        samples=36,
        profile_depth=0.66,
        taper=True,
    )

    # Four separate countersunk fasteners make the backplate physically legible.
    for index, (dx, dz) in enumerate((
        (-0.030, -0.087), (0.030, -0.087),
        (-0.030, 0.087), (0.030, 0.087),
    ), start=1):
        add_cylinder(
            f"{leaf_label} {side_label} escutcheon screw {index}",
            0.0045,
            0.003,
            (handle_x + dx, face_y, handle_z + dz),
            side_axis=True,
            segments=16,
        )


def add_hinges(leaf_label, center_x, outer_sign):
    """Build butt hinges with shaped leaves, barrel segments, pins and screws."""
    leaf_edge_x = center_x + outer_sign * LEAF_WIDTH / 2.0
    jamb_x = outer_sign * (OPENING_WIDTH / 2.0 + FRAME_WIDTH / 2.0)
    hinge_x = (leaf_edge_x + jamb_x) / 2.0
    for index, z in enumerate((0.34, 1.13, 1.94), start=1):
        for side in (FRONT, BACK):
            side_label = "Front" if side == FRONT else "Rear"
            leaf_plate_x = leaf_edge_x - outer_sign * 0.020
            add_box(
                f"{leaf_label} {side_label} hinge {index} leaf plate",
                (0.067, 0.012, 0.145),
                (leaf_plate_x, side * (HALF_THICKNESS + 0.007), z),
                bevel=0.035,
            )
            frame_plate_x = jamb_x - outer_sign * 0.020
            add_box(
                f"{leaf_label} {side_label} hinge {index} frame plate",
                (0.067, 0.012, 0.145),
                (frame_plate_x, side * 0.087, z),
                bevel=0.035,
            )
            for plate_label, plate_x, screw_y in (
                ("leaf", leaf_plate_x, side * (HALF_THICKNESS + 0.016)),
                ("frame", frame_plate_x, side * 0.096),
            ):
                for screw_index, (dx, dz) in enumerate((
                    (-0.021, -0.047), (0.021, -0.047),
                    (-0.021, 0.047), (0.021, 0.047),
                ), start=1):
                    add_cylinder(
                        f"{leaf_label} {side_label} hinge {index} {plate_label} plate countersunk screw {screw_index}",
                        0.0052, 0.004,
                        (plate_x + dx, screw_y, z + dz),
                        side_axis=True, segments=20, bevel=True,
                    )
        # Three knuckle segments, a continuous hinge pin and end caps.
        for knuckle_index, offset in enumerate((-0.047, 0.0, 0.047), start=1):
            add_cylinder(
                f"{leaf_label} hinge {index} knuckle {knuckle_index}",
                0.0115, 0.040, (hinge_x, 0.0, z + offset),
                segments=32, bevel=True,
            )
        add_cylinder(
            f"{leaf_label} hinge {index} continuous hinge pin",
            0.0042, 0.146, (hinge_x, 0.0, z),
            segments=20,
        )
        for cap_label, cap_z in (("upper", z + 0.078), ("lower", z - 0.078)):
            add_cylinder(
                f"{leaf_label} hinge {index} {cap_label} domed pin cap",
                0.0135, 0.010, (hinge_x, 0.0, cap_z),
                segments=28, bevel=True,
            )


def add_frame():
    # Structural jambs, lintel and threshold establish a real framed opening.
    jamb_x = OPENING_WIDTH / 2.0 + FRAME_WIDTH / 2.0
    add_box(
        "Left structural frame jamb",
        (FRAME_WIDTH, FRAME_DEPTH, FRAME_HEIGHT),
        (-jamb_x, 0.035, FRAME_HEIGHT / 2.0),
        bevel=0.018,
    )
    add_box(
        "Right structural frame jamb",
        (FRAME_WIDTH, FRAME_DEPTH, FRAME_HEIGHT),
        (jamb_x, 0.035, FRAME_HEIGHT / 2.0),
        bevel=0.018,
    )
    add_box(
        "Structural head frame lintel",
        (FRAME_OUTER_WIDTH, FRAME_DEPTH, 0.13),
        (0.0, 0.035, HEIGHT + 0.065),
        bevel=0.018,
    )
    add_box(
        "Slim threshold sill",
        (FRAME_OUTER_WIDTH, 0.19, 0.042),
        (0.0, 0.035, -0.021),
        bevel=0.035,
    )

    for side in (FRONT, BACK):
        side_label = "Front" if side == FRONT else "Rear"
        y = side * 0.083
        # Stepped casing on both faces: broad outer band, inner reveal and bead.
        for sign, label in ((-1, "left"), (1, "right")):
            x = sign * jamb_x
            add_box(
                f"{side_label} {label} outer casing",
                (0.041, 0.035, HEIGHT + 0.12),
                (x, y, HEIGHT / 2.0 + 0.055),
                bevel=0.055,
            )
            add_box(
                f"{side_label} {label} inner casing reveal",
                (0.018, 0.026, HEIGHT + 0.04),
                (sign * (OPENING_WIDTH / 2.0 + 0.010),
                 side * 0.079, HEIGHT / 2.0 + 0.020),
                bevel=0.045,
            )
            add_box(
                f"{side_label} {label} fine casing bead",
                (0.009, 0.018, HEIGHT + 0.06),
                (sign * (jamb_x - 0.026), side * 0.105,
                 HEIGHT / 2.0 + 0.045),
                bevel=0.035,
            )
            add_box(
                f"{side_label} {label} lower plinth",
                (0.135, 0.050, 0.145),
                (x, side * 0.092, 0.085),
                bevel=0.045,
            )
            add_box(
                f"{side_label} {label} upper capital",
                (0.135, 0.050, 0.125),
                (x, side * 0.092, HEIGHT + 0.018),
                bevel=0.045,
            )

        add_box(
            f"{side_label} head outer casing",
            (FRAME_OUTER_WIDTH + 0.03, 0.035, 0.044),
            (0.0, y, HEIGHT + 0.105),
            bevel=0.055,
        )
        add_box(
            f"{side_label} head inner reveal",
            (FRAME_OUTER_WIDTH - 0.04, 0.026, 0.016),
            (0.0, side * 0.079, HEIGHT + 0.073),
            bevel=0.045,
        )
        add_box(
            f"{side_label} head fine casing bead",
            (FRAME_OUTER_WIDTH - 0.07, 0.018, 0.008),
            (0.0, side * 0.105, HEIGHT + 0.128),
            bevel=0.035,
        )




def add_compression_seals():
    """Continuous rounded weather seals at both jambs, head and sill."""
    for side in (FRONT, BACK):
        side_label = "Front" if side == FRONT else "Rear"
        y = side * 0.055
        paths = (
            ("left jamb", (
                (-OPENING_WIDTH/2+0.006, y, 0.035),
                (-OPENING_WIDTH/2+0.004, y+side*0.001, 0.70),
                (-OPENING_WIDTH/2+0.004, y+side*0.001, 1.58),
                (-OPENING_WIDTH/2+0.006, y, HEIGHT-0.035),
            )),
            ("right jamb", (
                (OPENING_WIDTH/2-0.006, y, 0.035),
                (OPENING_WIDTH/2-0.004, y+side*0.001, 0.70),
                (OPENING_WIDTH/2-0.004, y+side*0.001, 1.58),
                (OPENING_WIDTH/2-0.006, y, HEIGHT-0.035),
            )),
            ("head", (
                (-OPENING_WIDTH/2+0.018, y, HEIGHT-0.012),
                (-0.42, y+side*0.001, HEIGHT-0.010),
                (0.42, y+side*0.001, HEIGHT-0.010),
                (OPENING_WIDTH/2-0.018, y, HEIGHT-0.012),
            )),
            ("threshold", (
                (-OPENING_WIDTH/2+0.025, y, 0.012),
                (-0.42, y+side*0.001, 0.010),
                (0.42, y+side*0.001, 0.010),
                (OPENING_WIDTH/2-0.025, y, 0.012),
            )),
        )
        for seal_name, path in paths:
            add_swept_curve(
                f"{side_label} {seal_name} compression seal",
                path, 0.0032, sides=14, samples=32, profile_depth=0.78,
            )


def add_flush_bolts():
    """Top and bottom shoot bolts secure the passive leaf into the frame."""
    bolt_x = LEAF_CENTRES[1] - LEAF_WIDTH/2 + 0.052
    for side in (FRONT, BACK):
        side_label = "Front" if side == FRONT else "Rear"
        for end_label, z in (("top", HEIGHT-0.14), ("bottom", 0.14)):
            add_box(
                f"Right door leaf {side_label} {end_label} flush bolt faceplate",
                (0.054, 0.014, 0.158),
                (bolt_x, side*(HALF_THICKNESS+0.018), z),
                bevel=0.035,
            )
            add_box(
                f"Right door leaf {side_label} {end_label} flush bolt slider recess",
                (0.020, 0.009, 0.092),
                (bolt_x, side*(HALF_THICKNESS+0.029), z),
                bevel=0.045,
            )
            add_cylinder(
                f"Right door leaf {side_label} {end_label} flush bolt thumb slider",
                0.0085, 0.012,
                (bolt_x, side*(HALF_THICKNESS+0.038), z),
                side_axis=True, segments=24, bevel=True,
            )
    add_cylinder(
        "Right leaf top flush bolt pin",
        0.0065, 0.115, (bolt_x, 0.0, HEIGHT+0.035),
        axis="z", segments=24, bevel=True,
    )
    add_cylinder(
        "Right leaf bottom flush bolt pin",
        0.0065, 0.115, (bolt_x, 0.0, -0.035),
        axis="z", segments=24, bevel=True,
    )


def add_meeting_latch():
    """Sprung cylindrical latch, keeper plate and reinforced strike aperture."""
    bolt_z = 1.12
    bolt_start_x = LEAF_CENTRES[0] + LEAF_WIDTH/2 - 0.004
    for side in (FRONT, BACK):
        side_label = "Front" if side == FRONT else "Rear"
        add_box(
            f"Left active leaf {side_label} latch case",
            (0.105, 0.024, 0.078),
            (bolt_start_x-0.050, side*(HALF_THICKNESS+0.030), bolt_z),
            bevel=0.035,
        )
        add_cylinder(
            f"Left active leaf {side_label} sprung latch bolt",
            0.0085, 0.042, (bolt_start_x+0.017, 0.0, bolt_z),
            axis="x", segments=32, bevel=True,
        )
        add_cylinder(
            f"Left active leaf {side_label} latch bolt collar",
            0.014, 0.012, (bolt_start_x+0.001, 0.0, bolt_z),
            axis="x", segments=32, bevel=True,
        )
    strike_x = LEAF_CENTRES[1] - LEAF_WIDTH/2 + 0.007
    add_box(
        "Right passive leaf meeting stile strike plate",
        (0.014, 0.078, 0.125), (strike_x, 0.0, bolt_z),
        bevel=0.035,
    )
    strike_ring = torus(
        major_radius=0.012, minor_radius=0.0022,
        major_segments=32, minor_segments=10,
    )
    add_mesh(
        "Meeting stile strike aperture reinforced ring",
        strike_ring, (strike_x, 0.0, bolt_z), (0.0, math.pi/2, 0.0),
    )
    for index, (dy, dz) in enumerate((
        (-0.025, -0.043), (0.025, -0.043),
        (-0.025, 0.043), (0.025, 0.043),
    ), start=1):
        add_cylinder(
            f"Meeting stile strike plate countersunk screw {index}",
            0.0045, 0.004, (strike_x+0.009, dy, bolt_z+dz),
            axis="x", segments=20, bevel=True,
        )


def add_leaf(leaf_label, center_x, side, outer_sign, seed_offset):
    add_face_stiles_and_reeds(leaf_label, center_x, side)
    add_leaf_rails(leaf_label, center_x, side)

    # Two balanced, deeply framed panels on every face of each leaf.
    add_panel(
        leaf_label, "upper panel", center_x, 1.685, 0.500, 0.910,
        side, 101 + seed_offset + (0 if side == FRONT else 7),
        crest=True,
    )
    add_panel(
        leaf_label, "lower panel", center_x, 0.535, 0.500, 0.625,
        side, 151 + seed_offset + (0 if side == FRONT else 7),
        crest=False,
    )

    # A stepped central rail links the two panels without making the leaf bulky.
    add_box(
        f"{leaf_label} {('Front' if side == FRONT else 'Rear')} central rail accent",
        (0.505, 0.028, 0.035),
        (center_x, side * (HALF_THICKNESS + 0.026), 1.015),
        bevel=0.045,
    )

    # A slender arch line adds a restrained classical detail inside the top panel.
    arch_y = side * (HALF_THICKNESS + 0.043)
    arch_points = [
        (center_x - 0.145, arch_y, 1.765),
        (center_x - 0.115, arch_y, 1.885),
        (center_x + 0.115, arch_y, 1.885),
        (center_x + 0.145, arch_y, 1.765),
    ]
    add_swept_curve(
        f"{leaf_label} {('Front' if side == FRONT else 'Rear')} upper arch moulding",
        arch_points,
        0.0045,
        sides=10,
        samples=28,
    )

    add_hardware(
        leaf_label,
        center_x,
        side,
        toward_outer=outer_sign,
    )


# Frame first, then add each structural leaf core exactly once. The centre gap
# is deliberate; face details are then built independently on both sides.
add_frame()
add_compression_seals()
add_box(
    "Left door leaf structural core",
    (LEAF_WIDTH, LEAF_THICKNESS, HEIGHT),
    (LEAF_CENTRES[0], 0.0, HEIGHT / 2.0),
    bevel=0.006,
)
add_box(
    "Right door leaf structural core",
    (LEAF_WIDTH, LEAF_THICKNESS, HEIGHT),
    (LEAF_CENTRES[1], 0.0, HEIGHT / 2.0),
    bevel=0.006,
)

add_leaf("Left door leaf", LEAF_CENTRES[0], FRONT, -1, 0)
add_leaf("Left door leaf", LEAF_CENTRES[0], BACK, -1, 0)
add_leaf("Right door leaf", LEAF_CENTRES[1], FRONT, 1, 11)
add_leaf("Right door leaf", LEAF_CENTRES[1], BACK, 1, 11)

# The meeting astragal is a narrow cover attached at the centre seam; it does
# not merge the two slabs into one mesh or erase the independent leaf split.
add_box(
    "Central meeting astragal",
    (0.024, 0.075, HEIGHT - 0.10),
    (0.0, 0.0, HEIGHT / 2.0),
    bevel=0.035,
)
for side in (FRONT, BACK):
    side_label = "Front" if side == FRONT else "Rear"
    add_box(
        f"{side_label} central astragal bead",
        (0.008, 0.012, HEIGHT - 0.18),
        (0.0, side * 0.045, HEIGHT / 2.0),
        bevel=0.025,
    )

# Outer hinges are separate from the leaf cores and connect each leaf visually
# to its own jamb. Three hinges per leaf are modelled with plates and knuckles.
add_hinges("Left door leaf", LEAF_CENTRES[0], -1)
add_hinges("Right door leaf", LEAF_CENTRES[1], 1)
add_flush_bolts()
add_meeting_latch()

# Geometry-only export: every visible component is a UV-mapped mesh.
# No material, texture image, sampler or PBR map payload is authored.
export_scene_glb(scene, "output.glb")
$script$,'0.20.0',true,5)
on conflict (slug) do update
set script = excluded.script,
    description = excluded.description
where public.hallsforge_library_scripts.version = 1
  and public.hallsforge_library_scripts.name = excluded.name
  and public.hallsforge_library_scripts.category = excluded.category
  and public.hallsforge_library_scripts.description in (
      'A hybrid architectural entry door with double-sided panel geometry, curved mouldings, machined hardware, UVs and physical surface detail.',
      'A slim, fully framed architectural double door with two independent panelled leaves, layered casing, sculpted geometric detail, UVs and paired hardware.',
      'A precision-sculpted double-leaf architectural door with deep panel joinery, rounded moulding profiles, detailed hinges, cross-recessed fasteners, latch and shoot-bolt hardware, compression seals, and UV-mapped physical geometry.'
  )
  and public.hallsforge_library_scripts.engine_version in ('0.12.0', '0.13.0', '0.14.0', '0.15.0', '0.16.0', '0.17.0', '0.18.0', excluded.engine_version)
  and (
      public.hallsforge_library_scripts.script like '"""Forge Door — hybrid architectural entry assembly%'
      or public.hallsforge_library_scripts.script like '"""Forge Door — slim dual-leaf architectural entrance for HallsForge 0.14.0%'
      or public.hallsforge_library_scripts.script like '"""Forge Door — slim dual-leaf architectural entrance for HallsForge 0.15.0%'
  );


-- Promote built-in catalogue scripts from earlier compatible engine releases.
-- Their source remains untouched; only the compatible-engine marker changes.
update public.hallsforge_library_scripts
set engine_version = '0.20.0'
where engine_version in ('0.12.0', '0.13.0', '0.14.0', '0.15.0', '0.16.0', '0.17.0', '0.18.0')
  and slug in (
      'ornate-panel-door', 'framed-window', 'modern-staircase',
      'studio-table', 'spur-gear', 'forge-door'
  );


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
