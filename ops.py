import os

import bpy

from . import job


def _report_error(op, exc):
    op.report({"ERROR"}, str(exc))
    return {"CANCELLED"}


def _started(context):
    """After a job starts: watch the keyboard while it renders in this session."""
    if job.RUNNER.session and job.RUNNER.running:
        bpy.ops.dlssr.session_keys("INVOKE_DEFAULT")


# Shortcuts that would undo, save, open or quit with the render's temporary settings in place.
_BLOCKED = {("Z", True), ("Y", True), ("S", True), ("O", True), ("N", True), ("Q", True),
            ("F12", False), ("F12", True)}


class DLSSR_OT_session_keys(bpy.types.Operator):
    bl_idname = "dlssr.session_keys"
    bl_label = "DLSSR Render Keys"
    bl_description = "While DLSSR renders in this session: Esc stops, Undo/Save/Open shortcuts wait"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if not (job.RUNNER.session and job.RUNNER.running):
            return {"FINISHED"}
        if event.value != "PRESS":
            return {"PASS_THROUGH"}
        if event.type == "ESC":
            job.RUNNER.cancel()
            return {"FINISHED"}
        if (event.type, event.ctrl or event.oskey) in _BLOCKED:
            self.report({"WARNING"}, "DLSSR is rendering: press Esc or Stop first")
            return {"RUNNING_MODAL"}
        return {"PASS_THROUGH"}


class DLSSR_OT_render(bpy.types.Operator):
    bl_idname = "dlssr.render"
    bl_label = "DLSS Render"
    bl_description = ("Render through DLSS Ray Reconstruction (Advanced > Render In: this session "
                      "or a background Blender)")
    mode: bpy.props.EnumProperty(items=[("STILL", "Image", ""), ("ANIMATION", "Animation", "")])

    @classmethod
    def poll(cls, context):
        return not job.RUNNER.running

    def execute(self, context):
        try:
            jobs = [job.build_job(context, context.scene, kind=self.mode.lower())]
            job.RUNNER.start(context, jobs)
        except job.JobError as exc:
            return _report_error(self, exc)
        _started(context)
        bpy.ops.dlssr.show_window("INVOKE_DEFAULT")
        return {"FINISHED"}


class DLSSR_OT_render_queue(bpy.types.Operator):
    bl_idname = "dlssr.render_queue"
    bl_label = "Render Queue"
    bl_description = "Render every enabled queue job, one after another"

    @classmethod
    def poll(cls, context):
        return not job.RUNNER.running and len(context.scene.dlssr_queue) > 0

    def execute(self, context):
        try:
            job.RUNNER.start(context, job.queue_jobs(context, context.scene))
        except job.JobError as exc:
            return _report_error(self, exc)
        _started(context)
        bpy.ops.dlssr.show_window("INVOKE_DEFAULT")
        return {"FINISHED"}


class DLSSR_OT_resume(bpy.types.Operator):
    bl_idname = "dlssr.resume"
    bl_label = "Resume"
    bl_description = ("Continue the stopped render. Finished frames are kept. A background render "
                      "resumes from the scene as it was when it started; one in this session "
                      "continues with the scene as it is now")

    @classmethod
    def poll(cls, context):
        return not job.RUNNER.running and bool(job.RUNNER.resumable)

    def execute(self, context):
        try:
            job.RUNNER.start(context, None, resume=True)
        except job.JobError as exc:
            return _report_error(self, exc)
        _started(context)
        return {"FINISHED"}


class DLSSR_OT_cancel(bpy.types.Operator):
    bl_idname = "dlssr.cancel"
    bl_label = "Stop"
    bl_description = "Stop rendering. Finished frames are kept, render again to resume"

    def execute(self, context):
        job.RUNNER.cancel()
        return {"FINISHED"}


class DLSSR_OT_open_output(bpy.types.Operator):
    bl_idname = "dlssr.open_output"
    bl_label = "Open Output Folder"

    def execute(self, context):
        path = context.window_manager.dlssr_runtime.output_dir
        if not path or not os.path.isdir(path):
            self.report({"WARNING"}, "No output folder yet")
            return {"CANCELLED"}
        bpy.ops.wm.path_open(filepath=path)
        return {"FINISHED"}


class DLSSR_OT_show_window(bpy.types.Operator):
    bl_idname = "dlssr.show_window"
    bl_label = "Show Result"
    bl_description = ("Show the DLSS Render image. Keep User Interface never opens a window: an open "
                      "Image Editor is used, otherwise the 3D Viewport is taken over (Esc returns)")

    def invoke(self, context, event):
        img = bpy.data.images.get("Render Result")
        if img is None:
            self.report({"INFO"}, "Nothing rendered yet")
            return {"CANCELLED"}
        wm = context.window_manager
        editors = [a for win in wm.windows for a in win.screen.areas if a.type == "IMAGE_EDITOR"]
        for area in editors:
            if area.spaces.active.image == img:
                return {"FINISHED"}
        if editors:
            editors[0].spaces.active.image = img
            return {"FINISHED"}
        view = context.preferences.view
        saved = view.render_display_type
        if saved == "NONE":
            # Never spawn a window: take over an area in place, like Render Display "Image Editor".
            view.render_display_type = "AREA"
        before = {a.as_pointer() for win in wm.windows for a in win.screen.areas}
        try:
            with context.temp_override(**_takeover_context(context)):
                bpy.ops.render.view_show("INVOKE_DEFAULT")
        finally:
            view.render_display_type = saved
        for win in wm.windows:
            for area in win.screen.areas:
                if area.type == "IMAGE_EDITOR" and (area.as_pointer() not in before or
                                                    getattr(area.spaces.active.image, "type", "") == "RENDER_RESULT"):
                    area.spaces.active.image = img
                    return {"FINISHED"}
        return {"FINISHED"}


def _takeover_context(context):
    """Prefer the largest 3D Viewport, then the largest other area that is not Properties."""
    win = context.window
    areas = list(win.screen.areas)
    order = sorted(areas, key=lambda a: (a.type != "VIEW_3D", a.type in {"PROPERTIES", "OUTLINER",
                                                                          "STATUSBAR", "TOPBAR"},
                                         -(a.width * a.height)))
    area = order[0]
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    return {"window": win, "screen": win.screen, "area": area, "region": region}


class DLSSR_OT_queue_add(bpy.types.Operator):
    bl_idname = "dlssr.queue_add"
    bl_label = "Add Job"
    bl_description = "Add the current scene, camera and frame range to the queue"

    def execute(self, context):
        sc = context.scene
        item = sc.dlssr_queue.add()
        item.name = f"{sc.name} {sc.frame_start}-{sc.frame_end}"
        item.scene = sc
        item.view_layer = context.view_layer.name
        item.frame_start, item.frame_end = sc.frame_start, sc.frame_end
        sc.dlssr_queue_index = len(sc.dlssr_queue) - 1
        return {"FINISHED"}


class DLSSR_OT_queue_remove(bpy.types.Operator):
    bl_idname = "dlssr.queue_remove"
    bl_label = "Remove Job"

    @classmethod
    def poll(cls, context):
        return len(context.scene.dlssr_queue) > 0

    def execute(self, context):
        sc = context.scene
        sc.dlssr_queue.remove(sc.dlssr_queue_index)
        sc.dlssr_queue_index = max(0, min(sc.dlssr_queue_index, len(sc.dlssr_queue) - 1))
        return {"FINISHED"}


class DLSSR_OT_queue_move(bpy.types.Operator):
    bl_idname = "dlssr.queue_move"
    bl_label = "Move Job"
    direction: bpy.props.EnumProperty(items=[("UP", "Up", ""), ("DOWN", "Down", "")])

    def execute(self, context):
        sc = context.scene
        i = sc.dlssr_queue_index
        j = i - 1 if self.direction == "UP" else i + 1
        if 0 <= j < len(sc.dlssr_queue):
            sc.dlssr_queue.move(i, j)
            sc.dlssr_queue_index = j
        return {"FINISHED"}


classes = (DLSSR_OT_session_keys, DLSSR_OT_render, DLSSR_OT_render_queue, DLSSR_OT_resume, DLSSR_OT_cancel, DLSSR_OT_open_output,
           DLSSR_OT_show_window, DLSSR_OT_queue_add, DLSSR_OT_queue_remove, DLSSR_OT_queue_move)
