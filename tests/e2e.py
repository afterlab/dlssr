"""End-to-end worker runs: the scene's own passes, compositor and output settings.

blender-5.3 -b scene.blend --python tests/e2e.py -- OUTDIR CASE
CASE:
  comp        PNG frames through a compositor tree (Invert -> Group Output), a File Output node
              (Depth, Normal, Cryptomatte matte) and View Layer passes
  multilayer  multilayer EXR output with View Layer passes (Depth, Normal, Vector, Crypto, AO)
  light       a light pass (Diffuse Direct) and a light group: full-cost passes render
  movie       H.264 through Blender's FFmpeg writer
  steady      Steady Glass with no Vector/Depth on the View Layer (must not leak into output)
  scene2      a Render Layers node reading a second Cycles scene, alpha-over the main one
  still       a still (no files written; intermediates for the Render Result display)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bpy  # noqa: E402

from worker import pipeline  # noqa: E402
from worker.progress import emit  # noqa: E402

out, case = sys.argv[sys.argv.index("--") + 1:][:2]
scene = bpy.context.scene
r = scene.render
vl = scene.view_layers[0]
base = os.path.join(out, case)
r.filepath = os.path.join(base, "shot_####")
r.image_settings.media_type = "IMAGE"
r.image_settings.file_format = "PNG"
for attr in [p.identifier for p in vl.bl_rna.properties if p.identifier.startswith("use_pass_")]:
    if attr != "use_pass_combined" and not vl.bl_rna.properties[attr].is_readonly:
        setattr(vl, attr, False)


def tree():
    t = bpy.data.node_groups.new("Comp", "CompositorNodeTree")
    t.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = t
    r.use_compositing = True
    rl = t.nodes.new("CompositorNodeRLayers")
    rl.scene, rl.layer = scene, vl.name
    go = t.nodes.new("NodeGroupOutput")
    return t, rl, go


spec = {
    "kind": "animation", "label": case, "scene": scene.name, "view_layer": vl.name,
    "camera": None, "frames": list(range(scene.frame_start, scene.frame_end + 1)), "frame_step": 1,
    "subframes": 16, "guides": "basic", "output": r.filepath,
    "pass_samples": 8, "ao_samples": 16, "steady": False,
    "steady_strength": 1.0, "overwrite": True, "work_root": os.path.join(base, ".dlssr"),
    "device_type": "OPTIX", "device_ids": None,
}
mesh = next(o.name for o in scene.objects if o.type == "MESH" and o.name.lower() not in ("plane", "floor"))
if case == "comp":
    vl.use_pass_z = vl.use_pass_normal = vl.use_pass_cryptomatte_object = True
    t, rl, go = tree()
    inv = t.nodes.new("CompositorNodeInvert")
    t.links.new(rl.outputs["Image"], inv.inputs["Color"])
    t.links.new(inv.outputs["Color"], go.inputs[0])
    cm = t.nodes.new("CompositorNodeCryptomatteV2")
    cm.source = "RENDER"
    cm.scene = scene
    cm.layer_name = f"{vl.name}.CryptoObject"
    cm.matte_id = mesh
    t.links.new(rl.outputs["Image"], cm.inputs["Image"])
    fo = t.nodes.new("CompositorNodeOutputFile")
    fo.directory = os.path.join(base, "fileout") + os.sep
    fo.file_name = "fo_"
    fo.format.media_type = "MULTI_LAYER_IMAGE"
    fo.format.file_format = "OPEN_EXR_MULTILAYER"
    for name in ("Depth", "Normal", "Matte"):
        fo.file_output_items.new("FLOAT" if name != "Normal" else "VECTOR", name)
    t.links.new(rl.outputs["Depth"], fo.inputs["Depth"])
    t.links.new(rl.outputs["Normal"], fo.inputs["Normal"])
    t.links.new(cm.outputs["Matte"], fo.inputs["Matte"])
elif case == "multilayer":
    r.image_settings.media_type = "MULTI_LAYER_IMAGE"
    r.image_settings.file_format = "OPEN_EXR_MULTILAYER"
    vl.use_pass_z = vl.use_pass_normal = vl.use_pass_vector = True
    vl.use_pass_cryptomatte_object = vl.use_pass_cryptomatte_material = True
    vl.use_pass_ambient_occlusion = True
    r.use_compositing = False
elif case == "light":
    r.image_settings.media_type = "MULTI_LAYER_IMAGE"
    r.image_settings.file_format = "OPEN_EXR_MULTILAYER"
    vl.use_pass_diffuse_direct = True
    vl.lightgroups.add(name="key")
    for o in scene.objects:
        if o.type == "LIGHT":
            o.lightgroup = "key"
    scene.cycles.samples = 64
    spec["frames"] = spec["frames"][:2]
elif case == "movie":
    r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"
    r.ffmpeg.codec = "H264"
    r.ffmpeg.constant_rate_factor = "HIGH"
    r.filepath = spec["output"] = os.path.join(base, "shot.mp4")
elif case == "steady":
    spec["steady"] = True
    r.image_settings.media_type = "MULTI_LAYER_IMAGE"
    r.image_settings.file_format = "OPEN_EXR_MULTILAYER"
    r.use_compositing = False
elif case == "scene2":
    s2 = bpy.data.scenes.new("Second")
    s2.render.engine = "CYCLES"
    s2.render.resolution_x, s2.render.resolution_y = r.resolution_x, r.resolution_y
    s2.render.film_transparent = True
    s2.camera = scene.camera
    s2.collection.objects.link(scene.camera)
    s2.collection.objects.link(scene.objects[mesh])
    s2.world = scene.world
    s2.frame_start, s2.frame_end = scene.frame_start, scene.frame_end
    t, rl, go = tree()
    rl2 = t.nodes.new("CompositorNodeRLayers")
    rl2.scene, rl2.layer = s2, s2.view_layers[0].name
    ao = t.nodes.new("CompositorNodeAlphaOver")
    inv = t.nodes.new("CompositorNodeInvert")
    t.links.new(rl.outputs["Image"], ao.inputs["Background"])
    t.links.new(rl2.outputs["Image"], inv.inputs["Color"])
    t.links.new(inv.outputs["Color"], ao.inputs["Foreground"])
    t.links.new(ao.outputs["Image"], go.inputs[0])
    spec["frames"] = spec["frames"][:3]
elif case == "still":
    spec["kind"] = "still"
    spec["frames"] = [scene.frame_start]
    spec["output"] = None
    vl.use_pass_z = vl.use_pass_cryptomatte_object = True
try:
    sys.exit(pipeline.run(spec))
except Exception as exc:
    import traceback
    emit("error", msg=str(exc), trace=traceback.format_exc())
    sys.exit(1)
