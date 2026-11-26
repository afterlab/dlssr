import bpy

from . import job, props


class DLSSRPanel:
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "render"
    COMPAT_ENGINES = {"CYCLES"}

    @classmethod
    def poll(cls, context):
        return context.scene.render.engine in cls.COMPAT_ENGINES


class RENDER_PT_dlssr(DLSSRPanel, bpy.types.Panel):
    bl_label = "DLSSR"
    bl_order = 100

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        s = context.scene.dlssr
        rt = context.window_manager.dlssr_runtime

        col = layout.column()
        col.prop(s, "quality")
        if s.quality == "CUSTOM":
            col.prop(s, "subframes")
        else:
            row = col.row()
            row.enabled = False
            row.label(text=f"{props.subframes_for(s)} subframes per frame")

        layout.use_property_split = False
        row = layout.row(align=True)
        row.scale_y = 1.4
        row.operator("dlssr.render", text="Render Image", icon="RENDER_STILL").mode = "STILL"
        row.operator("dlssr.render", text="Render Animation", icon="RENDER_ANIMATION").mode = "ANIMATION"

        if rt.running or rt.progress > 0 or rt.error or rt.message:
            box = layout.box()
            if rt.running:
                box.progress(factor=rt.progress, type="BAR",
                             text=f"{rt.detail}   {rt.eta + ' left' if rt.eta else ''}".strip() or "Starting")
                row = box.row(align=True)
                row.label(text=rt.label, icon="RENDER_RESULT")
                row.operator("dlssr.cancel", text="Stop", icon="CANCEL")
                if job.RUNNER.session:
                    box.label(text="Rendering in this session: Esc stops", icon="INFO")
            if rt.can_resume and not rt.running:
                row = box.row()
                row.scale_y = 1.2
                row.operator("dlssr.resume", icon="PLAY")
            if rt.error:
                box.label(text=rt.error, icon="ERROR")
            elif rt.message:
                box.label(text=rt.message, icon="INFO")
            row = box.row(align=True)
            row.operator("dlssr.show_window", text="Show Result", icon="IMAGE")
            row.operator("dlssr.open_output", text="Output Folder", icon="FILE_FOLDER")


class RENDER_PT_dlssr_passes(DLSSRPanel, bpy.types.Panel):
    bl_label = "Passes"
    bl_parent_id = "RENDER_PT_dlssr"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        from .worker.pass_denoise import denoise_names
        from .worker.passes_sweep import classify
        layout = self.layout
        scene = context.scene
        col = layout.column(align=True)
        col.label(text="Passes, compositor and output follow the scene, as with F12", icon="INFO")
        layers = [scene.view_layers[context.view_layer.name]] if scene.render.use_single_layer \
            else [v for v in scene.view_layers if v.use]
        for vl in layers:
            names, light = classify(scene, vl)
            names = [n for n in names if n not in ("Combined", "Noisy Image")]
            box = layout.box()
            box.label(text=vl.name, icon="RENDERLAYERS")
            body = box.column(align=True)
            if not names:
                body.label(text="Combined only")
            for i in range(0, len(names), 4):
                body.label(text=", ".join(names[i:i + 4]))
            dn = denoise_names(scene, vl) if scene.dlssr.denoise_passes else []
            if dn:
                box.label(text="Denoised: " + ", ".join(dn[:3]) + (" ..." if len(dn) > 3 else ""),
                          icon="SHADERFX")
            if light:
                warn = box.column(align=True)
                warn.alert = True
                warn.label(text="Light passes render at full cost:", icon="ERROR")
                for i in range(0, len(light), 3):
                    warn.label(text=", ".join(light[i:i + 3]))
        op = layout.operator("wm.context_set_enum", text="Edit View Layer Passes", icon="RENDERLAYERS")
        op.data_path = "space_data.context"
        op.value = "VIEW_LAYER"
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(scene.dlssr, "denoise_passes")
        col = layout.column(align=True)
        col.prop(scene.dlssr, "pass_samples")
        col.prop(scene.dlssr, "ao_samples")


class RENDER_PT_dlssr_steady(DLSSRPanel, bpy.types.Panel):
    bl_label = "Steady Glass & Noise"
    bl_parent_id = "RENDER_PT_dlssr"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.prop(context.scene.dlssr, "steady", text="")

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        s = context.scene.dlssr
        layout.active = s.steady
        layout.prop(s, "steady_strength")
        layout.label(text="Animations only. Blends motion-aligned neighbour frames", icon="INFO")


class DLSSR_UL_queue(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index=0):
        row = layout.row(align=True)
        row.prop(item, "enabled", text="")
        row.prop(item, "name", text="", emboss=False)
        if item.status:
            row.label(text=item.status)


class RENDER_PT_dlssr_queue(DLSSRPanel, bpy.types.Panel):
    bl_label = "Queue"
    bl_parent_id = "RENDER_PT_dlssr"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        sc = context.scene
        row = layout.row()
        row.template_list("DLSSR_UL_queue", "", sc, "dlssr_queue", sc, "dlssr_queue_index", rows=3)
        col = row.column(align=True)
        col.operator("dlssr.queue_add", text="", icon="ADD")
        col.operator("dlssr.queue_remove", text="", icon="REMOVE")
        col.separator()
        col.operator("dlssr.queue_move", text="", icon="TRIA_UP").direction = "UP"
        col.operator("dlssr.queue_move", text="", icon="TRIA_DOWN").direction = "DOWN"
        if sc.dlssr_queue and 0 <= sc.dlssr_queue_index < len(sc.dlssr_queue):
            item = sc.dlssr_queue[sc.dlssr_queue_index]
            box = layout.box()
            box.use_property_split = True
            box.use_property_decorate = False
            box.prop(item, "scene")
            sc2 = item.scene or sc
            box.prop_search(item, "view_layer", sc2, "view_layers")
            box.prop(item, "camera_mode")
            if item.camera_mode == "ONE":
                box.prop(item, "camera")
            box.prop(item, "use_scene_range")
            if not item.use_scene_range:
                r = box.row(align=True)
                r.prop(item, "frame_start")
                r.prop(item, "frame_end")
            box.prop(item, "output")
            box.prop(item, "quality")
        row = layout.row()
        row.scale_y = 1.3
        row.operator("dlssr.render_queue", icon="SEQ_STRIP_DUPLICATE")


class RENDER_PT_dlssr_advanced(DLSSRPanel, bpy.types.Panel):
    bl_label = "Advanced"
    bl_parent_id = "RENDER_PT_dlssr"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        s = context.scene.dlssr
        layout.prop(s, "render_in")
        layout.prop(s, "guides")
        layout.prop(s, "work_dir")


def draw_statusbar(self, context):
    rt = context.window_manager.dlssr_runtime
    if rt.running:
        self.layout.progress(factor=rt.progress, type="RING", text=f"DLSS {int(rt.progress * 100)}%")


classes = (RENDER_PT_dlssr, RENDER_PT_dlssr_passes, RENDER_PT_dlssr_steady, DLSSR_UL_queue,
           RENDER_PT_dlssr_queue, RENDER_PT_dlssr_advanced)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.STATUSBAR_HT_header.append(draw_statusbar)


def unregister():
    bpy.types.STATUSBAR_HT_header.remove(draw_statusbar)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
