from hallsforge import build_asset, export_scene_glb
table = build_asset("table", width=1.6, depth=0.9)
export_scene_glb(table, "output.glb")
