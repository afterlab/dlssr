"""Build the neutral showcase scene used for the README comparison and benchmarks.

    blender -b --factory-startup --python tests/showcase_scene.py -- docs/showcase/showcase.blend

A grey studio: glass, chrome, clay, a fur ball and a tray of small glass beads on a seamless
backdrop, lit by three area lights and a dim world. Everything is procedural (no textures), so the
file is small and the comparison can be re-rendered by anyone. The camera dollies slowly over 24
frames so animation timings include motion.
"""

import math
import os
import sys

import bpy


def mat(name, color=(0.5, 0.5, 0.5), rough=0.5, metal=0.0, transmission=0.0, ior=1.45,
        emission=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Transmission Weight"].default_value = transmission
    b.inputs["IOR"].default_value = ior
    if emission:
        b.inputs["Emission Color"].default_value = (1, 1, 1, 1)
        b.inputs["Emission Strength"].default_value = emission
    return m


def add(op, material=None, smooth=True, **kw):
    op(**kw)
    ob = bpy.context.object
    if material:
        ob.data.materials.append(material)
    if smooth and ob.type == "MESH":
        bpy.ops.object.shade_smooth()
    return ob


def main(out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.name = "Showcase"
    sc.render.engine = "CYCLES"
    sc.cycles.device = "GPU"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1920, 1080, 100
    sc.frame_start, sc.frame_end = 1, 24
    sc.render.fps = 24
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"

    world = bpy.data.worlds.new("Studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.004, 0.004, 0.005, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
    sc.world = world

    # Seamless backdrop: a plane bent up behind the objects.
    bpy.ops.mesh.primitive_plane_add(size=1)
    back = bpy.context.object
    back.name = "Backdrop"
    me = back.data
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.delete(bm, geom=bm.verts[:], context="VERTS")
    rows, cols = 40, 2
    verts = []
    for i in range(rows + 1):
        t = i / rows
        ang = t * math.pi / 2
        r = 3.0
        y = -6 + 12 * min(t * 1.6, 1.0) if t < 0.625 else 6 + r * math.sin((t - 0.625) / 0.375 * math.pi / 2)
        z = 0.0 if t < 0.625 else r - r * math.cos((t - 0.625) / 0.375 * math.pi / 2)
        verts.append([bm.verts.new((x, y, z)) for x in (-12, 12)])
    verts.append([bm.verts.new((x, 6 + 3.0, 14.0)) for x in (-12, 12)])  # straight wall above the curve
    for i in range(len(verts) - 1):
        bm.faces.new((verts[i][0], verts[i][1], verts[i + 1][1], verts[i + 1][0]))
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat("Backdrop", (0.05, 0.05, 0.055), 0.5))
    bpy.ops.object.shade_smooth()

    glass = mat("Glass", (1, 1, 1), 0.0, transmission=1.0, ior=1.45)
    chrome = mat("Chrome", (0.9, 0.9, 0.9), 0.08, metal=1.0)
    clay = mat("Clay", (0.62, 0.62, 0.62), 0.55)
    dark = mat("Graphite", (0.04, 0.04, 0.045), 0.35)
    light_strip = mat("Strip", (1, 1, 1), 0.5, emission=6.0)

    m = add(bpy.ops.mesh.primitive_monkey_add, glass, location=(0, 0.4, 1.05), rotation=(0, 0, math.radians(-15)))
    m.modifiers.new("sub", "SUBSURF").levels = 2
    m.name = "Glass Monkey"
    add(bpy.ops.mesh.primitive_cylinder_add, dark, location=(0, 0.4, 0.2), radius=0.75, depth=0.4, vertices=96).name = "Plinth"
    t = add(bpy.ops.mesh.primitive_torus_add, chrome, location=(-2.1, 0.9, 0.62), major_radius=0.55,
            minor_radius=0.2, rotation=(math.radians(70), 0, math.radians(30)), major_segments=96, minor_segments=32)
    t.name = "Chrome Torus"
    add(bpy.ops.mesh.primitive_uv_sphere_add, clay, location=(2.0, 1.3, 0.6), radius=0.6, segments=64, ring_count=32).name = "Clay Sphere"
    add(bpy.ops.mesh.primitive_cube_add, clay, location=(-1.0, 2.6, 0.45), size=0.9,
        rotation=(0, 0, math.radians(25))).name = "Clay Cube"
    add(bpy.ops.mesh.primitive_cylinder_add, light_strip, location=(0, 4.6, 1.6), radius=0.03, depth=7,
        rotation=(0, math.radians(90), 0)).name = "Light Strip"

    # Fur ball: particle hair with render-only children.
    fur = add(bpy.ops.mesh.primitive_uv_sphere_add, None, location=(1.15, -0.9, 0.42), radius=0.36, segments=48, ring_count=24)
    fur.name = "Fur Ball"
    hair = bpy.data.materials.new("Fur")
    hair.use_nodes = True
    nt = hair.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    hb = nt.nodes.new("ShaderNodeBsdfHairPrincipled")
    hb.inputs["Color"].default_value = (0.75, 0.75, 0.75, 1)
    nt.links.new(hb.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    fur.data.materials.append(clay)
    fur.data.materials.append(hair)
    ps = fur.modifiers.new("Fur", "PARTICLE_SYSTEM").particle_system.settings
    ps.type = "HAIR"
    ps.count = 3000
    ps.hair_length = 0.16
    ps.material = 2
    ps.child_type = "INTERPOLATED"
    ps.child_percent = 5
    ps.rendered_child_count = 40
    ps.root_radius = 0.6
    ps.tip_radius = 0.0
    ps.child_length = 1.0
    ps.roughness_2 = 0.05

    # Tray of glass beads.
    bead = mat("Beads", (1, 1, 1), 0.02, transmission=1.0, ior=1.5)
    for ix in range(6):
        for iy in range(4):
            add(bpy.ops.mesh.primitive_uv_sphere_add, bead, location=(-2.5 + ix * 0.26, -1.2 + iy * 0.26, 0.1),
                radius=0.1, segments=24, ring_count=12).name = f"Bead {ix}{iy}"

    def area(name, loc, rot, size, energy):
        l = bpy.data.objects.new(name, bpy.data.lights.new(name, "AREA"))
        l.data.shape = "RECTANGLE"
        l.data.size, l.data.size_y = size
        l.data.energy = energy
        l.location, l.rotation_euler = loc, rot
        sc.collection.objects.link(l)

    area("Key", (-3.5, -3.0, 4.5), (math.radians(45), 0, math.radians(-40)), (2.0, 1.0), 650)
    area("Rim", (3.5, 3.0, 3.0), (math.radians(-60), 0, math.radians(-135)), (0.6, 4.0), 1200)
    area("Top", (0.0, 1.5, 6.0), (0, 0, 0), (1.2, 1.2), 250)

    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    cam.data.lens = 42
    sc.collection.objects.link(cam)
    sc.camera = cam
    target = bpy.data.objects.new("Target", None)
    target.location = (0, 0.6, 0.65)
    sc.collection.objects.link(target)
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    cam.location = (1.0, -8.6, 2.5)
    cam.keyframe_insert("location", frame=1)
    cam.location = (-0.6, -8.2, 2.3)
    cam.keyframe_insert("location", frame=24)

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out), compress=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
