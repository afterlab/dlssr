"""OpenImageDenoise for noisy passes, through Blender's own Denoise compositor node.

Cycles only denoises the Combined image. Ambient Occlusion and light passes (direct/indirect,
volume, shadow catcher, light groups) stay grainy, and a comp that multiplies AO into the image
brings that grain back. With "Denoise Passes" on, each of those passes goes through Blender's
Denoise node (OIDN), guided by Cycles' denoising albedo and normal. Data passes (depth, normal,
vector, position, UV, indexes, Cryptomatte) and AOVs are never touched.

The denoised passes are written next to the passes file; the original stays as rendered.
"""

import glob
import os
import shutil
import tempfile

import bpy

from .passes_sweep import classify
from .result_engine import cycles_passes

GUIDES = ("Denoising Albedo", "Denoising Normal")


def denoise_names(scene, view_layer):
    """Colour passes that come out noisy: AO and every light pass."""
    _names, light = classify(scene, view_layer)
    out = []
    for name, _chans, ptype in cycles_passes(scene, view_layer):
        if ptype == "COLOR" and (name == "Ambient Occlusion" or name in light):
            out.append(name)
    return out


class PassDenoiser:
    def __init__(self, scene, view_layer, names):
        self.view_layer = view_layer
        self.names = names
        r = scene.render
        self.helper = bpy.data.scenes.new("_dlssr_pass_denoise")
        hr = self.helper.render
        hr.resolution_x = r.resolution_x * r.resolution_percentage // 100
        hr.resolution_y = r.resolution_y * r.resolution_percentage // 100
        hr.resolution_percentage = 100
        hr.use_compositing = True
        hr.use_sequencer = False
        self.helper.view_settings.view_transform = "Standard"
        self.tmp = tempfile.mkdtemp(prefix="dlssr-dn-")
        self.image = None
        self.tree = None

    def _build(self):
        t = bpy.data.node_groups.new("_dlssr_pass_denoise", "CompositorNodeTree")
        self.helper.compositing_node_group = t
        src = t.nodes.new("CompositorNodeImage")
        src.image = self.image
        src.layer = self.view_layer.name
        outs = {s.name: s for s in src.outputs if s.enabled}
        fo = t.nodes.new("CompositorNodeOutputFile")
        fo.directory = self.tmp + os.sep
        fo.file_name = "dn"
        fo.format.media_type = "MULTI_LAYER_IMAGE"
        fo.format.file_format = "OPEN_EXR_MULTILAYER"
        fo.format.color_depth = "32"
        fo.format.exr_codec = "ZIP"
        for name in self.names:
            if name not in outs:
                continue
            dn = t.nodes.new("CompositorNodeDenoise")
            dn.inputs["HDR"].default_value = True
            t.links.new(outs[name], dn.inputs["Image"])
            if GUIDES[0] in outs:
                t.links.new(outs[GUIDES[0]], dn.inputs["Albedo"])
            if GUIDES[1] in outs:
                t.links.new(outs[GUIDES[1]], dn.inputs["Normal"])
            fo.file_output_items.new("RGBA", name)
            t.links.new(dn.outputs[0], fo.inputs[name])
        self.tree = t

    def run(self, passes_path, out_path):
        if self.image is None:
            self.image = bpy.data.images.load(passes_path, check_existing=False)
        else:
            self.image.filepath = passes_path
            self.image.reload()
        if self.tree is None:
            self._build()
        for f in glob.glob(os.path.join(self.tmp, "*")):
            os.remove(f)
        bpy.ops.render.render(scene=self.helper.name)
        written = glob.glob(os.path.join(self.tmp, "*.exr"))
        if not written:
            raise RuntimeError("Pass denoising wrote no file")
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        shutil.move(written[0], out_path + ".part")
        os.replace(out_path + ".part", out_path)

    def close(self):
        if self.tree is not None:
            bpy.data.node_groups.remove(self.tree)
        if self.image is not None:
            bpy.data.images.remove(self.image)
        bpy.data.scenes.remove(self.helper)
        shutil.rmtree(self.tmp, ignore_errors=True)
