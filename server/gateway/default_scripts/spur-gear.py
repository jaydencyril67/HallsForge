from hallsforge import build_asset, export_scene_glb
gear = build_asset("gear", teeth=24, root_radius=0.3)
export_scene_glb(gear, "output.glb")
