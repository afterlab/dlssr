"""The DLSS sweep: N one-sample F12 renders per frame, one persistent DLSS instance.

How it works (verified against the Cycles 5.3 source and on hardware):

* With DLSS active, Cycles' RenderScheduler treats the denoiser as "interactive": every render
  work starts from a cleared buffer and DLSS is evaluated once at the end. A single F12 render
  therefore hands DLSS one 1-spp frame with no history.
* With persistent data on, the Cycles session (and its PathTrace and DLSSDenoiser) survives
  between F12 renders. DLSS never receives a reset, so its temporal history accumulates across
  consecutive renders exactly as it does across viewport redraws. Each render gets a fresh
  Halton sub-pixel jitter and a re-hashed seed.
* Turning denoising off for one render destroys the denoiser (PathTrace::set_denoiser_params),
  which is how history is reset at cuts.
"""

import os
import time

import bpy

from . import cycles_dlss
from .progress import emit


MAX_TILE = 8192


def render_size(scene):
    r = scene.render
    return (r.resolution_x * r.resolution_percentage // 100,
            r.resolution_y * r.resolution_percentage // 100)


def _render(scene=None, layer=None):
    if scene is None:
        bpy.ops.render.render()
    else:
        bpy.ops.render.render(scene=scene.name, layer=layer.name if layer else "")


class DlssSweep:
    def __init__(self, scene, view_layer, subframes, guides="full"):
        self.scene = scene
        self.view_layer = view_layer
        self.subframes = max(1, int(subframes))
        self.guides = guides
        self.settings = cycles_dlss.Settings()
        self._last_camera = None
        self._needs_reset = True
        self._first = True

    # -- setup ---------------------------------------------------------------------------------

    def configure(self):
        s = self.settings
        scene, vl = self.scene, self.view_layer
        r, c = scene.render, scene.cycles

        cycles_dlss.enable_dlss_denoiser_enum()
        cycles_dlss.isolate_view_layer(scene, vl, s)

        s.set(r, engine="CYCLES")
        s.set(r, use_persistent_data=True, use_compositing=False, use_sequencer=False,
              use_motion_blur=False, use_stamp=False, use_border=False)
        # Final renders in 5.3 always tile (sync.cpp forces use_auto_tile in background); a tiled
        # frame goes through a disk round-trip and a fresh denoiser per render, which destroys
        # DLSS history. One tile covering the frame avoids both. Cycles caps a tile at 8192 px.
        w, h = render_size(scene)
        if max(w, h) > MAX_TILE:
            raise RuntimeError(f"DLSS Render supports up to {MAX_TILE} px per side ({w}x{h} requested)")
        s.set(c, device="GPU", samples=1, use_adaptive_sampling=False, tile_size=MAX_TILE,
              time_limit=0.0, use_denoising=True, denoiser="DLSS")
        s.set(vl.cycles, use_denoising=True)

        full = self.guides == "full"
        s.set(vl.cycles, denoising_store_passes=full, denoising_store_motion_passes=full)
        if not full:
            s.set(c, denoising_input_passes="RGB_ALBEDO_NORMAL")

        # Nothing but Combined (+ DLSS guides) during the sweep: every extra pass costs memory and a
        # GPU->CPU read-back on each of the N subframe renders.
        for owner, attr in cycles_dlss.pass_flags(vl):
            if attr != "use_pass_combined" and getattr(owner, attr):
                s.set(owner, **{attr: False})

        ims = r.image_settings
        s.set(ims, media_type="IMAGE")
        s.set(ims, file_format="OPEN_EXR", color_mode="RGBA", color_depth="32", exr_codec="ZIP")

    def restore(self):
        self.settings.restore()

    # -- rendering -----------------------------------------------------------------------------

    def request_reset(self):
        self._needs_reset = True

    def _reset_history(self):
        c = self.scene.cycles
        c.use_denoising = False
        _render(self.scene, self.view_layer)
        c.use_denoising = True

    def render_frame(self, frame, out_path, reset=False, on_subframe=None):
        gen = self.frame_steps(frame, out_path, reset, on_subframe)
        while True:
            try:
                next(gen)
            except StopIteration as stop:
                return stop.value

    def frame_steps(self, frame, out_path, reset=False, on_subframe=None):
        """Generator: yields after each render; returns the timings."""
        scene = self.scene
        scene.frame_set(frame)
        cam = scene.camera
        if cam is None:
            raise RuntimeError(f"Scene '{scene.name}' has no camera at frame {frame}")
        if self._last_camera is not None and cam != self._last_camera:
            self._needs_reset = True
        self._last_camera = cam

        if self._first:
            # The first render prepares the whole scene (geometry, BVH, textures); on a heavy
            # scene that takes a while, so say so instead of sitting at 0%.
            self._first = False
            emit("stage", name="dlss", msg="DLSS: preparing the scene for the first render")
            yield

        t0 = time.monotonic()
        if reset or self._needs_reset:
            self._reset_history()
            self._needs_reset = False
            yield
        t_reset = time.monotonic() - t0

        for i in range(self.subframes):
            if scene.frame_current != frame:  # the open session may have moved the timeline
                scene.frame_set(frame)
            _render(self.scene, self.view_layer)
            if on_subframe:
                on_subframe(i + 1, self.subframes)
            yield
        t_render = time.monotonic() - t0 - t_reset

        if out_path:
            _save_render_result(scene, out_path)
        t_total = time.monotonic() - t0
        return {"reset_s": round(t_reset, 3), "render_s": round(t_render, 3),
                "total_s": round(t_total, 3)}


def _save_render_result(scene, out_path):
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    tmp = out_path + ".part"
    img = bpy.data.images["Render Result"]
    img.save_render(tmp, scene=scene)
    os.replace(tmp, out_path)
