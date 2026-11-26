"""Enable Cycles' DLSS denoiser for final renders and manage render settings.

Blender 5.3 only lists DLSS for the viewport. The final-render block is purely the Python
items callback of `CyclesRenderSettings.denoiser`; the C++ side accepts DENOISER_DLSS (= 8)
for background renders. Redefining the property with DLSS added is enough for Cycles to run
DLSS Ray Reconstruction in an F12 render.
"""

import bpy

DLSS_ENUM_VALUE = 8


def enable_dlss_denoiser_enum():
    """Redefine scene.cycles.denoiser so 'DLSS' is a valid value (this process only)."""
    import _cycles
    from cycles import properties as cprops

    if not getattr(_cycles, "with_dlss", False):
        raise RuntimeError("This Blender build has no DLSS support (_cycles.with_dlss is False)")

    cls = type(bpy.context.scene.cycles)
    if getattr(cls, "_dlssr_patched", False):
        return

    def items(self, context):
        base = list(cprops.enum_denoiser(self, context))
        if not any(i[0] == "DLSS" for i in base):
            base.append(("DLSS", "DLSS", "NVIDIA DLSS Ray Reconstruction", DLSS_ENUM_VALUE))
        return base

    cls.denoiser = bpy.props.EnumProperty(
        name="Denoiser",
        description="Denoise the image with the selected denoiser",
        items=items,
        default=4,
        update=cprops.update_render_passes,
    )
    cls._dlssr_patched = True


def configure_devices(device_type, device_ids):
    """Select the compute backend and the exact devices the GUI session had enabled."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = device_type
    prefs.refresh_devices()
    wanted = set(device_ids or [])
    enabled = []
    for d in prefs.devices:
        use = d.type == device_type and (not wanted or d.id in wanted)
        d.use = use
        if use:
            enabled.append(d.name)
    if not enabled:
        raise RuntimeError(f"No {device_type} device available for rendering")
    return enabled


def dlss_supported():
    prefs = bpy.context.preferences.addons["cycles"].preferences
    return bool(prefs.has_dlss_gpu_devices())


class Settings:
    """Set RNA attributes and remember the originals so they can be restored."""

    def __init__(self):
        self._saved = []

    def set(self, obj, **values):
        for attr, value in values.items():
            self._saved.append((obj, attr, getattr(obj, attr)))
            setattr(obj, attr, value)

    def restore(self):
        for obj, attr, value in reversed(self._saved):
            try:
                setattr(obj, attr, value)
            except (AttributeError, TypeError, ValueError):
                pass
        self._saved.clear()


def pass_flags(view_layer):
    """All boolean use_pass_* toggles on a view layer and its Cycles settings: (owner, attr)."""
    owners = [view_layer, view_layer.cycles]
    out = []
    for owner in owners:
        for prop in owner.bl_rna.properties:
            if prop.identifier.startswith("use_pass_") and prop.type == "BOOLEAN" and not prop.is_readonly:
                out.append((owner, prop.identifier))
    return out


def isolate_view_layer(scene, view_layer, settings):
    """Render only `view_layer`."""
    for vl in scene.view_layers:
        settings.set(vl, use=(vl == view_layer))
