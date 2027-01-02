from hallsforge import build_asset, export_scene_glb
window = build_asset("window", vertical_mullions=2, horizontal_mullions=1)
export_scene_glb(window, "output.glb")
