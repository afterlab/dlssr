"""Show finished DLSS frames in Blender's Render Result (slot "DLSS"), composited as with F12.

The DLSS render runs in a background process. Here an instant in-session render with the
DLSSR_RESULT engine hands Blender the DLSS Combined and the View Layer's passes, and Blender does
the rest as usual: the compositor tree runs (so you can keep adjusting nodes and re-run it), the
sequencer applies, and every pass is in the Render Result pass menu.
"""

import os

import bpy

from .worker import exr, result_engine

SLOT_NAME = "DLSS"


def _select_slot():
    img = bpy.data.images.get("Render Result")
    if img is None:
        return
    slots = img.render_slots
    for i, s in enumerate(slots):
        if s.name == SLOT_NAME:
            slots.active_index = i
            return
    last = len(slots) - 1
    slots[last].name = SLOT_NAME
    slots.active_index = last


def _provider(display):
    table = {(d["scene"], d["view_layer"]): d for d in display["targets"]}

    def provider(scene_name, vl_name, _frame):
        d = table.get((scene_name, vl_name))
        if not d or not os.path.exists(d["beauty"]):
            return None
        passes, meta = {}, {}
        if d.get("passes") and os.path.exists(d["passes"]):
            passes, meta = result_engine.read_passes(d["passes"], vl_name)
        return result_engine.Frame(exr.read_rgba(d["beauty"]), passes, meta)
    return provider


def _size(path):
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(path)
    if inp is None:
        return None
    spec = inp.spec()
    inp.close()
    return spec.width, spec.height


def _file_outputs(tree, seen=None):
    seen = seen if seen is not None else set()
    if tree is None or tree.name in seen:
        return
    seen.add(tree.name)
    for n in tree.nodes:
        if n.bl_idname == "CompositorNodeOutputFile":
            yield n
        elif getattr(n, "node_tree", None) is not None:
            yield from _file_outputs(n.node_tree, seen)


def show(context, display):
    """Render `display` (a worker "display" dict) into Render Result. Returns the image."""
    scene = bpy.data.scenes.get(display["scene"]) or context.scene
    main = next((d for d in display["targets"] if d["scene"] == scene.name), None)
    if main is None or not os.path.exists(main["beauty"]):
        return None
    saved = []

    def keep(owner, **values):
        saved.append((owner, {k: getattr(owner, k) for k in values}))
        for k, v in values.items():
            setattr(owner, k, v)

    result_engine.register()
    result_engine.PROVIDER["fn"] = _provider(display)
    result_engine.PROVIDER["warnings"] = set()
    try:
        scenes = {scene} | {bpy.data.scenes[d["scene"]] for d in display["targets"]
                            if d["scene"] in bpy.data.scenes}
        for sc in scenes:
            keep(sc.render, engine="DLSSR_RESULT")
        r = scene.render
        size = _size(main["beauty"])
        if size and size != (r.resolution_x * r.resolution_percentage // 100,
                             r.resolution_y * r.resolution_percentage // 100):
            keep(r, resolution_x=size[0], resolution_y=size[1], resolution_percentage=100)
        if r.use_border:
            keep(r, use_border=False)
        if scene.frame_current != display["frame"]:
            keep(scene, frame_current=display["frame"])
        if display.get("kind") == "animation":
            # The worker already wrote this frame's File Output images; don't write them twice.
            for node in _file_outputs(getattr(scene, "compositing_node_group", None)):
                if not node.mute:
                    keep(node, mute=True)
        wins = context.window_manager.windows
        win = context.window or (wins[0] if len(wins) else None)
        first = bpy.data.images.get("Render Result") is None
        _select_slot()
        for _attempt in range(2 if first else 1):
            if win is not None:
                with context.temp_override(window=win, screen=win.screen):
                    bpy.ops.render.render(scene=scene.name)
            else:  # background (tests)
                bpy.ops.render.render(scene=scene.name)
            _select_slot()  # Render Result did not exist before the first render
    finally:
        for owner, values in reversed(saved):
            for k, v in values.items():
                setattr(owner, k, v)
        result_engine.PROVIDER["fn"] = None
        result_engine.unregister()
    return bpy.data.images.get("Render Result")
