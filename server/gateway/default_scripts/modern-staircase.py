from hallsforge import build_asset, export_scene_glb
stairs = build_asset("staircase", step_count=12, include_rails=True)
export_scene_glb(stairs, "output.glb")
