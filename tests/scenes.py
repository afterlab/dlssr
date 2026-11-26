"""Procedural test scenes. Run: blender-5.3 -b --factory-startup --python tests/scenes.py -- OUTDIR"""

import math
import os
import sys

import bpy


def _reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = 100
    scene.cycles.device = "GPU"
    scene.frame_start, scene.frame_end = 1, 1
    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.3
    scene.world = world
    return scene


def _cam(scene, loc, target=(0, 0, 0.5), name="Camera", lens=40):
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    cam.data.lens = lens
    scene.collection.objects.link(cam)
    cam.location = loc
    d = [t - l for t, l in zip(target, loc)]
    cam.rotation_euler = (math.atan2(math.hypot(d[0], d[1]), -d[2]), 0, math.atan2(d[1], d[0]) - math.pi / 2)
    scene.camera = cam
    return cam


def _light(scene, loc=(3, -3, 5), size=2.0, energy=800):
    l = bpy.data.objects.new("Area", bpy.data.lights.new("Area", "AREA"))
    l.data.size, l.data.energy = size, energy
    scene.collection.objects.link(l)
    l.location = loc
    l.rotation_euler = (math.radians(35), 0, math.radians(45))


def _mat(name, color=(0.8, 0.8, 0.8), rough=0.5, transmission=0.0, emission=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Transmission Weight"].default_value = transmission
    if emission:
        b.inputs["Emission Color"].default_value = (*color, 1)
        b.inputs["Emission Strength"].default_value = emission
    return m


def _add(op, mat=None, **kw):
    op(**kw)
    ob = bpy.context.object
    if mat:
        ob.data.materials.append(mat)
    return ob


def glass(scene):
    _add(bpy.ops.mesh.primitive_plane_add, _mat("floor", (0.6, 0.6, 0.6)), size=30)
    m = _add(bpy.ops.mesh.primitive_monkey_add, _mat("glass", (1, 1, 1), 0.02, 1.0), location=(0, 0, 1.1))
    m.modifiers.new("sub", "SUBSURF").levels = 2
    bpy.ops.object.shade_smooth()
    _add(bpy.ops.mesh.primitive_cube_add, _mat("red", (0.8, 0.1, 0.05), 0.4), size=1.0, location=(1.6, 1.2, 0.5))
    _add(bpy.ops.mesh.primitive_uv_sphere_add, _mat("lamp", (1, 0.7, 0.3), emission=8.0), radius=0.25, location=(-1.4, 1.5, 0.3))
    _light(scene)
    _cam(scene, (5.5, -6.5, 3.2), (0, 0, 0.9))


def moving(scene):
    glass(scene)
    cube = _add(bpy.ops.mesh.primitive_cube_add, _mat("blue", (0.1, 0.2, 0.9), 0.3), size=0.7, location=(-3, -1.5, 0.35))
    cube.name = "Mover"
    scene.frame_start, scene.frame_end = 1, 12
    cube.location.x = -3.0
    cube.keyframe_insert("location", frame=1)
    cube.location.x = 3.0
    cube.keyframe_insert("location", frame=12)
    for fc in cube.animation_data.action.layers[0].strips[0].channelbag(cube.animation_data.action.slots[0]).fcurves \
            if hasattr(cube.animation_data.action, "layers") else cube.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = "LINEAR"


def hair(scene):
    _add(bpy.ops.mesh.primitive_plane_add, _mat("floor", (0.35, 0.3, 0.25)), size=30)
    ball = _add(bpy.ops.mesh.primitive_uv_sphere_add, _mat("skin", (0.6, 0.4, 0.3)), radius=0.8, location=(0, 0, 0.9))
    ps = ball.modifiers.new("fur", "PARTICLE_SYSTEM").particle_system.settings
    ps.type = "HAIR"
    ps.count = 3000
    ps.hair_length = 0.35
    ps.child_type = "INTERPOLATED"
    ps.child_percent = 10        # viewport
    ps.rendered_child_count = 40  # render only: the viewport-based approach cannot show these
    ps.material = 1
    ball.data.materials.append(_mat("fur", (0.75, 0.55, 0.35), 0.35))
    # Grass: particle instances of a blade, render-only density
    ground = bpy.data.objects["Plane"]
    bpy.ops.mesh.primitive_cone_add(vertices=3, radius1=0.02, depth=0.25, location=(0, 0, -10))
    blade = bpy.context.object
    blade.name = "Blade"
    blade.data.materials.append(_mat("grass", (0.15, 0.5, 0.1), 0.6))
    gp = ground.modifiers.new("grass", "PARTICLE_SYSTEM").particle_system.settings
    gp.type = "HAIR"
    gp.count = 20000
    gp.hair_length = 0.25
    gp.render_type = "OBJECT"
    gp.instance_object = blade
    gp.particle_size = 1.0
    gp.use_rotations = True
    gp.rotation_mode = "NOR"
    gp.display_percentage = 5
    _light(scene)
    _cam(scene, (3.0, -3.6, 1.6), (0, 0, 0.7))


BUILDERS = {"glass": glass, "moving": moving, "hair": hair}


def main(outdir, names):
    os.makedirs(outdir, exist_ok=True)
    for name in names:
        scene = _reset()
        BUILDERS[name](scene)
        path = os.path.join(outdir, name + ".blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
        print("SCENE", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    main(argv[0], argv[1:] or list(BUILDERS))
