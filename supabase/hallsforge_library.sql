-- HallsForge remote asset-script library.
-- Run this file once in Supabase Dashboard > SQL Editor.
-- The Render gateway connects with its server-side DATABASE_URL. Never put it in the APK.

create table if not exists public.hallsforge_library_scripts (
    id uuid primary key default gen_random_uuid(),
    slug text not null unique check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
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
export_scene_glb(door, "output.glb")$script$,'0.12.0',true,10),
('framed-window','Framed Window','Architecture','A framed window with vertical and horizontal mullions built as separate mesh components.',
$script$from hallsforge import build_asset, export_scene_glb
window = build_asset("window", vertical_mullions=2, horizontal_mullions=1)
export_scene_glb(window, "output.glb")$script$,'0.12.0',true,20),
('modern-staircase','Modern Staircase','Architecture','A configurable staircase with twelve steps and supporting rails.',
$script$from hallsforge import build_asset, export_scene_glb
stairs = build_asset("staircase", step_count=12, include_rails=True)
export_scene_glb(stairs, "output.glb")$script$,'0.12.0',true,30),
('studio-table','Studio Table','Furniture','A clean furniture base model with a wide top and four supports.',
$script$from hallsforge import build_asset, export_scene_glb
table = build_asset("table", width=1.6, depth=0.9)
export_scene_glb(table, "output.glb")$script$,'0.12.0',true,40),
('spur-gear','Spur Gear','Industrial','A geometry-first spur gear block-out with twenty-four teeth.',
$script$from hallsforge import build_asset, export_scene_glb
gear = build_asset("gear", teeth=24, root_radius=0.3)
export_scene_glb(gear, "output.glb")$script$,'0.12.0',true,50),
('forge-door','Forge Door','Architecture','A hybrid architectural entry door with double-sided panel geometry, curved mouldings, machined hardware, UVs and physical surface detail.',
$script$"""Forge Door — hybrid architectural entry assembly for HallsForge 0.12.0.

Geometry-first, double-sided door with a structural frame, stepped panel
architecture, curved mouldings, sculpted surface relief, machined grooves,
ornamental medallion, and complete mechanical hardware. Every visible detail
is real mesh geometry with UV coordinates; no image textures or PBR materials
are authored here.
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

WIDTH = 1.08
HEIGHT = 2.24
THICKNESS = 0.082
HALF_THICKNESS = THICKNESS / 2.0
FRONT = -1
BACK = 1

scene = Scene("HallsForge Forge Door | Hybrid Architectural Entry")


def add_mesh(name, mesh, position=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0),
             scale=(1.0, 1.0, 1.0), *, map_uv=True):
    if map_uv and mesh.corner_uvs is None and mesh.uvs is None:
        mesh = unwrap_uv(mesh, padding=0.025)
    node = SceneNode(
        name,
        mesh,
        compose_transform(translation=position, rotation=rotation, scale=scale),
    )
    scene.add(node)
    return node


def add_box(name, size, position, *, rotation=(0.0, 0.0, 0.0),
            bevel=0.014):
    mesh = Mesh.cube(size=size)
    if bevel > 0:
        mesh = polish_mesh(
            mesh,
            bevel_ratio=bevel,
            segments=3,
            sharp_angle_degrees=32.0,
            profile=0.52,
        )
    return add_mesh(name, mesh, position, rotation)


def add_cylinder(name, radius, length, position, *, side_axis=False,
                 segments=32, bevel=False):
    mesh = cylinder(radius=radius, height=length, segments=segments)
    if bevel:
        mesh = polish_mesh(mesh, bevel_ratio=0.008, segments=2)
    rotation = (-FRONT * math.pi / 2.0, 0.0, 0.0) if side_axis else (0.0, 0.0, 0.0)
    return add_mesh(name, mesh, position, rotation)


def add_front_torus(name, major, minor, position, side):
    rotation = (-side * math.pi / 2.0, 0.0, 0.0)
    mesh = torus(
        major_radius=major,
        minor_radius=minor,
        major_segments=48,
        minor_segments=12,
    )
    return add_mesh(name, mesh, position, rotation)


def add_swept_curve(name, control_points, radius, *, sides=10, samples=36):
    curve = BezierCurve(np.asarray(control_points, dtype=float))
    profile = np.asarray([
        (radius * math.cos(2.0 * math.pi * index / sides),
         radius * math.sin(2.0 * math.pi * index / sides))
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


def add_surface_field(name, width, height, center_z, side, seed):
    # A tessellated, double-sided face surface receives actual displacement.
    detail = plane(width, height, segments=(32, 30))
    detail = surface_relief(
        detail,
        amplitude=0.00055,
        wavelength=0.085,
        octaves=3,
        persistence=0.48,
        seed=seed,
        preserve_boundary=True,
        max_vertices=18000,
    )
    detail = surface_grooves(
        detail,
        spacing=0.115,
        width=0.010,
        depth=0.0010,
        direction=(1.0, 0.0, 0.0),
        preserve_boundary=True,
        max_vertices=18000,
    )
    detail = surface_dents(
        detail,
        centers=(
            (-width * 0.27, -height * 0.24, 0.0),
            (width * 0.23, height * 0.19, 0.0),
        ),
        radii=(0.035, 0.026),
        depths=(0.00065, 0.00045),
        preserve_boundary=True,
        max_vertices=18000,
    )
    detail = unwrap_uv(detail, padding=0.025)
    rotation = (math.pi / 2.0 if side == FRONT else -math.pi / 2.0, 0.0, 0.0)
    face_y = side * (HALF_THICKNESS + 0.0145)
    return add_mesh(
        f"{'Front' if side == FRONT else 'Rear'} {name} | sculpted and grooved",
        detail,
        (0.0, face_y, center_z),
        rotation,
        map_uv=False,
    )


def add_panel(label, center_z, panel_height, side, seed):
    panel_width = 0.78
    half_w = panel_width / 2.0
    half_h = panel_height / 2.0
    prefix = "Front" if side == FRONT else "Rear"
    side_label = f"{prefix} {label}"

    # The inner field sits behind the stepped moulding, forming a physical
    # recessed read rather than a flat decorative drawing.
    field_width = panel_width - 0.105
    field_height = panel_height - 0.105
    field_y = side * (HALF_THICKNESS + 0.006)
    add_box(
        f"{side_label} recessed panel substrate",
        (field_width, 0.018, field_height),
        (0.0, field_y, center_z),
        bevel=0.035,
    )

    # Outer raised rail: four independent members create true corners and
    # layered depth without relying on shader tricks.
    rail_width = 0.056
    outer_y = side * (HALF_THICKNESS + 0.025)
    outer_depth = 0.040
    add_box(
        f"{side_label} outer left stile",
        (rail_width, outer_depth, panel_height),
        (-half_w + rail_width / 2.0, outer_y, center_z),
        bevel=0.055,
    )
    add_box(
        f"{side_label} outer right stile",
        (rail_width, outer_depth, panel_height),
        (half_w - rail_width / 2.0, outer_y, center_z),
        bevel=0.055,
    )
    add_box(
        f"{side_label} outer top rail",
        (panel_width - rail_width * 1.6, outer_depth, rail_width),
        (0.0, outer_y, center_z + half_h - rail_width / 2.0),
        bevel=0.055,
    )
    add_box(
        f"{side_label} outer bottom rail",
        (panel_width - rail_width * 1.6, outer_depth, rail_width),
        (0.0, outer_y, center_z - half_h + rail_width / 2.0),
        bevel=0.055,
    )

    # Secondary bead sits deeper than the outer rail and frames the panel field.
    bead = 0.018
    bead_y = side * (HALF_THICKNESS + 0.014)
    bead_x = half_w - 0.080
    bead_z = half_h - 0.080
    add_box(
        f"{side_label} inner left bead",
        (bead, 0.020, panel_height - 0.15),
        (-bead_x, bead_y, center_z),
        bevel=0.045,
    )
    add_box(
        f"{side_label} inner right bead",
        (bead, 0.020, panel_height - 0.15),
        (bead_x, bead_y, center_z),
        bevel=0.045,
    )
    add_box(
        f"{side_label} inner top bead",
        (panel_width - 0.15, 0.020, bead),
        (0.0, bead_y, center_z + bead_z),
        bevel=0.045,
    )
    add_box(
        f"{side_label} inner bottom bead",
        (panel_width - 0.15, 0.020, bead),
        (0.0, bead_y, center_z - bead_z),
        bevel=0.045,
    )

    add_surface_field(
        f"{label} field",
        field_width - 0.025,
        field_height - 0.025,
        center_z,
        side,
        seed,
    )


def add_arch_moulding(side, center_z):
    y = side * (HALF_THICKNESS + 0.055)
    points = [
        (-0.275, y, center_z - 0.075),
        (-0.250, y, center_z + 0.095),
        (0.250, y, center_z + 0.095),
        (0.275, y, center_z - 0.075),
    ]
    label = "Front" if side == FRONT else "Rear"
    add_swept_curve(f"{label} sculpted crown arch", points, 0.0085, sides=12, samples=40)


def add_medallion(side, center_x, center_z):
    label = "Front" if side == FRONT else "Rear"
    y = side * (HALF_THICKNESS + 0.055)
    rotation = (0.0, math.pi / 4.0, 0.0)

    add_box(
        f"{label} crest outer diamond",
        (0.255, 0.026, 0.255),
        (center_x, y, center_z),
        rotation=rotation,
        bevel=0.025,
    )
    add_box(
        f"{label} crest inner diamond",
        (0.190, 0.022, 0.190),
        (center_x, y + side * 0.022, center_z),
        rotation=rotation,
        bevel=0.020,
    )
    ring_y = side * (HALF_THICKNESS + 0.080)
    add_front_torus(
        f"{label} crest outer machined ring",
        0.072,
        0.008,
        (center_x, ring_y, center_z),
        side,
    )
    add_front_torus(
        f"{label} crest inner machined ring",
        0.050,
        0.0045,
        (center_x, ring_y + side * 0.003, center_z),
        side,
    )
    add_mesh(
        f"{label} crest central boss",
        uv_sphere(radius=1.0, segments=28, rings=14),
        (center_x, ring_y + side * 0.004, center_z),
        scale=(0.026, 0.010, 0.026),
    )


def add_hardware(side):
    label = "Front" if side == FRONT else "Rear"
    handle_x = 0.345
    handle_z = 1.115
    face_y = side * (HALF_THICKNESS + 0.055)
    cylinder_rotation = (-side * math.pi / 2.0, 0.0, 0.0)

    add_box(
        f"{label} lock and handle backplate",
        (0.135, 0.025, 0.245),
        (handle_x, side * (HALF_THICKNESS + 0.030), handle_z),
        bevel=0.045,
    )
    add_cylinder(
        f"{label} lock cylinder housing",
        0.035,
        0.025,
        (handle_x, side * (HALF_THICKNESS + 0.061), handle_z - 0.055),
        side_axis=True,
        segments=40,
    )
    add_front_torus(
        f"{label} lock bezel",
        0.045,
        0.006,
        (handle_x, side * (HALF_THICKNESS + 0.077), handle_z - 0.055),
        side,
    )
    add_cylinder(
        f"{label} keyway core",
        0.009,
        0.004,
        (handle_x, side * (HALF_THICKNESS + 0.080), handle_z - 0.055),
        side_axis=True,
        segments=24,
    )

    # A genuine swept lever with a curved return, not a flat rectangle.
    lever_y = side * (HALF_THICKNESS + 0.090)
    lever_points = [
        (handle_x, lever_y, handle_z + 0.045),
        (handle_x + 0.035, lever_y + side * 0.012, handle_z + 0.060),
        (handle_x + 0.095, lever_y + side * 0.008, handle_z + 0.055),
        (handle_x + 0.125, lever_y - side * 0.010, handle_z + 0.035),
    ]
    add_front_torus(
        f"{label} lever pivot collar",
        0.031,
        0.006,
        (handle_x, side * (HALF_THICKNESS + 0.083), handle_z + 0.045),
        side,
    )
    add_swept_curve(f"{label} forged curved lever", lever_points, 0.012, sides=12, samples=32)

    # Countersunk fastener heads and their raised rims are separate geometry.
    for index, (dx, dz) in enumerate(((-0.043, -0.090), (0.043, -0.090),
                                      (-0.043, 0.090), (0.043, 0.090)), start=1):
        screw_x = handle_x + dx
        screw_z = handle_z + dz
        add_cylinder(
            f"{label} backplate fastener {index}",
            0.0065,
            0.004,
            (screw_x, side * (HALF_THICKNESS + 0.047), screw_z),
            side_axis=True,
            segments=20,
        )
        add_front_torus(
            f"{label} fastener rim {index}",
            0.009,
            0.0018,
            (screw_x, side * (HALF_THICKNESS + 0.050), screw_z),
            side,
        )


def add_hinges(side):
    label = "Front" if side == FRONT else "Rear"
    for hinge_index, center_z in enumerate((0.36, 1.12, 1.88), start=1):
        add_box(
            f"{label} hinge {hinge_index} door leaf",
            (0.072, 0.014, 0.185),
            (0.525, side * (HALF_THICKNESS + 0.004), center_z),
            bevel=0.025,
        )
        add_box(
            f"{label} hinge {hinge_index} frame leaf",
            (0.072, 0.014, 0.185),
            (0.604, side * 0.006, center_z),
            bevel=0.025,
        )
        # Alternating knuckles form the visible hinge barrel around its pin.
        for knuckle_index, offset in enumerate((-0.061, 0.0, 0.061), start=1):
            add_cylinder(
                f"{label} hinge {hinge_index} knuckle {knuckle_index}",
                0.015,
                0.050,
                (0.565, 0.0, center_z + offset),
                segments=28,
            )
        add_cylinder(
            f"{label} hinge {hinge_index} pin cap upper",
            0.018,
            0.008,
            (0.565, 0.0, center_z + 0.093),
            segments=28,
        )
        add_cylinder(
            f"{label} hinge {hinge_index} pin cap lower",
            0.018,
            0.008,
            (0.565, 0.0, center_z - 0.093),
            segments=28,
        )

        for leaf_x, leaf_label in ((0.525, "door"), (0.604, "frame")):
            for screw_index, dz in enumerate((-0.061, 0.061), start=1):
                add_cylinder(
                    f"{label} hinge {hinge_index} {leaf_label} screw {screw_index}",
                    0.0055,
                    0.004,
                    (leaf_x, side * (HALF_THICKNESS + 0.014), center_z + dz),
                    side_axis=True,
                    segments=18,
                )


# Solid structural core, casing, stop and threshold.
add_box("Door leaf structural core", (WIDTH, THICKNESS, HEIGHT), (0.0, 0.0, HEIGHT / 2.0), bevel=0.006)
add_box("Left structural jamb", (0.13, 0.19, HEIGHT + 0.16), (-0.605, 0.045, HEIGHT / 2.0 + 0.04), bevel=0.018)
add_box("Right structural jamb", (0.13, 0.19, HEIGHT + 0.16), (0.605, 0.045, HEIGHT / 2.0 + 0.04), bevel=0.018)
add_box("Structural head casing", (1.34, 0.19, 0.14), (0.0, 0.045, HEIGHT + 0.07), bevel=0.018)
add_box("Stone-like threshold geometry", (1.34, 0.21, 0.055), (0.0, 0.035, -0.0275), bevel=0.025)

# Multi-step casing profiles on both faces.
for side in (FRONT, BACK):
    label = "Front" if side == FRONT else "Rear"
    casing_y = side * 0.071
    add_box(f"{label} left casing bevel", (0.050, 0.040, HEIGHT + 0.105), (-0.605, casing_y, HEIGHT / 2.0 + 0.035), bevel=0.055)
    add_box(f"{label} right casing bevel", (0.050, 0.040, HEIGHT + 0.105), (0.605, casing_y, HEIGHT / 2.0 + 0.035), bevel=0.055)
    add_box(f"{label} head casing bevel", (1.30, 0.040, 0.052), (0.0, casing_y, HEIGHT + 0.075), bevel=0.055)
    add_box(f"{label} left casing bead", (0.014, 0.022, HEIGHT + 0.065), (-0.565, side * 0.086, HEIGHT / 2.0 + 0.035), bevel=0.035)
    add_box(f"{label} right casing bead", (0.014, 0.022, HEIGHT + 0.065), (0.565, side * 0.086, HEIGHT / 2.0 + 0.035), bevel=0.035)
    add_box(f"{label} head casing bead", (1.21, 0.022, 0.014), (0.0, side * 0.086, HEIGHT + 0.060), bevel=0.035)
    add_box(f"{label} left door edge stile", (0.070, 0.032, HEIGHT - 0.12), (-0.485, side * 0.059, HEIGHT / 2.0), bevel=0.045)
    add_box(f"{label} right door edge stile", (0.070, 0.032, HEIGHT - 0.12), (0.485, side * 0.059, HEIGHT / 2.0), bevel=0.045)

    # Three vertically composed panel fields: classical depth with a modern
    # machined finish and a clean, balanced central medallion.
    add_panel("Lower raised panel", 0.405, 0.565, side, 17 + (0 if side == FRONT else 3))
    add_panel("Central raised panel", 1.115, 0.465, side, 29 + (0 if side == FRONT else 3))
    add_panel("Upper raised panel", 1.790, 0.605, side, 43 + (0 if side == FRONT else 3))

    add_arch_moulding(side, 1.855)
    add_medallion(side, -0.105, 1.115)
    add_hardware(side)
    add_hinges(side)

# Fine geometric finishing details on the visible frame corners.
for side in (FRONT, BACK):
    label = "Front" if side == FRONT else "Rear"
    for x_sign, x_label in ((-1, "left"), (1, "right")):
        add_box(
            f"{label} {x_label} lower plinth block",
            (0.14, 0.055, 0.16),
            (x_sign * 0.605, side * 0.090, 0.095),
            bevel=0.045,
        )
        add_box(
            f"{label} {x_label} upper capital block",
            (0.14, 0.055, 0.13),
            (x_sign * 0.605, side * 0.090, HEIGHT + 0.015),
            bevel=0.045,
        )

# Geometry-only export: UV coordinates are included, but no maps or PBR
# material payloads are created. The worker validates output.glb after this.
export_scene_glb(scene, "output.glb")
$script$,'0.12.0',true,5)
on conflict (slug) do nothing;
