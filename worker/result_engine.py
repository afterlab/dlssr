"""DLSSR_RESULT: a render engine that hands finished DLSS frames to Blender's own pipeline.

It declares exactly the passes Cycles would for each view layer (same Render Layers sockets), and
fills them from DLSSR's intermediates: Combined (and Noisy Image) from the DLSS frame, every other
pass from the passes render. Cryptomatte manifests are copied into the result metadata.

Everything after that is ordinary Blender: the compositor tree, Group Output / Composite, File
Output nodes, the sequencer, file formats, colour management, dithering, stamp and movie encoding.
Used by the worker (final output) and by the add-on (Render Result slot "DLSS", live compositor).
"""

import bpy
import numpy as np

# Set by the caller: provider(scene_name, view_layer_name, frame) -> Frame or None
PROVIDER = {"fn": None, "warnings": set()}


class Frame:
    def __init__(self, beauty, passes=None, meta=None):
        self.beauty = beauty            # HxWx4 float32, scene linear, top-down rows
        self.passes = passes or {}      # pass name -> (channel ids, HxWxC float32)
        self.meta = meta or {}          # header attributes (cryptomatte manifests, ...)


def cycles_passes(scene, view_layer):
    """[(name, channel ids, type)] exactly as Cycles registers them for this view layer."""
    from cycles import engine as cycles_engine
    return list(cycles_engine.list_render_passes(scene, view_layer))


class DLSSRResultEngine(bpy.types.RenderEngine):
    bl_idname = "DLSSR_RESULT"
    bl_label = "DLSSR Result"
    bl_use_postprocess = True

    def update_render_passes(self, scene=None, renderlayer=None):
        for name, chans, ctype in cycles_passes(scene, renderlayer):
            self.register_pass(scene, renderlayer, name, len(chans), chans, ctype)

    def render(self, depsgraph):
        scene = depsgraph.scene
        vl = depsgraph.view_layer
        fn = PROVIDER["fn"]
        frame = fn(scene.name, vl.name, scene.frame_current) if fn else None
        r = scene.render
        w = r.resolution_x * r.resolution_percentage // 100
        h = r.resolution_y * r.resolution_percentage // 100
        declared = cycles_passes(scene, vl)
        for name, chans, _t in declared:
            if name != "Combined":
                self.add_pass(name, len(chans), chans, layer=vl.name)
        result = self.begin_result(0, 0, w, h, layer=vl.name)
        if frame is not None:
            layer = result.layers[0]
            for name, chans, _t in declared:
                if name in ("Combined", "Noisy Image"):
                    px = frame.beauty
                else:
                    entry = frame.passes.get(name)
                    if entry is None:
                        PROVIDER["warnings"].add(f"{scene.name}/{vl.name}: pass '{name}' was not rendered")
                        continue
                    px = _reorder(entry, chans)
                p = layer.passes.get(name)
                if p is None or px.shape[0] != h or px.shape[1] != w:
                    continue
                px = _fit_channels(px, p.channels)
                p.rect.foreach_set(np.ascontiguousarray(px[::-1]).reshape(-1))
        self.end_result(result)
        if frame is not None:
            # Stamp data must go on the full render result (as Cycles does), not the partial one.
            full = self.get_result()
            for key, value in frame.meta.items():
                if key.startswith("cryptomatte/"):
                    full.stamp_data_add_field(key, str(value))


def _reorder(entry, chans):
    """EXR readers may return channels in another order (e.g. W,X,Y,Z): follow Cycles' ids."""
    have, px = entry
    if have == chans or len(have) != px.shape[2]:
        return px
    idx = [have.index(c) for c in chans if c in have]
    return px[:, :, idx] if len(idx) == len(chans) else px


def _fit_channels(px, n):
    c = px.shape[2]
    if c == n:
        return px
    if c > n:
        return px[:, :, :n]
    pad = np.zeros(px.shape[:2] + (n - c,), np.float32)
    if n == 4:
        pad[:, :, -1] = 1.0
    return np.concatenate([px, pad], axis=2)


def register():
    if not DLSSRResultEngine.is_registered:
        bpy.utils.register_class(DLSSRResultEngine)


def unregister():
    if DLSSRResultEngine.is_registered:
        bpy.utils.unregister_class(DLSSRResultEngine)


def read_flat(path):
    """Passes from an EXR whose channels are named "<pass>.<channel>" (File Output node)."""
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(path)
    if inp is None:
        raise IOError(oiio.geterror())
    passes = {}
    i = 0
    while inp.seek_subimage(i, 0):
        spec = inp.spec()
        px = inp.read_image(i, 0, 0, spec.nchannels, "float")
        groups = {}
        for ci, n in enumerate(spec.channelnames):
            if "." in n:
                pname, comp = n.rsplit(".", 1)
                groups.setdefault(pname, []).append((ci, comp))
        for pname, chans in groups.items():
            passes[pname] = ("".join(c for _ci, c in chans),
                             px[:, :, [ci for ci, _c in chans]].astype(np.float32))
        i += 1
    inp.close()
    return passes


def load_frame(beauty_path, passes_path, denoised_path, view_layer):
    """A Frame from DLSSR's intermediates; denoised passes replace their noisy originals."""
    import os
    from . import exr
    if not beauty_path or not os.path.exists(beauty_path):
        return None
    passes, meta = {}, {}
    if passes_path and os.path.exists(passes_path):
        passes, meta = read_passes(passes_path, view_layer)
    if denoised_path and os.path.exists(denoised_path):
        for name, (chans, px) in read_flat(denoised_path).items():
            if name in passes:
                want = passes[name][0]
                idx = [chans.index(c) for c in want if c in chans]
                passes[name] = (want, px[:, :, idx] if len(idx) == len(want) else px[:, :, :len(want)])
    return Frame(exr.read_rgba(beauty_path), passes, meta)


def read_passes(path, view_layer):
    """Read a Blender multilayer EXR written by save_render: ({pass: (chans, px)}, header meta)."""
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(path)
    if inp is None:
        raise IOError(oiio.geterror())
    passes, meta = {}, {}
    i = 0
    while inp.seek_subimage(i, 0):
        spec = inp.spec()
        if i == 0:
            for a in spec.extra_attribs:
                meta[a.name] = a.value
        px = inp.read_image(i, 0, 0, spec.nchannels, "float")
        groups = {}
        for ci, n in enumerate(spec.channelnames):
            if "." not in n:
                continue
            layer_pass, comp = n.rsplit(".", 1)
            if not layer_pass.startswith(view_layer + "."):
                continue
            pname = layer_pass[len(view_layer) + 1:]
            if not pname:
                continue
            groups.setdefault(pname, []).append((ci, comp))
        for pname, chans in groups.items():
            passes[pname] = ("".join(c for _ci, c in chans),
                             px[:, :, [ci for ci, _c in chans]].astype(np.float32))
        i += 1
    inp.close()
    return passes, meta
