from hallsforge import build_asset, export_scene_glb
door = build_asset("door", panel_rows=2, panel_columns=1)
export_scene_glb(door, "output.glb")
