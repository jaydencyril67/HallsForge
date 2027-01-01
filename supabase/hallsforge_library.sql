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
    engine_version text not null default '0.14.0',
    version integer not null default 1 check (version >= 1),
    published boolean not null default false,
    sort_order integer not null default 0,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

alter table public.hallsforge_library_scripts
    alter column engine_version set default '0.14.0';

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
export_scene_glb(door, "output.glb")$script$,'0.14.0',true,10),
('framed-window','Framed Window','Architecture','A framed window with vertical and horizontal mullions built as separate mesh components.',
$script$from hallsforge import build_asset, export_scene_glb
window = build_asset("window", vertical_mullions=2, horizontal_mullions=1)
export_scene_glb(window, "output.glb")$script$,'0.14.0',true,20),
('modern-staircase','Modern Staircase','Architecture','A configurable staircase with twelve steps and supporting rails.',
$script$from hallsforge import build_asset, export_scene_glb
stairs = build_asset("staircase", step_count=12, include_rails=True)
export_scene_glb(stairs, "output.glb")$script$,'0.14.0',true,30),
('studio-table','Studio Table','Furniture','A clean furniture base model with a wide top and four supports.',
$script$from hallsforge import build_asset, export_scene_glb
table = build_asset("table", width=1.6, depth=0.9)
export_scene_glb(table, "output.glb")$script$,'0.14.0',true,40),
('spur-gear','Spur Gear','Industrial','A geometry-first spur gear block-out with twenty-four teeth.',
$script$from hallsforge import build_asset, export_scene_glb
gear = build_asset("gear", teeth=24, root_radius=0.3)
export_scene_glb(gear, "output.glb")$script$,'0.14.0',true,50),
('forge-door','Forge Door','Architecture','A slim, fully framed architectural double door with two independent panelled leaves, layered casing, sculpted geometric detail, UVs and paired hardware.',
$script$"""Forge Door — slim dual-leaf architectural entrance for HallsForge 0.14.0.

A matched pair of independent, slim door leaves inside a fully modelled frame.
The design uses layered casing, recessed and raised panels, precision beads,
subtle fluting, a centre astragal, paired lever hardware and real hinges.
All detail is mesh geometry with UV coordinates: no image textures, materials,
or PBR payloads are authored by this script.
"""
from __future__ import annotations

import math
import numpy as np

from hallsforge import (
    BezierCurve,
    Mesh,
    Scene,
    SceneNode,
    compose_transform,
    cylinder,
    export_scene_glb,
    polish_mesh,
    plane,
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

scene = Scene("HallsForge Forge Door | Slim Double Leaf Architectural Entry")


def add_mesh(name, mesh, position=(0.0, 0.0, 0.0),
             rotation=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), *,
             map_uv=True):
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


def add_box(name, size, position, *, rotation=(0.0, 0.0, 0.0),
            bevel=0.012):
    mesh = Mesh.cube(size=size)
    if bevel > 0.0:
        mesh = polish_mesh(
            mesh,
            bevel_ratio=bevel,
            segments=3,
            sharp_angle_degrees=34.0,
            profile=0.52,
        )
    return add_mesh(name, mesh, position, rotation)


def add_cylinder(name, radius, length, position, *, side_axis=False,
                 segments=32, bevel=False):
    mesh = cylinder(radius=radius, height=length, segments=segments)
    if bevel:
        mesh = polish_mesh(mesh, bevel_ratio=0.008, segments=2)
    rotation = (0.0, 0.0, 0.0)
    if side_axis:
        rotation = (-FRONT * math.pi / 2.0, 0.0, 0.0)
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


def add_swept_curve(name, points, radius, *, sides=10, samples=32):
    curve = BezierCurve(np.asarray(points, dtype=float))
    profile = np.asarray([
        (
            radius * math.cos(2.0 * math.pi * index / sides),
            radius * math.sin(2.0 * math.pi * index / sides),
        )
        for index in range(sides)
    ], dtype=float)
    mesh = sweep(
        profile,
        curve.sample(samples),
        cap_ends=True,
        path_samples=samples,
        generate_uvs=True,
    )
    return add_mesh(name, mesh)


def add_sculpted_field(name, width, height, center_x, center_z, side, seed):
    """Create a true displaced panel field, not a flat decorative texture."""
    detail = plane(width, height, segments=(26, 30))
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
        0.0095,
        sides=12,
        samples=28,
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
    # The hinge axis sits on the outer vertical edge of each independent leaf.
    leaf_edge_x = center_x + outer_sign * LEAF_WIDTH / 2.0
    jamb_x = outer_sign * (OPENING_WIDTH / 2.0 + FRAME_WIDTH / 2.0)
    hinge_x = (leaf_edge_x + jamb_x) / 2.0

    for index, z in enumerate((0.34, 1.13, 1.94), start=1):
        for side in (FRONT, BACK):
            side_label = "Front" if side == FRONT else "Rear"
            face_y = side * (HALF_THICKNESS + 0.007)
            add_box(
                f"{leaf_label} {side_label} hinge {index} leaf plate",
                (0.067, 0.012, 0.145),
                (leaf_edge_x - outer_sign * 0.020, face_y, z),
                bevel=0.035,
            )
            add_box(
                f"{leaf_label} {side_label} hinge {index} frame plate",
                (0.067, 0.012, 0.145),
                (jamb_x - outer_sign * 0.020, side * 0.087, z),
                bevel=0.035,
            )

        # Barrel knuckles and end caps are shared by both visible faces.
        for knuckle_index, offset in enumerate((-0.047, 0.0, 0.047), start=1):
            add_cylinder(
                f"{leaf_label} hinge {index} knuckle {knuckle_index}",
                0.0115,
                0.040,
                (hinge_x, 0.0, z + offset),
                segments=24,
            )
        add_cylinder(
            f"{leaf_label} hinge {index} upper pin cap",
            0.0135,
            0.009,
            (hinge_x, 0.0, z + 0.074),
            segments=24,
        )
        add_cylinder(
            f"{leaf_label} hinge {index} lower pin cap",
            0.0135,
            0.009,
            (hinge_x, 0.0, z - 0.074),
            segments=24,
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

# Geometry-only export: every visible component is a UV-mapped mesh.
# No material, texture image, sampler or PBR map payload is authored.
export_scene_glb(scene, "output.glb")
$script$,'0.14.0',true,5)
on conflict (slug) do update
set script = excluded.script,
    description = excluded.description
where public.hallsforge_library_scripts.version = 1
  and public.hallsforge_library_scripts.name = excluded.name
  and public.hallsforge_library_scripts.category = excluded.category
  and public.hallsforge_library_scripts.description =
      'A hybrid architectural entry door with double-sided panel geometry, curved mouldings, machined hardware, UVs and physical surface detail.'
  and public.hallsforge_library_scripts.engine_version in ('0.12.0', '0.13.0', excluded.engine_version)
  and public.hallsforge_library_scripts.script like
      '"""Forge Door — hybrid architectural entry assembly%';


-- Promote built-in catalogue scripts from earlier compatible engine releases.
-- Their source remains untouched; only the compatible-engine marker changes.
update public.hallsforge_library_scripts
set engine_version = '0.14.0'
where engine_version in ('0.12.0', '0.13.0')
  and slug in (
      'ornate-panel-door', 'framed-window', 'modern-staircase',
      'studio-table', 'spur-gear', 'forge-door'
  );
