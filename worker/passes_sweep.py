"""The passes sweep: one ordinary Cycles render per frame for the View Layer's own passes.

Passes come from the View Layer exactly as the user set them (Properties > View Layer > Passes,
AOVs, Cryptomatte, light groups). First-hit passes (data, masks, Cryptomatte, colour, AO,
emission, environment, AOVs, denoising data) need no light bounces, so when only those are
present every bounce limit is 0 and `pass_samples` are used. Light passes (direct/indirect,
volume, shadow catcher, light groups) need real light transport: if any is enabled, the layer's
passes render uses the scene's own bounces and sample count, which costs about a normal render.
"""

import os

import bpy

from . import cycles_dlss
from .dlss_sweep import MAX_TILE
from .result_engine import cycles_passes

FIRST_HIT = {
    "Combined", "Noisy Image", "Depth", "Mist", "Normal", "Position", "UV", "Vector",
    "Object Index", "Material Index", "Diffuse Color", "Glossy Color", "Transmission Color",
    "Ambient Occlusion", "Emission", "Environment", "Render Time",
    "Denoising Albedo", "Denoising Normal", "Denoising Depth", "Denoising Specular Albedo",
    "Denoising Roughness", "Denoising Backward Motion", "Denoising Specular Motion",
    "Debug Sample Count", "Sample Count",
}
CRYPTO_PREFIXES = ("CryptoObject", "CryptoMaterial", "CryptoAsset")


def classify(scene, view_layer):
    """Return (all pass names, light pass names) Cycles would produce for this layer."""
    aovs = {a.name for a in view_layer.aovs}
    names = [n for n, _c, _t in cycles_passes(scene, view_layer)]
    light = [n for n in names
             if n not in FIRST_HIT and n not in aovs and not n.startswith(CRYPTO_PREFIXES)]
    return names, light


def needed(scene, view_layer, steady):
    names, _light = classify(scene, view_layer)
    return steady or any(n not in ("Combined", "Noisy Image") for n in names)


class PassesSweep:
    def __init__(self, scene, view_layer, samples, ao_samples, steady, denoise_guides=False):
        self.scene = scene
        self.view_layer = view_layer
        self.steady = steady
        self.denoise_guides = denoise_guides
        self.settings = cycles_dlss.Settings()
        names, self.light = classify(scene, view_layer)
        self.full = bool(self.light)
        self.samples = max(samples, ao_samples) if "AO" in names else samples

    def configure(self):
        s = self.settings
        scene, vl = self.scene, self.view_layer
        r, c = scene.render, scene.cycles
        s.set(r, use_persistent_data=True, use_compositing=False, use_sequencer=False,
              use_motion_blur=False, use_stamp=False, use_border=False)
        s.set(c, device="GPU", use_denoising=False, tile_size=MAX_TILE, time_limit=0.0)
        s.set(vl.cycles, use_denoising=False)
        if not self.full:
            s.set(c, samples=self.samples, use_adaptive_sampling=False, max_bounces=0,
                  diffuse_bounces=0, glossy_bounces=0, transmission_bounces=0, volume_bounces=0)
        if not vl.use_pass_combined:
            s.set(vl, use_pass_combined=True)
        if self.steady:  # internal inputs for Steady Glass (dropped again on output)
            if not vl.use_pass_vector:
                s.set(vl, use_pass_vector=True)
            if not vl.use_pass_z:
                s.set(vl, use_pass_z=True)
        if self.denoise_guides and not vl.cycles.denoising_store_passes:
            s.set(vl.cycles, denoising_store_passes=True)  # albedo + normal guides for pass denoising
        ims = r.image_settings
        s.set(ims, media_type="MULTI_LAYER_IMAGE")
        s.set(ims, file_format="OPEN_EXR_MULTILAYER", color_depth="32", exr_codec="ZIP")

    def restore(self):
        self.settings.restore()

    def render_frame(self, frame, out_path):
        self.scene.frame_set(frame)
        bpy.ops.render.render(scene=self.scene.name, layer=self.view_layer.name)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        tmp = out_path + ".part"
        bpy.data.images["Render Result"].save_render(tmp, scene=self.scene)
        os.replace(tmp, out_path)
