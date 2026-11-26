"""DLSSR: final Cycles renders through NVIDIA DLSS Ray Reconstruction (Blender 5.3+)."""

from . import job, ops, props, ui


def register():
    import bpy
    props.register()
    for c in ops.classes:
        bpy.utils.register_class(c)
    ui.register()


def unregister():
    import bpy
    job.unregister()
    ui.unregister()
    for c in reversed(ops.classes):
        bpy.utils.unregister_class(c)
    props.unregister()
