"""Specialised, texture-free procedural asset construction recipes.

Each builder returns an editable Scene whose component meshes carry UVs. The
builders create physical parts from HallsForge geometry operations; they do not
create image textures or author PBR map payloads.
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

from .errors import GeometryError
from .finishing import polish_mesh
from .mesh import Mesh
from .scene import Scene, SceneNode, _mesh_fingerprint
from .transforms import compose_transform
from .uv import unwrap_uv


def _positive(value, name):
    number = float(value)
    if not np.isfinite(number) or number <= 0:
        raise GeometryError(f"{name} must be positive and finite.")
    return number


def _count(value, name, minimum, maximum):
    if int(value) != value or not minimum <= value <= maximum:
        raise GeometryError(f"{name} must be an integer from {minimum} to {maximum}.")
    return int(value)


def _new_scene(name):
    # Built-in assemblies contain many repeated component shapes (treads,
    # risers, posts, mouldings and hardware). Share only exact finished meshes.
    return Scene("HallsForge " + name, share_identical_meshes=True)


def _add_mapped_mesh(scene, name, mapped, position=(0, 0, 0), rotation=(0, 0, 0)):
    node = SceneNode(
        name,
        mapped,
        compose_transform(translation=position, rotation=rotation),
    )
    scene.add(node)
    return node


def _add_mesh(scene, name, mesh, position=(0, 0, 0), rotation=(0, 0, 0)):
    if not isinstance(mesh, Mesh):
        raise TypeError("Asset components must be HallsForge Mesh objects.")
    if scene.share_identical_meshes:
        # UV unwrapping is deterministic for an identical input mesh. Cache
        # the completed result so repeated components skip the expensive
        # unwrap while retaining exactly the same UV coordinates.
        cache_key = _mesh_fingerprint(mesh)
        mapped = scene._uv_mesh_cache.get(cache_key)
        if mapped is None:
            mapped = unwrap_uv(mesh, padding=0.025)
            scene._uv_mesh_cache[cache_key] = mapped
    else:
        mapped = unwrap_uv(mesh, padding=0.025)
    return _add_mapped_mesh(scene, name, mapped, position, rotation)


def _add_box(
    scene,
    name,
    size,
    position,
    *,
    rotation=(0, 0, 0),
    bevel_ratio=0.006,
):
    dimensions = tuple(_positive(value, f"{name} size") for value in size)
    ratio = float(bevel_ratio or 0.0)
    cache_key = (dimensions, ratio, 2, 35.0, 0.025)
    mapped = scene._box_mesh_cache.get(cache_key) if scene.share_identical_meshes else None
    if mapped is None:
        mesh = Mesh.cube(size=dimensions)
        if ratio:
            mesh = polish_mesh(
                mesh,
                bevel_ratio=ratio,
                segments=2,
                sharp_angle_degrees=35.0,
            )
        if scene.share_identical_meshes:
            mapped = unwrap_uv(mesh, padding=0.025)
            scene._box_mesh_cache[cache_key] = mapped
        else:
            return _add_mesh(scene, name, mesh, position, rotation)
    return _add_mapped_mesh(scene, name, mapped, position, rotation)


def make_door(
    *,
    width=0.9,
    height=2.1,
    thickness=0.055,
    panel_rows=2,
    panel_columns=1,
    frame_width=0.075,
    panel_inset=0.018,
    handle_side="right",
    hinge_count=3,
) -> Scene:
    """Build a detailed architectural door assembly with casing and hardware.

    The slab, raised panel mouldings, recessed panel fields, casing, hinges,
    handle plate and lever are separate UV-mapped mesh components.
    """
    width = _positive(width, "width")
    height = _positive(height, "height")
    thickness = _positive(thickness, "thickness")
    frame_width = _positive(frame_width, "frame_width")
    panel_inset = _positive(panel_inset, "panel_inset")
    rows = _count(panel_rows, "panel_rows", 1, 4)
    columns = _count(panel_columns, "panel_columns", 1, 3)
    hinge_count = _count(hinge_count, "hinge_count", 2, 5)
    if handle_side not in ("left", "right"):
        raise GeometryError("handle_side must be 'left' or 'right'.")
    if frame_width >= min(width, height) * 0.2:
        raise GeometryError("frame_width is too large for the door dimensions.")
    if panel_inset >= thickness * 0.8:
        raise GeometryError("panel_inset must be less than 80% of door thickness.")

    scene = _new_scene("Architectural Door")
    casing_depth = max(thickness * 1.8, frame_width * 1.6)
    _add_box(scene, "Door Slab", (width, thickness, height), (0, 0, height / 2))
    _add_box(
        scene, "Left Casing", (frame_width, casing_depth, height + frame_width * 2),
        (-(width + frame_width) / 2, 0, height / 2),
    )
    _add_box(
        scene, "Right Casing", (frame_width, casing_depth, height + frame_width * 2),
        ((width + frame_width) / 2, 0, height / 2),
    )
    _add_box(
        scene, "Head Casing", (width + frame_width * 2, casing_depth, frame_width),
        (0, 0, height + frame_width / 2),
    )

    stile = max(frame_width * 1.35, width * 0.085)
    rail = max(frame_width * 1.25, height * 0.045)
    gap = max(0.035, width * 0.035)
    usable_width = width - 2 * stile
    usable_height = height - 2 * rail
    if usable_width <= columns * 0.12 or usable_height <= rows * 0.16:
        raise GeometryError("Door dimensions leave insufficient space for the requested panels.")
    cell_width = (usable_width - gap * (columns - 1)) / columns
    cell_height = (usable_height - gap * (rows - 1)) / rows
    trim = min(0.032, cell_width * 0.12, cell_height * 0.12)
    if cell_width <= trim * 3 or cell_height <= trim * 3:
        raise GeometryError("Panel dimensions are too small for moulding geometry.")

    front = -thickness / 2
    trim_depth = max(0.018, thickness * 0.35)
    field_depth = max(0.009, thickness * 0.18)
    for row in range(rows):
        center_z = rail + cell_height / 2 + row * (cell_height + gap)
        for column in range(columns):
            center_x = -usable_width / 2 + cell_width / 2 + column * (cell_width + gap)
            label = f"Panel {row + 1:02d}-{column + 1:02d}"
            field_width = cell_width - 2 * trim - 0.012
            field_height = cell_height - 2 * trim - 0.012
            _add_box(
                scene, label + " Recessed Field",
                (field_width, field_depth, field_height),
                (center_x, front + panel_inset + field_depth / 2, center_z),
                bevel_ratio=0.002,
            )
            mould_y = front - trim_depth * 0.25
            _add_box(
                scene, label + " Left Moulding",
                (trim, trim_depth, cell_height),
                (center_x - cell_width / 2 + trim / 2, mould_y, center_z),
                bevel_ratio=0.003,
            )
            _add_box(
                scene, label + " Right Moulding",
                (trim, trim_depth, cell_height),
                (center_x + cell_width / 2 - trim / 2, mould_y, center_z),
                bevel_ratio=0.003,
            )
            _add_box(
                scene, label + " Top Moulding",
                (cell_width - 2 * trim, trim_depth, trim),
                (center_x, mould_y, center_z + cell_height / 2 - trim / 2),
                bevel_ratio=0.003,
            )
            _add_box(
                scene, label + " Bottom Moulding",
                (cell_width - 2 * trim, trim_depth, trim),
                (center_x, mould_y, center_z - cell_height / 2 + trim / 2),
                bevel_ratio=0.003,
            )

    handle_x = (1 if handle_side == "right" else -1) * (width / 2 - stile * 0.45)
    handle_z = height * 0.49
    _add_box(
        scene, "Handle Rosette",
        (0.105, 0.026, 0.125),
        (handle_x, front - 0.012, handle_z),
        bevel_ratio=0.012,
    )
    lever_direction = -1 if handle_side == "right" else 1
    _add_box(
        scene, "Lever Handle",
        (0.13, 0.032, 0.026),
        (handle_x + lever_direction * 0.047, front - 0.036, handle_z),
        bevel_ratio=0.018,
    )
    _add_box(
        scene, "Rear Handle Rosette",
        (0.105, 0.026, 0.125),
        (handle_x, thickness / 2 + 0.012, handle_z),
        bevel_ratio=0.012,
    )
    _add_box(
        scene, "Rear Lever Handle",
        (0.13, 0.032, 0.026),
        (handle_x + lever_direction * 0.047, thickness / 2 + 0.036, handle_z),
        bevel_ratio=0.018,
    )

    hinge_x = width / 2 - 0.012
    for index in range(hinge_count):
        z = height * (index + 1) / (hinge_count + 1)
        _add_box(
            scene, f"Hinge {index + 1:02d} Leaf",
            (0.075, 0.018, 0.12),
            (hinge_x, front - 0.004, z),
            bevel_ratio=0.004,
        )
        _add_box(
            scene, f"Hinge {index + 1:02d} Knuckle",
            (0.022, 0.024, 0.105),
            (hinge_x, front - 0.018, z),
            bevel_ratio=0.01,
        )
    return scene


def make_window(
    *,
    width=1.2,
    height=1.0,
    depth=0.12,
    frame_width=0.065,
    vertical_mullions=1,
    horizontal_mullions=1,
    pane_depth=0.012,
) -> Scene:
    """Build a framed architectural window with a geometric pane and muntins."""
    width = _positive(width, "width")
    height = _positive(height, "height")
    depth = _positive(depth, "depth")
    frame_width = _positive(frame_width, "frame_width")
    pane_depth = _positive(pane_depth, "pane_depth")
    vertical = _count(vertical_mullions, "vertical_mullions", 0, 6)
    horizontal = _count(horizontal_mullions, "horizontal_mullions", 0, 6)
    if frame_width * 2 >= min(width, height) * 0.5:
        raise GeometryError("frame_width is too large for the window dimensions.")
    if pane_depth >= depth:
        raise GeometryError("pane_depth must be smaller than the window frame depth.")
    inner_width = width - 2 * frame_width
    inner_height = height - 2 * frame_width
    scene = _new_scene("Architectural Window")

    _add_box(
        scene, "Left Frame", (frame_width, depth, height),
        (-(width - frame_width) / 2, 0, height / 2),
    )
    _add_box(
        scene, "Right Frame", (frame_width, depth, height),
        ((width - frame_width) / 2, 0, height / 2),
    )
    _add_box(
        scene, "Top Frame", (width, depth, frame_width),
        (0, 0, height - frame_width / 2),
    )
    _add_box(
        scene, "Bottom Frame", (width, depth, frame_width),
        (0, 0, frame_width / 2),
    )
    _add_box(
        scene, "Geometric Pane",
        (inner_width, pane_depth, inner_height),
        (0, 0, height / 2),
        bevel_ratio=0.001,
    )
    muntin_width = min(frame_width * 0.48, 0.035)
    for index in range(vertical):
        x = -inner_width / 2 + inner_width * (index + 1) / (vertical + 1)
        _add_box(
            scene, f"Vertical Muntin {index + 1:02d}",
            (muntin_width, depth * 0.78, inner_height),
            (x, -depth * 0.08, height / 2),
            bevel_ratio=0.004,
        )
    for index in range(horizontal):
        z = frame_width + inner_height * (index + 1) / (horizontal + 1)
        _add_box(
            scene, f"Horizontal Muntin {index + 1:02d}",
            (inner_width, depth * 0.78, muntin_width),
            (0, -depth * 0.08, z),
            bevel_ratio=0.004,
        )
    _add_box(
        scene, "Projecting Window Sill",
        (width + frame_width * 0.65, depth * 1.25, max(0.035, frame_width * 0.55)),
        (0, -depth * 0.08, frame_width * 0.12),
    )
    return scene


def make_staircase(
    *,
    width=1.2,
    step_count=8,
    tread_depth=0.28,
    riser_height=0.17,
    tread_thickness=0.045,
    include_rails=True,
    rail_height=0.88,
) -> Scene:
    """Build a stair flight with individual treads, risers, stringers and rails."""
    width = _positive(width, "width")
    tread_depth = _positive(tread_depth, "tread_depth")
    riser_height = _positive(riser_height, "riser_height")
    tread_thickness = _positive(tread_thickness, "tread_thickness")
    steps = _count(step_count, "step_count", 2, 64)
    rail_height = _positive(rail_height, "rail_height")
    if tread_thickness >= riser_height:
        raise GeometryError("tread_thickness must be smaller than riser_height.")

    scene = _new_scene("Staircase")
    run = steps * tread_depth
    rise = steps * riser_height
    riser_thickness = min(0.035, tread_depth * 0.12)
    for index in range(steps):
        top = (index + 1) * riser_height
        y = (index + 0.5) * tread_depth
        _add_box(
            scene, f"Tread {index + 1:02d}",
            (width, tread_depth + 0.012, tread_thickness),
            (0, y, top - tread_thickness / 2),
        )
        _add_box(
            scene, f"Riser {index + 1:02d}",
            (width, riser_thickness, riser_height),
            (0, (index + 1) * tread_depth - riser_thickness / 2,
             top - riser_height / 2),
        )

    angle = math.atan2(rise, run)
    sloped_length = math.hypot(run, rise)
    stringer_width = max(0.075, width * 0.07)
    for side, label in ((-1, "Left"), (1, "Right")):
        x = side * (width / 2 + stringer_width / 2)
        _add_box(
            scene, label + " Stair Stringer",
            (stringer_width, sloped_length, 0.17),
            (x, run / 2, rise / 2),
            rotation=(angle, 0, 0),
        )

    if include_rails:
        post_count = min(7, max(3, int(math.ceil(steps / 2)) + 1))
        for side, label in ((-1, "Left"), (1, "Right")):
            x = side * (width / 2 + 0.11)
            for index, y in enumerate(np.linspace(0.06, run - 0.06, post_count)):
                base_z = rise * (float(y) / run)
                _add_box(
                    scene, f"{label} Rail Post {index + 1:02d}",
                    (0.045, 0.045, rail_height),
                    (x, float(y), base_z + rail_height / 2),
                    bevel_ratio=0.008,
                )
            _add_box(
                scene, label + " Handrail",
                (0.065, sloped_length, 0.065),
                (x, run / 2, rise / 2 + rail_height),
                rotation=(angle, 0, 0),
                bevel_ratio=0.012,
            )
    return scene


def make_table(
    *,
    width=1.4,
    depth=0.8,
    height=0.75,
    top_thickness=0.055,
    leg_width=0.075,
    apron_height=0.12,
    include_aprons=True,
) -> Scene:
    """Build a four-leg table with a thick top and optional structural aprons."""
    width = _positive(width, "width")
    depth = _positive(depth, "depth")
    height = _positive(height, "height")
    top_thickness = _positive(top_thickness, "top_thickness")
    leg_width = _positive(leg_width, "leg_width")
    apron_height = _positive(apron_height, "apron_height")
    if top_thickness >= height * 0.25 or leg_width >= min(width, depth) * 0.25:
        raise GeometryError("Table top or leg dimensions are too large.")
    leg_height = height - top_thickness
    inset = max(leg_width * 0.55, 0.035)
    if width <= 2 * (leg_width / 2 + inset) or depth <= 2 * (leg_width / 2 + inset):
        raise GeometryError("Table dimensions leave insufficient space for the legs.")

    scene = _new_scene("Furniture Table")
    _add_box(
        scene, "Tabletop", (width, depth, top_thickness),
        (0, 0, height - top_thickness / 2),
        bevel_ratio=0.012,
    )
    x = width / 2 - leg_width / 2 - inset
    y = depth / 2 - leg_width / 2 - inset
    for side_x, label_x in ((-1, "Left"), (1, "Right")):
        for side_y, label_y in ((-1, "Front"), (1, "Rear")):
            _add_box(
                scene, f"{label_y} {label_x} Leg",
                (leg_width, leg_width, leg_height),
                (side_x * x, side_y * y, leg_height / 2),
                bevel_ratio=0.009,
            )

    if include_aprons:
        apron_depth = max(0.025, leg_width * 0.55)
        apron_z = leg_height - apron_height / 2
        _add_box(
            scene, "Front Apron",
            (2 * x - leg_width, apron_depth, apron_height),
            (0, -y, apron_z),
        )
        _add_box(
            scene, "Rear Apron",
            (width - 2 * (x - leg_width / 2), apron_depth, apron_height),
            (0, y, apron_z),
        )
        _add_box(
            scene, "Left Apron",
            (apron_depth, 2 * y - leg_width, apron_height),
            (-x, 0, apron_z),
        )
        _add_box(
            scene, "Right Apron",
            (apron_depth, depth - 2 * (y - leg_width / 2), apron_height),
            (x, 0, apron_z),
        )
    return scene


def make_gear(
    *,
    teeth=16,
    root_radius=0.24,
    tooth_depth=0.045,
    thickness=0.06,
) -> Scene:
    """Build an extruded involute-inspired gear silhouette with real tooth geometry.

    This is a compact procedural spur-gear blank for block-out and assemblies;
    it does not claim a manufacturing-grade involute tooth profile or bore.
    """
    count = _count(teeth, "teeth", 6, 96)
    root = _positive(root_radius, "root_radius")
    tooth = _positive(tooth_depth, "tooth_depth")
    depth = _positive(thickness, "thickness")
    pitch = 2.0 * math.pi / count
    points = []
    radii = (root, root + tooth, root + tooth, root)
    offsets = (-0.44, -0.20, 0.20, 0.44)
    for index in range(count):
        center = index * pitch
        for offset, radius in zip(offsets, radii):
            angle = center + offset * pitch
            points.append((radius * math.cos(angle), radius * math.sin(angle)))
    contour = np.asarray(points, dtype=float)
    ring_count = len(contour)
    lower = np.column_stack((contour, np.full(ring_count, -depth / 2)))
    upper = np.column_stack((contour, np.full(ring_count, depth / 2)))
    vertices = np.vstack((lower, upper))
    faces = [tuple(reversed(range(ring_count))), tuple(range(ring_count, 2 * ring_count))]
    for index in range(ring_count):
        following = (index + 1) % ring_count
        faces.append((index, following, ring_count + following, ring_count + index))
    mesh = Mesh(vertices, faces)
    scene = _new_scene("Mechanical Spur Gear")
    _add_mesh(scene, "Gear Body", mesh)
    return scene


_ASSET_GENERATORS: dict[str, Callable] = {
    "door": make_door,
    "window": make_window,
    "staircase": make_staircase,
    "table": make_table,
    "gear": make_gear,
}


def asset_generator_names():
    """Return the stable names of the built-in specialised asset generators."""
    return tuple(sorted(_ASSET_GENERATORS))


def build_asset(kind, **parameters) -> Scene:
    """Build a specialised asset scene by its stable generator name."""
    if not isinstance(kind, str) or kind not in _ASSET_GENERATORS:
        available = ", ".join(asset_generator_names())
        raise GeometryError(f"Unknown asset generator {kind!r}; available generators: {available}.")
    return _ASSET_GENERATORS[kind](**parameters)


__all__ = [
    "asset_generator_names",
    "build_asset",
    "make_door",
    "make_window",
    "make_staircase",
    "make_table",
    "make_gear",
]
