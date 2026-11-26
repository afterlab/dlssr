"""Settings stored in the .blend (Scene) and runtime state (WindowManager)."""

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       IntProperty, PointerProperty, StringProperty)

QUALITY_ITEMS = [
    ("DRAFT", "Draft", "16 DLSS subframes per frame: fast previews"),
    ("BALANCED", "Balanced", "48 DLSS subframes per frame"),
    ("HIGH", "High", "128 DLSS subframes per frame"),
    ("CUSTOM", "Custom", "Set the number of DLSS subframes"),
]
QUALITY_SUBFRAMES = {"DRAFT": 16, "BALANCED": 48, "HIGH": 128}

# key, label, view-layer attribute, default
def subframes_for(settings, quality=None):
    q = quality or settings.quality
    return QUALITY_SUBFRAMES.get(q, settings.subframes)



DLSSR_Settings = type("DLSSR_Settings", (bpy.types.PropertyGroup,), {"__annotations__": {
    "quality": EnumProperty(name="Quality", items=QUALITY_ITEMS, default="BALANCED",
                            description="How many DLSS subframes build each frame"),
    "subframes": IntProperty(name="Subframes", min=1, max=4096, default=48,
                             description="DLSS subframes per frame (one Cycles sample each)"),
    "guides": EnumProperty(name="DLSS Inputs", default="BASIC", items=[
        ("BASIC", "Albedo + Normal", "Fastest. Same quality as Full in tests, about 2.5x less overhead"),
        ("FULL", "Full", "Adds specular albedo, roughness, depth and motion vectors"),
    ]),
    "pass_samples": IntProperty(name="Pass Samples", min=1, max=4096, default=16,
                                description="Samples for the passes render (data, masks and colour passes). "
                                            "Depth, Position and the indexes are exact at 1; more samples "
                                            "smooth edges. Light passes use the scene's own samples"),
    "denoise_passes": BoolProperty(name="Denoise Passes", default=True,
                                   description="Clean Ambient Occlusion and light passes with "
                                               "OpenImageDenoise (Blender's Denoise node). Cycles only "
                                               "denoises the main image; data passes are never touched"),
    "ao_samples": IntProperty(name="AO Samples", min=1, max=4096, default=32,
                              description="Minimum samples when the AO pass is on"),
    "steady": BoolProperty(name="Steady Glass & Noise", default=False,
                           description="Blend each frame with its motion-aligned neighbours to calm "
                                       "flicker on glass and noise (animations)"),
    "steady_strength": FloatProperty(name="Strength", min=0.0, max=1.0, default=1.0, subtype="FACTOR"),
    "render_in": EnumProperty(name="Render In", default="SESSION", items=[
        ("SESSION", "This Session",
         "Render in this Blender, like F12: no second copy of the file in memory and no load "
         "time. Undo, saving and opening files are paused while it renders (Esc stops)"),
        ("BACKGROUND", "Background",
         "Render in a separate background Blender so this one stays fully usable. Loads the file "
         "a second time: needs memory for two copies of the scene"),
    ]),
    "work_dir": StringProperty(name="Work Folder", subtype="DIR_PATH", default="",
                               description="Intermediate frames. Empty: a .dlssr folder next to the "
                                           "output (animations) or Blender's temp folder (stills)"),
}})


def _camera_poll(self, obj):
    return obj.type == "CAMERA"


DLSSR_QueueJob = type("DLSSR_QueueJob", (bpy.types.PropertyGroup,), {"__annotations__": {
    "enabled": BoolProperty(name="Enabled", default=True),
    "scene": PointerProperty(name="Scene", type=bpy.types.Scene),
    "view_layer": StringProperty(name="View Layer"),
    "camera_mode": EnumProperty(name="Camera", default="SCENE", items=[
        ("SCENE", "Scene Camera", "The scene camera, following camera markers"),
        ("ONE", "One Camera", "A chosen camera"),
        ("ALL", "All Cameras", "One render per camera in the scene"),
    ]),
    "camera": PointerProperty(name="Camera Object", type=bpy.types.Object, poll=_camera_poll),
    "use_scene_range": BoolProperty(name="Scene Range", default=True),
    "frame_start": IntProperty(name="Start", default=1),
    "frame_end": IntProperty(name="End", default=250),
    "output": StringProperty(name="Output", subtype="FILE_PATH", default="",
                             description="Empty: the scene output path. {camera} is replaced by the "
                                         "camera name"),
    "quality": EnumProperty(name="Quality", default="SCENE",
                            items=[("SCENE", "Scene Setting", "")] + QUALITY_ITEMS),
    "status": StringProperty(name="Status", default=""),
}})


DLSSR_Runtime = type("DLSSR_Runtime", (bpy.types.PropertyGroup,), {"__annotations__": {
    "running": BoolProperty(default=False),
    "can_resume": BoolProperty(default=False),
    "label": StringProperty(default=""),
    "stage": StringProperty(default=""),
    "progress": FloatProperty(default=0.0, min=0.0, max=1.0, subtype="FACTOR"),
    "detail": StringProperty(default=""),
    "eta": StringProperty(default=""),
    "message": StringProperty(default=""),
    "error": StringProperty(default=""),
    "last_path": StringProperty(default=""),
    "output_dir": StringProperty(default=""),
}})

classes = (DLSSR_Settings, DLSSR_QueueJob, DLSSR_Runtime)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.dlssr = PointerProperty(type=DLSSR_Settings)
    bpy.types.Scene.dlssr_queue = CollectionProperty(type=DLSSR_QueueJob)
    bpy.types.Scene.dlssr_queue_index = IntProperty(default=0)
    bpy.types.WindowManager.dlssr_runtime = PointerProperty(type=DLSSR_Runtime)


def unregister():
    del bpy.types.WindowManager.dlssr_runtime
    del bpy.types.Scene.dlssr_queue_index
    del bpy.types.Scene.dlssr_queue
    del bpy.types.Scene.dlssr
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
