import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parent
ART = ROOT / "art"
OUT = ROOT / "renders"
HDRI = Path(bpy.utils.resource_path("LOCAL")) / "datafiles" / "studiolights" / "world"
TEX = ROOT / "textures"
VEC = ROOT / "vectors"

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SCENE = args[0] if args else "tags"
QUALITY = args[1] if len(args) > 1 else "final"


def lin(hex_color):
    out = []
    for i in (0, 2, 4):
        c = int(hex_color.lstrip("#")[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


INDIGO, DEEP, STARCH, PAPER, CAMWOOD, OCHRE = (lin(h) for h in ("#1f2a66", "#131a44", "#f2e9d4", "#faf5ea", "#b5452b", "#dba23a"))


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for device in prefs.devices:
        device.use = True
    scene.cycles.device = "GPU"
    scene.cycles.samples = 48 if QUALITY == "draft" else 320
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 2800
    scene.render.resolution_y = 1750
    scene.render.resolution_percentage = 40 if QUALITY == "draft" else 100
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -1.3
    scene.render.image_settings.file_format = "PNG"
    return scene


def bsdf_input(node, *names):
    for name in names:
        if name in node.inputs:
            return node.inputs[name]
    return None


def grain(nodes, links, bsdf, scale=900, strength=0.04):
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 8
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = 0.001
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def material(name, color, rough=0.5, metal=0.0, bump=None, sheen=0.0, spec=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf_input(bsdf, "Specular IOR Level", "Specular").default_value = spec
    if sheen:
        bsdf_input(bsdf, "Sheen Weight", "Sheen").default_value = sheen
    if bump:
        grain(nodes, links, bsdf, *bump)
    return mat


def mottled(name, a, b, rough=0.8, scale=4.0, bump=(300, 0.1)):
    mat = material(name, a, rough, bump=bump)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 6
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*a, 1)
    ramp.color_ramp.elements[1].color = (*b, 1)
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], nodes["Principled BSDF"].inputs["Base Color"])
    return mat


def printed(name, art, rough=0.8, bump=(1100, 0.035), sheen=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(ART / f"{art}.png"), check_existing=True)
    tex.interpolation = "Cubic"
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = rough
    bsdf_input(bsdf, "Specular IOR Level", "Specular").default_value = 0.3
    if sheen:
        bsdf_input(bsdf, "Sheen Weight", "Sheen").default_value = sheen
    grain(nodes, links, bsdf, *bump)
    return mat


def empty(name, loc, rot=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    obj.location = loc
    obj.rotation_euler = [math.radians(r) for r in rot]
    bpy.context.collection.objects.link(obj)
    return obj


def box(name, size, loc, mat, bevel=0.0, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=[math.radians(r) for r in rot])
    obj = bpy.context.object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(scale=True)
    if bevel:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 4
        bpy.ops.object.shade_smooth()
    obj.data.materials.append(mat)
    if parent:
        obj.parent = parent
    return obj


def plane(name, size, loc, mat, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=[math.radians(r) for r in rot])
    obj = bpy.context.object
    obj.name = name
    obj.scale = (size[0], size[1], 1)
    bpy.ops.object.transform_apply(scale=True)
    obj.data.materials.append(mat)
    if parent:
        obj.parent = parent
    return obj


def strip(name, length, width, profile, mat, segments=240):
    verts, faces = [], []
    for i in range(segments + 1):
        t = i / segments
        x = (t - 0.5) * length
        z = profile(t)
        verts += [(x, -width / 2, z), (x, width / 2, z)]
        if i:
            a = 2 * (i - 1)
            faces.append((a, a + 2, a + 3, a + 1))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    uv = mesh.uv_layers.new()
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            v = mesh.loops[li].vertex_index
            uv.data[li].uv = ((v // 2) / segments, v % 2)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = True
    return obj


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def card(name, art, size, thickness, loc, rot, edge):
    holder = empty(name, loc, rot)
    box(f"{name}-stock", (size[0], size[1], thickness), (0, 0, thickness / 2), material(f"{name}-edge", edge, 0.85), parent=holder)
    plane(f"{name}-face", size, (0, 0, thickness + 0.00001), printed(f"{name}-print", art), parent=holder)
    return holder


def world(hdri="interior.exr", strength=0.3, rot=0.0):
    w = bpy.data.worlds.new("world")
    bpy.context.scene.world = w
    w.use_nodes = True
    nodes, links = w.node_tree.nodes, w.node_tree.links
    env = nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(str(HDRI / hdri))
    mapping = nodes.new("ShaderNodeMapping")
    coord = nodes.new("ShaderNodeTexCoord")
    mapping.inputs["Rotation"].default_value[2] = math.radians(rot)
    links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    links.new(env.outputs["Color"], nodes["Background"].inputs["Color"])
    nodes["Background"].inputs["Strength"].default_value = strength


def sun(rot, strength, angle=1.5, color=(1.0, 0.93, 0.82)):
    bpy.ops.object.light_add(type="SUN", rotation=[math.radians(r) for r in rot])
    light = bpy.context.object
    light.data.energy = strength
    light.data.angle = math.radians(angle)
    light.data.color = color
    return light


def area(loc, rot, size, power, color=(1.0, 0.97, 0.92)):
    bpy.ops.object.light_add(type="AREA", location=loc, rotation=[math.radians(r) for r in rot])
    light = bpy.context.object
    light.data.size = size
    light.data.energy = power
    light.data.color = color
    return light


def camera(loc, target, lens=50, fstop=5.6, focus=None):
    bpy.ops.object.camera_add(location=loc)
    cam = bpy.context.object
    cam.data.lens = lens
    aim = empty("aim", target)
    con = cam.constraints.new("TRACK_TO")
    con.target = aim
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = fstop
    cam.data.dof.focus_object = focus or aim
    bpy.context.scene.camera = cam
    return cam


def tags():
    reset()
    plane("wall", (3, 3), (0, 0.02, 0), mottled("wall", OCHRE, tuple(c * 0.93 for c in OCHRE), 0.9, 3, (220, 0.05)), rot=(90, 0, 0))
    string = material("string", CAMWOOD, 0.7, sheen=0.4)
    eyelet = material("eyelet", (0.75, 0.6, 0.35), 0.3, metal=1.0)
    size = (0.075, 0.135)
    spots = [(-0.105, 0.0, -0.012, 7, -6), (0.0, -0.012, 0.022, -4, 9), (0.102, -0.004, -0.03, 5, -3)]
    for (x, y, z, rz, ry), art in zip(spots, ("tag-camwood", "tag-indigo", "tag-starch")):
        top = z + size[1] / 2 - 0.0095
        h = empty(art, (x, y, top), (90, ry, rz))
        box(f"{art}-stock", (size[0], size[1], 0.0006), (0, -size[1] / 2 + 0.0095, -0.0003), material(f"{art}-edge", STARCH, 0.85), bevel=0.0003, parent=h)
        plane(f"{art}-face", size, (0, -size[1] / 2 + 0.0095, 0.00001), printed(art, art), parent=h)
        bpy.ops.mesh.primitive_torus_add(major_radius=0.0034, minor_radius=0.0011, location=(0, 0, 0.0002))
        ring = bpy.context.object
        ring.parent = h
        ring.data.materials.append(eyelet)
        bpy.ops.object.shade_smooth()
        bpy.ops.mesh.primitive_cylinder_add(radius=0.0008, depth=0.4, location=(x, y - 0.001, top + 0.2))
        cord = bpy.context.object
        cord.data.materials.append(string)
        bpy.ops.object.shade_smooth()
    area((-0.5, -0.6, 0.45), (55, 0, -40), 0.9, 40)
    area((0.6, -0.5, -0.2), (100, 0, 50), 1.2, 6, (0.95, 0.96, 1.0))
    sun((48, -24, -30), 2.2, 2.0)
    world("interior.exr", 0.15)
    camera((0, -0.62, 0.0), (0, 0, 0.0), lens=55, fstop=6.3)


def packed_box(name, kind, size, loc, rot):
    w, d, h = size
    holder = empty(name, loc, rot)
    color = OCHRE if kind == "ochre" else CAMWOOD
    box(f"{name}-body", (w, d, h), (0, 0, h / 2), material(f"{name}-card", color, 0.85, bump=(500, 0.06)), bevel=0.0015, parent=holder)
    plane(f"{name}-top", (w - 0.002, d - 0.002), (0, 0, h + 0.0001), printed(f"{name}-top", f"box-{kind}-top", bump=(500, 0.06)), parent=holder)
    plane(f"{name}-front", (w - 0.002, h - 0.002), (0, -d / 2 - 0.0001, h / 2), printed(f"{name}-front", f"box-{kind}-front", bump=(500, 0.06)), parent=holder, rot=(90, 0, 0))
    plane(f"{name}-side", (d - 0.002, h - 0.002), (w / 2 + 0.0001, 0, h / 2), printed(f"{name}-side", f"box-{kind}-side", bump=(500, 0.06)), parent=holder, rot=(90, 0, 90))
    return holder


def boxes():
    reset()
    plane("ground", (8, 8), (0, 0, 0), mottled("concrete", (0.32, 0.31, 0.29), (0.24, 0.235, 0.22), 0.9, 9, (160, 0.25)))
    packed_box("b1", "ochre", (0.30, 0.21, 0.12), (-0.05, 0.06, 0), (0, 0, 14))
    packed_box("b2", "camwood", (0.30, 0.21, 0.12), (0.24, -0.17, 0), (0, 0, -22))
    sun((38, 0, 128), 7.0, 1.2)
    world("courtyard.exr", 0.35, 60)
    camera((0.84, -1.02, 0.78), (0.1, -0.07, 0.04), lens=50, fstop=8)


def tape():
    reset()
    plane("ground", (4, 4), (0, 0, 0), mottled("paper", STARCH, tuple(c * 0.96 for c in STARCH), 0.85, 5, (900, 0.04)))
    tm = lambda a: printed(a, a, 0.42, (1500, 0.02))
    s1 = strip("t1", 1.2, 0.055, lambda t: 0.0002, tm("tape-indigo"))
    s1.rotation_euler = (0, 0, math.radians(-28))
    s1.location = (0.0, 0.03, 0)
    s2 = strip("t2", 1.2, 0.055, lambda t: 0.0006 + 0.045 * max(0.0, (t - 0.58) / 0.42) ** 1.6, tm("tape-starch"))
    s2.rotation_euler = (0, 0, math.radians(34))
    s2.location = (0.02, -0.02, 0)
    s3 = strip("t3", 1.2, 0.055, lambda t: 0.001, tm("tape-camwood"))
    s3.rotation_euler = (0, 0, math.radians(-8))
    s3.location = (0.0, -0.13, 0)
    sun((62, 0, -55), 3.6, 1.0)
    world("interior.exr", 0.2)
    camera((-0.18, -0.36, 0.3), (0.03, -0.03, 0.0), lens=45, fstop=4.0)


def flatlay():
    reset()
    plane("ground", (4, 4), (0, 0, 0), mottled("felt", DEEP, tuple(c * 0.85 for c in DEEP), 0.95, 8, (700, 0.08)))
    card("letter", "letter", (0.21, 0.297), 0.0003, (-0.16, 0.01, 0), (0, 0, 4), PAPER)
    nb = empty("notebook", (0.1, 0.05, 0), (0, 0, -9))
    box("nb-body", (0.148, 0.207, 0.012), (0, 0, 0.006), material("pages", PAPER, 0.9), parent=nb)
    plane("nb-cover", (0.149, 0.208), (0, 0, 0.0122), printed("nb-cover", "notebook", 0.75), parent=nb)
    card("card-a", "card-front", (0.089, 0.051), 0.0006, (0.04, -0.15, 0), (0, 0, 12), INDIGO)
    card("card-b", "card-back", (0.089, 0.051), 0.0006, (0.17, -0.13, 0), (0, 0, -6), STARCH)
    t = strip("tape", 0.5, 0.055, lambda u: 0.0003 + 0.0121 * smooth(min(u - 0.24, 0.76 - u) / 0.1), printed("tape", "tape-camwood", 0.42))
    t.rotation_euler = (0, 0, math.radians(68))
    t.location = (0.1, 0.06, 0)
    area((-0.7, 0.5, 0.9), (35, -38, 0), 1.4, 60)
    area((0.6, -0.6, 0.8), (-40, 30, 0), 1.2, 8, (0.92, 0.95, 1.0))
    world("interior.exr", 0.08, 120)
    camera((0.0, -0.3, 0.78), (0.0, -0.02, 0), lens=50, fstop=7.1)


def posters():
    reset()
    plane("wall", (6, 4), (0, 0.0, 1.0), mottled("plaster", (0.62, 0.55, 0.45), (0.5, 0.43, 0.34), 0.95, 3, (120, 0.3)), rot=(90, 0, 0))
    plane("ground", (6, 4), (0, -2, 0), mottled("pavement", (0.3, 0.29, 0.27), (0.22, 0.21, 0.2), 0.9, 12, (90, 0.3)))
    for x, art, rz in ((-0.34, "poster-ochre", 0.6), (0.34, "poster-indigo", -0.4)):
        h = empty(art, (x, -0.002, 1.05), (90, rz, 0))
        plane(f"{art}-face", (0.594, 0.84), (0, 0, 0), printed(art, art, 0.7, (420, 0.12)), parent=h)
    pole = material("pole", (0.03, 0.03, 0.03), 0.5)
    box("pole", (0.06, 0.06, 4), (-1.4, -1.4, 2), pole)
    box("bar", (2.6, 0.04, 0.04), (-0.4, -1.5, 2.6), pole, rot=(0, -18, 0))
    sun((52, 0, -38), 4.5, 0.8)
    world("city.exr", 0.4, 30)
    camera((0.25, -2.9, 1.15), (0.0, 0, 1.03), lens=60, fstop=9)


def cloth():
    reset()
    scene = bpy.context.scene
    plane("floor", (6, 6), (0, 0, 0), mottled("floor", STARCH, tuple(c * 0.94 for c in STARCH), 0.9, 4, (500, 0.03)))
    plane("back", (6, 3), (0, 0.9, 1.5), material("back", STARCH, 0.9), rot=(90, 0, 0))
    block = box("block", (0.36, 0.36, 0.36), (0, 0, 0.18), material("block", STARCH, 0.85))
    block.modifiers.new("collision", "COLLISION")
    block.collision.thickness_outer = 0.004
    floor = bpy.data.objects["floor"]
    floor.modifiers.new("collision", "COLLISION")
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=90, y_subdivisions=90, size=0.9, location=(0.04, -0.03, 0.42), rotation=(0, 0, math.radians(12)))
    fabric = bpy.context.object
    fabric.name = "fabric"
    fabric.data.materials.append(printed("fabric", "cloth", 0.9, (2400, 0.12), sheen=0.6))
    cl = fabric.modifiers.new("cloth", "CLOTH")
    cl.settings.quality = 8
    cl.settings.mass = 0.15
    cl.settings.tension_stiffness = 12
    cl.settings.compression_stiffness = 12
    cl.settings.bending_stiffness = 0.4
    cl.collision_settings.distance_min = 0.003
    cl.collision_settings.use_self_collision = True
    cl.collision_settings.self_distance_min = 0.003
    cl.point_cache.frame_end = 70
    sub = fabric.modifiers.new("sub", "SUBSURF")
    sub.levels = sub.render_levels = 1
    sol = fabric.modifiers.new("solid", "SOLIDIFY")
    sol.thickness = 0.0015
    bpy.ops.object.shade_smooth()
    scene.frame_start, scene.frame_end = 1, 70
    for f in range(1, 71):
        scene.frame_set(f)
    area((-0.9, -0.5, 1.2), (40, -40, 0), 1.6, 160)
    area((0.9, -0.9, 0.6), (-60, 40, 0), 1.0, 25, (0.95, 0.96, 1.0))
    world("interior.exr", 0.2)
    camera((0.55, -1.25, 0.72), (0.0, 0.0, 0.2), lens=55, fstop=8)


def pbr(name, asset, res="2k", scale=(1.0, 1.0), rough=1.0, normal=1.0, bump=0.1, coat=0.0, coords="UV"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (*scale, 1)
    links.new(coord.outputs[coords], mapping.inputs["Vector"])

    def tex(kind, color=False):
        t = nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(str(TEX / f"{asset}_{kind}_{res}.jpg"), check_existing=True)
        if not color:
            t.image.colorspace_settings.name = "Non-Color"
        if coords == "Object":
            t.projection = "BOX"
            t.projection_blend = 0.2
        links.new(mapping.outputs["Vector"], t.inputs["Vector"])
        return t

    links.new(tex("diff", True).outputs["Color"], bsdf.inputs["Base Color"])
    r = nodes.new("ShaderNodeMath")
    r.operation = "MULTIPLY"
    r.inputs[1].default_value = rough
    links.new(tex("rough").outputs["Color"], r.inputs[0])
    links.new(r.outputs["Value"], bsdf.inputs["Roughness"])
    nm = nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = normal
    links.new(tex("nor_gl").outputs["Color"], nm.inputs["Color"])
    bp = nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.002
    links.new(tex("disp").outputs["Color"], bp.inputs["Height"])
    links.new(nm.outputs["Normal"], bp.inputs["Normal"])
    links.new(bp.outputs["Normal"], bsdf.inputs["Normal"])
    if coat:
        bsdf_input(bsdf, "Coat Weight").default_value = coat
        bsdf_input(bsdf, "Coat Roughness").default_value = 0.12
    return mat


def wood(name, scale=(1.0, 1.0)):
    return pbr(name, "wood_table_001", "4k", scale, 0.75, 0.8, 0.15, 0.25)


def pattern(name, art, per_meter=4.0, coords="Object", rough=0.75, sheen=0.0, fibre=(1400, 0.04)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (per_meter, per_meter, per_meter)
    links.new(coord.outputs[coords], mapping.inputs["Vector"])
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(ART / f"{art}.png"), check_existing=True)
    tex.interpolation = "Cubic"
    if coords == "Object":
        tex.projection = "BOX"
        tex.projection_blend = 0.05
    links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = rough
    bsdf_input(bsdf, "Specular IOR Level", "Specular").default_value = 0.35
    if sheen:
        bsdf_input(bsdf, "Sheen Weight", "Sheen").default_value = sheen
    grain(nodes, links, bsdf, *fibre)
    return mat


def sheet(name, size, loc, mat, rot=(0, 0, 0), wave=0.003, parent=None):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=80, y_subdivisions=80, size=1, location=loc, rotation=[math.radians(r) for r in rot])
    obj = bpy.context.object
    obj.name = name
    obj.scale = (size[0], size[1], 1)
    bpy.ops.object.transform_apply(scale=True)
    if wave:
        t = bpy.data.textures.new(f"{name}-wave", "CLOUDS")
        t.noise_scale = 0.18
        d = obj.modifiers.new("wave", "DISPLACE")
        d.texture = t
        d.strength = wave
        d.mid_level = 0.5
    bpy.ops.object.shade_smooth()
    obj.data.materials.append(mat)
    if parent:
        obj.parent = parent
    return obj


def wrapped(name, art, size, loc, rot, per_meter=5.0, ribbon=None):
    w, d, h = size
    holder = empty(name, loc, rot)
    box(f"{name}-body", (w, d, h), (0, 0, h / 2), pattern(f"{name}-wrap", art, per_meter), bevel=0.002, parent=holder)
    if ribbon:
        rib = material(f"{name}-ribbon", ribbon, 0.45, sheen=0.4)
        box(f"{name}-rib-a", (w + 0.003, 0.018, h + 0.003), (0, 0, h / 2), rib, parent=holder)
        box(f"{name}-rib-b", (0.018, d + 0.003, h + 0.003), (0, 0, h / 2), rib, parent=holder)
    return holder


def sun_azimuth(image):
    import numpy as np
    w, h = image.size
    px = np.array(image.pixels[:]).reshape(h, w, 4)
    lum = px[..., :3].sum(-1)
    y, x = np.unravel_index(lum.argmax(), lum.shape)
    return math.degrees((x / w - 0.5) * 2 * math.pi)


def hdri(path, strength=0.6, rot=0.0, aim=None):
    if aim is not None:
        phi = sun_azimuth(bpy.data.images.load(str(path), check_existing=True))
        sun_az = math.degrees(math.atan2(math.sin(math.radians(phi)), -math.cos(math.radians(phi))))
        rot = sun_az - aim
    w = bpy.data.worlds.new("world")
    bpy.context.scene.world = w
    w.use_nodes = True
    nodes, links = w.node_tree.nodes, w.node_tree.links
    env = nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(str(path))
    mapping = nodes.new("ShaderNodeMapping")
    coord = nodes.new("ShaderNodeTexCoord")
    mapping.inputs["Rotation"].default_value[2] = math.radians(rot)
    links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    links.new(env.outputs["Color"], nodes["Background"].inputs["Color"])
    nodes["Background"].inputs["Strength"].default_value = strength


PALETTE = {
    "indigo": "#1f2a66", "deep": "#131a44", "starch": "#f2e9d4", "camwood": "#b5452b", "ochre": "#dba23a",
    "white": "#fbfaf6", "red": "#d6342b", "pink": "#ef8fb0", "coral": "#f26b4f", "green": "#2f7d4f", "cocoa": "#5a3522", "kola": "#8a2f3a",
}
SVG = {}


def import_svg(name):
    before = set(bpy.data.objects)
    bpy.ops.import_curve.svg(filepath=str(VEC / f"{name}.svg"))
    new = [o for o in bpy.data.objects if o not in before]
    bpy.ops.object.select_all(action="DESELECT")
    for o in new:
        o.select_set(True)
    bpy.context.view_layer.objects.active = new[0]
    if len(new) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    bpy.ops.object.convert(target="MESH")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    mesh = obj.data
    mesh.use_fake_user = True
    coll = obj.users_collection[0]
    bpy.data.objects.remove(obj)
    if coll != bpy.context.scene.collection and not coll.objects:
        bpy.data.collections.remove(coll)
    return mesh


def svg_mesh(name):
    if name in SVG:
        return SVG[name]
    if "_cal" not in SVG:
        frame = import_svg("_frame")
        xs = [v.co.x for v in frame.vertices]
        ys = [v.co.y for v in frame.vertices]
        SVG["_cal"] = (min(xs), max(ys), (max(xs) - min(xs)) / 600)
    mesh = import_svg(name)
    x0, y1, px = SVG["_cal"]
    mesh.transform(Matrix.Translation((-x0, -y1, 0)))
    mesh.transform(Matrix.Scale(1 / px, 4))
    SVG[name] = mesh
    return mesh


def ink_material(name, colour, rough=0.55):
    return material(name, lin(PALETTE[colour]), rough, bump=(1400, 0.03), spec=0.45)


def ink(name, pattern, colours, size, tile, parent, z=0.0003, phase=(0.3, 0.2)):
    w, h = size
    for i, colour in enumerate(colours):
        src = svg_mesh(f"{pattern}-{i}")
        bm = bmesh.new()
        unit = tile / 600
        nx, ny = int(w / tile) + 3, int(h / tile) + 3
        ox, oy = -w / 2 - tile * (1 + phase[0]), h / 2 + tile * (1 + phase[1])
        for ix in range(nx):
            for iy in range(ny):
                part = src.copy()
                part.transform(Matrix.Translation((ox + ix * tile, oy - iy * tile, 0)) @ Matrix.Scale(unit, 4))
                bm.from_mesh(part)
                bpy.data.meshes.remove(part)
        for co, no in (((w / 2, 0, 0), (1, 0, 0)), ((-w / 2, 0, 0), (-1, 0, 0)), ((0, h / 2, 0), (0, 1, 0)), ((0, -h / 2, 0), (0, -1, 0))):
            geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
            bmesh.ops.bisect_plane(bm, geom=geom, plane_co=co, plane_no=no, clear_outer=True)
        mesh = bpy.data.meshes.new(f"{name}-{i}")
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(f"{name}-{i}", mesh)
        bpy.context.collection.objects.link(obj)
        obj.parent = parent
        obj.location = (0, 0, z + i * 0.00005)
        obj.data.materials.append(ink_material(f"{name}-{i}-ink", colour))
    return parent


def art(name, artwork, colours, size, parent, z=0.0003, doc=(1200, 400)):
    w, h = size
    for i, colour in enumerate(colours):
        mesh = svg_mesh(f"{artwork}-{i}").copy()
        mesh.transform(Matrix.Translation((0, 600 - doc[1], 0)))
        mesh.transform(Matrix.Translation((-w / 2, h / 2, 0)) @ Matrix.Scale(w / doc[0], 4))
        mesh.materials.clear()
        obj = bpy.data.objects.new(f"{name}-{i}", mesh)
        bpy.context.collection.objects.link(obj)
        obj.parent = parent
        obj.location = (0, 0, z + i * 0.00005)
        obj.data.materials.append(ink_material(f"{name}-{i}-ink", colour, 0.5))


FACES = (("top", (0, 0, 1), (0, 0, 0)), ("front", (0, -1, 0.5), (90, 0, 0)), ("back", (0, 1, 0.5), (90, 0, 180)), ("right", (1, 0, 0.5), (90, 0, 90)), ("left", (-1, 0, 0.5), (90, 0, -90)))


def printed_box(name, pattern, colours, size, loc, rot, tile=0.1):
    w, d, h = size
    holder = empty(name, loc, rot)
    box(f"{name}-body", (w, d, h), (0, 0, h / 2), material(f"{name}-card", lin(PALETTE[colours[0]]), 0.8, bump=(1400, 0.03)), bevel=0.0015, parent=holder)
    for k, (face, (fx, fy, fz), r) in enumerate(FACES):
        fw = {"top": w, "front": w, "back": w, "right": d, "left": d}[face] - 0.004
        fh = {"top": d}.get(face, h) - 0.004
        f = empty(f"{name}-{face}", (fx * w / 2, fy * d / 2, fz * h), r)
        f.parent = holder
        ink(f"{name}-{face}", pattern, colours[1:], (fw, fh), tile, f, phase=(k * 0.37 % 1, k * 0.61 % 1))
    return holder


def printed_sheet(name, pattern, colours, size, loc, rot, tile=0.1, thickness=0.0004):
    holder = empty(name, loc, rot)
    box(f"{name}-paper", (size[0], size[1], thickness), (0, 0, thickness / 2), material(f"{name}-paper", lin(PALETTE[colours[0]]), 0.85, bump=(1400, 0.04)), parent=holder)
    face = empty(f"{name}-face", (0, 0, thickness), (0, 0, 0))
    face.parent = holder
    ink(name, pattern, colours[1:], size, tile, face, z=0.00005)
    return holder


def model(asset, loc, rot=(0, 0, 0), scale=1.0):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(TEX / "models" / asset / f"{asset}_1k.gltf"))
    new = [o for o in bpy.data.objects if o not in before]
    holder = empty(asset, loc, rot)
    holder.scale = (scale, scale, scale)
    for o in new:
        if o.parent is None:
            o.parent = holder
    return holder


def woodtable():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.exposure = -2.1
    top = plane("table", (1.8, 1.1), (0, 0.15, 0), wood("oak", (1.3, 0.8)))
    box("table-body", (1.8, 1.1, 0.045), (0, 0.15, -0.0226), wood("oak-edge", (1.3, 0.8)), bevel=0.004)
    plane("wall", (6, 3), (0, 1.1, 1.0), mottled("plaster", lin("#e9e1d2"), lin("#ddd3c1"), 0.95, 3, (220, 0.2)), rot=(90, 0, 0))
    plane("floor", (8, 8), (0, 0, -0.75), material("floor", lin("#3a2f27"), 0.7))
    packed_box("b1", "ochre", (0.30, 0.21, 0.12), (-0.12, 0.2, 0), (0, 0, 9))
    packed_box("b2", "camwood", (0.30, 0.21, 0.12), (0.17, -0.03, 0), (0, 0, -16))
    card("c1", "card-front", (0.085, 0.055), 0.0006, (-0.12, -0.2, 0), (0, 0, 18), STARCH)
    area((-1.1, 0.2, 0.9), (0, -58, 12), 1.4, 200, (1.0, 0.92, 0.82))
    area((0.9, -0.9, 0.6), (62, 0, 40), 1.2, 35, (0.92, 0.95, 1.0))
    hdri(TEX / "photo_studio_loft_hall_2k.hdr", 0.45, 150)
    camera((0.66, -1.62, 0.52), (0.0, 0.04, 0.06), lens=85, fstop=3.2, focus=None)
    focus = empty("focus", (0.12, -0.14, 0.07))
    bpy.context.scene.camera.data.dof.focus_object = focus


def drape():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.exposure = -1.8
    floor = plane("floor", (6, 6), (0, 0, 0), pbr("hessian", "hessian_230", scale=(10, 10), bump=0.2))
    plane("back", (6, 3), (0, 0.9, 1.5), pbr("plaster-back", "beige_wall_001", scale=(3, 1.5), bump=0.2), rot=(90, 0, 0))
    block = box("block", (0.4, 0.36, 0.42), (0, 0, 0.21), wood("block-wood", (0.4, 0.4)), bevel=0.004)
    block.modifiers.new("collision", "COLLISION")
    block.collision.thickness_outer = 0.004
    floor.modifiers.new("collision", "COLLISION")
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=100, y_subdivisions=100, size=1.0, location=(0.05, -0.04, 0.48), rotation=(0, 0, math.radians(14)))
    fabric = bpy.context.object
    fabric.name = "fabric"
    fabric.data.materials.append(pattern("fabric-ink", "pattern-starch", 3.0, "UV", 0.9, 0.6, (2400, 0.12)))
    cl = fabric.modifiers.new("cloth", "CLOTH")
    cl.settings.quality = 8
    cl.settings.mass = 0.15
    cl.settings.tension_stiffness = 12
    cl.settings.compression_stiffness = 12
    cl.settings.bending_stiffness = 0.4
    cl.collision_settings.distance_min = 0.003
    cl.collision_settings.use_self_collision = True
    cl.collision_settings.self_distance_min = 0.003
    cl.point_cache.frame_end = 70
    sub = fabric.modifiers.new("sub", "SUBSURF")
    sub.levels = sub.render_levels = 1
    sol = fabric.modifiers.new("solid", "SOLIDIFY")
    sol.thickness = 0.0015
    bpy.ops.object.shade_smooth()
    scene.frame_start, scene.frame_end = 1, 70
    for f in range(1, 71):
        scene.frame_set(f)
    area((-1.0, -0.4, 1.2), (40, -42, 0), 1.6, 170, (1.0, 0.93, 0.84))
    area((0.9, -0.9, 0.6), (-60, 40, 0), 1.0, 22, (0.93, 0.95, 1.0))
    hdri(TEX / "photo_studio_loft_hall_2k.hdr", 0.35, 40)
    camera((0.6, -1.35, 0.78), (0.0, 0.0, 0.24), lens=55, fstop=5.6)


def fabric(name, art, repeats=(4.0, 4.0), sheen=0.6, glow=0.12, coords="UV", per_meter=3.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    out = nodes["Material Output"]
    bsdf = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (*repeats, 1) if coords == "UV" else (per_meter, per_meter, per_meter)
    links.new(coord.outputs[coords], mapping.inputs["Vector"])
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(ART / f"{art}.png"), check_existing=True)
    tex.interpolation = "Cubic"
    if coords == "Object":
        tex.projection = "BOX"
        tex.projection_blend = 0.1
    links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.88
    bsdf_input(bsdf, "Specular IOR Level", "Specular").default_value = 0.25
    bsdf_input(bsdf, "Sheen Weight", "Sheen").default_value = sheen
    grain(nodes, links, bsdf, 2600, 0.08)
    if glow:
        tl = nodes.new("ShaderNodeBsdfTranslucent")
        links.new(tex.outputs["Color"], tl.inputs["Color"])
        mix = nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = glow
        links.new(bsdf.outputs["BSDF"], mix.inputs[1])
        links.new(tl.outputs["BSDF"], mix.inputs[2])
        links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def roll(name, art, radius, length, loc, rz=0.0, turns=3.0):
    seg, rings = 160, 2
    verts, faces, uvs = [], [], []
    for j in range(rings):
        x = (j / (rings - 1) - 0.5) * length
        for i in range(seg + 1):
            a = i / seg * 2 * math.pi
            verts.append((x, radius * math.cos(a), radius * math.sin(a)))
    for i in range(seg):
        a, b = i, seg + 1 + i
        faces.append((a, a + 1, b + 1, b))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    uv = mesh.uv_layers.new()
    circ = 2 * math.pi * radius
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            v = mesh.loops[li].vertex_index
            j, i = divmod(v, seg + 1)
            uv.data[li].uv = (i / seg * circ / length * turns, j * turns)
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (loc[0], loc[1], loc[2] + radius)
    obj.rotation_euler = (0, 0, math.radians(rz))
    obj.data.materials.append(fabric(f"{name}-cloth", art, (1.0, 1.0), glow=0.0))
    end = material(f"{name}-end", (0.6, 0.55, 0.5), 0.9)
    layers = bpy.data.materials.new(f"{name}-layers")
    layers.use_nodes = True
    ln, ll = layers.node_tree.nodes, layers.node_tree.links
    wave = ln.new("ShaderNodeTexWave")
    wave.wave_type = "RINGS"
    wave.inputs["Scale"].default_value = 40 / radius * 0.06
    wave.inputs["Distortion"].default_value = 1.5
    tex = ln.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(ART / f"{art}.png"), check_existing=True)
    ramp = ln.new("ShaderNodeMixRGB")
    ramp.blend_type = "MULTIPLY"
    ramp.inputs["Fac"].default_value = 0.6
    ll.new(tex.outputs["Color"], ramp.inputs[1])
    ll.new(wave.outputs["Color"], ramp.inputs[2])
    ll.new(ramp.outputs["Color"], ln["Principled BSDF"].inputs["Base Color"])
    ln["Principled BSDF"].inputs["Roughness"].default_value = 0.95
    for side in (-1, 1):
        bpy.ops.mesh.primitive_circle_add(vertices=96, radius=radius * 0.995, fill_type="NGON", location=(side * length / 2, 0, 0), rotation=(0, math.radians(90 * side), 0))
        cap = bpy.context.object
        cap.parent = obj
        cap.data.materials.append(layers)
        bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=radius * 0.28, depth=length + 0.012, location=(0, 0, 0), rotation=(0, math.radians(90), 0))
        core = bpy.context.object
        core.parent = obj
        core.data.materials.append(material(f"{name}-core", (0.42, 0.3, 0.18), 0.9))
    return obj


def drape_cloth(name, mat, size, loc, rot, pin_rows=None, frames=70, subdiv=(70, 70), colliders=()):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=subdiv[0], y_subdivisions=subdiv[1], size=1, location=loc, rotation=[math.radians(r) for r in rot])
    obj = bpy.context.object
    obj.name = name
    obj.scale = (size[0], size[1], 1)
    bpy.ops.object.transform_apply(scale=True)
    obj.data.materials.append(mat)
    cl = obj.modifiers.new("cloth", "CLOTH")
    cl.settings.quality = 8
    cl.settings.mass = 0.12
    cl.settings.tension_stiffness = 14
    cl.settings.compression_stiffness = 14
    cl.settings.bending_stiffness = 0.25
    cl.collision_settings.distance_min = 0.003
    cl.collision_settings.use_self_collision = True
    cl.collision_settings.self_distance_min = 0.003
    cl.point_cache.frame_end = frames
    if pin_rows:
        group = obj.vertex_groups.new(name="pin")
        ids = [v.index for v in obj.data.vertices if pin_rows(v.co)]
        group.add(ids, 1.0, "REPLACE")
        cl.settings.vertex_group_mass = "pin"
    for c in colliders:
        if not c.modifiers.get("collision"):
            c.modifiers.new("collision", "COLLISION")
            c.collision.thickness_outer = 0.003
    sub = obj.modifiers.new("sub", "SUBSURF")
    sub.levels = sub.render_levels = 1
    sol = obj.modifiers.new("solid", "SOLIDIFY")
    sol.thickness = 0.0012
    bpy.ops.object.shade_smooth()
    return obj


def simulate(frames=70):
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, frames
    for f in range(1, frames + 1):
        scene.frame_set(f)


def folded(name, art, size, loc, rz, per_meter=3.0, thick=0.024, layers=4, seed=0):
    import random
    rng = random.Random(seed or hash(name) % 1000)
    w, d = size
    holder = empty(name, loc, (0, 0, rz))
    mat = fabric(f"{name}-cloth", art, coords="Object", per_meter=per_meter, glow=0.0, sheen=0.3)
    t = bpy.data.textures.new(f"{name}-lump", "CLOUDS")
    t.noise_scale = 0.06
    lt = thick / layers
    for i in range(layers):
        jx, jy = rng.uniform(-0.006, 0.006), rng.uniform(-0.005, 0.005)
        obj = box(f"{name}-layer{i}", (w + rng.uniform(-0.01, 0.004), d + rng.uniform(-0.008, 0.004), lt * 0.92), (jx, jy, lt * (i + 0.5)), mat, bevel=lt * 0.46, parent=holder, rot=(0, 0, rng.uniform(-1.2, 1.2)))
        obj.modifiers["bevel"].segments = 4
        sub = obj.modifiers.new("sub", "SUBSURF")
        sub.levels = sub.render_levels = 3
        disp = obj.modifiers.new("lump", "DISPLACE")
        disp.texture = t
        disp.texture_coords = "GLOBAL"
        disp.strength = 0.0035
    return holder

def earth():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.exposure = -1.5
    plane("table", (1.8, 1.0), (0, 0.15, 0), wood("oak", (1.3, 0.75)))
    box("table-body", (1.8, 1.0, 0.045), (0, 0.15, -0.0226), wood("oak-edge", (1.3, 0.75)), bevel=0.004)
    plane("wall", (6, 3), (0, 0.65, 1.0), pbr("clay", "clay_plaster", scale=(3, 1.5), bump=0.35), rot=(90, 0, 0))
    plane("floor", (8, 8), (0, 0, -0.75), pbr("ground", "cracked_red_ground", scale=(4, 4)))
    printed_box("b1", "rings", ("pink", "red", "indigo", "ochre"), (0.28, 0.2, 0.12), (-0.06, 0.18, 0), (0, 0, 8), 0.13)
    printed_box("b2", "eleko-grid", ("cocoa", "ochre", "pink", "starch"), (0.18, 0.18, 0.09), (-0.05, 0.19, 0.12), (0, 0, -12), 0.12)
    printed_box("b3", "seeds", ("red", "pink", "starch"), (0.2, 0.14, 0.08), (0.27, 0.02, 0), (0, 0, -26), 0.1)
    model("wooden_bowl_01", (-0.42, 0.02, 0), (0, 0, 20), 1.0)
    model("bananas", (-0.42, 0.02, 0.03), (0, 0, 40), 1.0)
    model("planter_pot_clay", (0.48, 0.32, 0), (0, 0, 0), 0.9)
    sun((52, 0, -36), 5.5, 0.9, (1.0, 0.86, 0.68))
    hdri(TEX / "photo_studio_loft_hall_2k.hdr", 0.5, 140)
    camera((0.55, -1.45, 0.5), (0.0, 0.08, 0.1), lens=60, fstop=4)
    bpy.context.scene.camera.data.dof.focus_object = empty("focus", (0.05, 0.05, 0.1))


def studio():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.exposure = -1.6
    verts = [(-3, -2, 0), (3, -2, 0)] + [(x, 0.6 + 0.5 * math.sin(i / 40 * math.pi / 2), 0.5 - 0.5 * math.cos(i / 40 * math.pi / 2)) for i in range(41) for x in (-3, 3)] + [(-3, 1.1, 3), (3, 1.1, 3)]
    n = len(verts) // 2
    faces = [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(n - 1)]
    mesh = bpy.data.meshes.new("sweep")
    mesh.from_pydata(verts, [], faces)
    sweep = bpy.data.objects.new("sweep", mesh)
    bpy.context.collection.objects.link(sweep)
    for poly in mesh.polygons:
        poly.use_smooth = True
    sweep.data.materials.append(mottled("paper-sweep", lin("#8a5a3c"), lin("#7d5034"), 0.95, 2, (900, 0.02)))
    printed_box("s1", "blocks", ("green", "pink", "ochre"), (0.24, 0.24, 0.1), (-0.17, 0.05, 0), (0, 0, 22), 0.15)
    printed_box("s2", "tones", ("cocoa", "pink", "ochre", "starch"), (0.2, 0.14, 0.14), (0.15, 0.12, 0), (0, 0, -18), 0.15)
    printed_box("s3", "crosses", ("starch", "red", "pink"), (0.15, 0.15, 0.06), (0.05, -0.16, 0), (0, 0, 9), 0.1)
    area((-0.9, -0.6, 1.3), (42, -32, -30), 1.8, 260, (1.0, 0.94, 0.86))
    area((1.0, -0.4, 0.7), (60, 0, 65), 1.2, 60, (0.95, 0.96, 1.0))
    hdri(TEX / "photo_studio_loft_hall_2k.hdr", 0.25, 0)
    camera((0.62, -1.25, 0.62), (0.0, 0.02, 0.07), lens=60, fstop=5.6)


def billboard():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
    scene.view_settings.exposure = -0.6
    galv = bpy.data.materials.new("galvanised")
    galv.use_nodes = True
    gn, gl = galv.node_tree.nodes, galv.node_tree.links
    gb = gn["Principled BSDF"]
    gb.inputs["Metallic"].default_value = 1.0
    noise = gn.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 18
    noise.inputs["Detail"].default_value = 10
    ramp = gn.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.32, 0.33, 0.34, 1)
    ramp.color_ramp.elements[1].color = (0.62, 0.63, 0.64, 1)
    gl.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    gl.new(ramp.outputs["Color"], gb.inputs["Base Color"])
    rough = gn.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.5
    rough.inputs["To Max"].default_value = 0.8
    gl.new(noise.outputs["Fac"], rough.inputs["Value"])
    gl.new(rough.outputs["Result"], gb.inputs["Roughness"])
    dark = material("frame", (0.05, 0.05, 0.055), 0.45, metal=0.7, bump=(200, 0.05))

    vinyl = bpy.data.materials.new("vinyl")
    vinyl.use_nodes = True
    vn, vl = vinyl.node_tree.nodes, vinyl.node_tree.links
    vb = vn["Principled BSDF"]
    coord = vn.new("ShaderNodeTexCoord")
    grime = vn.new("ShaderNodeTexNoise")
    grime.inputs["Scale"].default_value = 3
    grime.inputs["Detail"].default_value = 8
    sep = vn.new("ShaderNodeSeparateXYZ")
    vl.new(coord.outputs["Generated"], sep.inputs["Vector"])
    fall = vn.new("ShaderNodeMapRange")
    fall.inputs["From Min"].default_value = 0.0
    fall.inputs["From Max"].default_value = 0.35
    fall.inputs["To Min"].default_value = 0.22
    fall.inputs["To Max"].default_value = 0.0
    vl.new(sep.outputs["Y"], fall.inputs["Value"])
    mix = vn.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    face_tex = vn.new("ShaderNodeTexImage")
    face_tex.image = bpy.data.images.load(str(ART / "pattern-alabere.png"), check_existing=True)
    face_tex.interpolation = "Cubic"
    face_map = vn.new("ShaderNodeMapping")
    face_map.inputs["Scale"].default_value = (3.0, 1.0, 1.0)
    face_uv = vn.new("ShaderNodeTexCoord")
    vl.new(face_uv.outputs["UV"], face_map.inputs["Vector"])
    vl.new(face_map.outputs["Vector"], face_tex.inputs["Vector"])
    vl.new(face_tex.outputs["Color"], mix.inputs[1])
    mix.inputs[2].default_value = (0.55, 0.5, 0.47, 1)
    mul = vn.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    vl.new(fall.outputs["Result"], mul.inputs[0])
    vl.new(grime.outputs["Fac"], mul.inputs[1])
    vl.new(mul.outputs["Value"], mix.inputs["Fac"])
    vl.new(mix.outputs["Color"], vb.inputs["Base Color"])
    vb.inputs["Roughness"].default_value = 0.42
    wr = vn.new("ShaderNodeTexWave")
    wr.inputs["Scale"].default_value = 1.4
    wr.inputs["Distortion"].default_value = 6
    wr.inputs["Detail"].default_value = 3
    bump = vn.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.06
    vl.new(wr.outputs["Fac"], bump.inputs["Height"])
    vl.new(bump.outputs["Normal"], vb.inputs["Normal"])

    w, h = 12.0, 4.0
    board = empty("board", (0, 0, 9.0), (90, 0, 0))
    box("board-back", (w + 0.36, h + 0.36, 0.22), (0, 0, -0.12), dark, bevel=0.01, parent=board)
    plane("board-face", (w, h), (0, 0, 0.001), vinyl, parent=board)
    art("board-art", "billboard", ("white",), (w, h), board, z=0.003)
    for x in range(-5, 6, 2):
        box(f"rib-{x}", (0.12, h + 0.2, 0.3), (x, 0, -0.38), galv, parent=board)
    for y in (-1.4, 0, 1.4):
        box(f"beam-{y}", (w + 0.2, 0.18, 0.18), (0, y, -0.58), galv, parent=board)
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.48, depth=6.6, location=(0, 0.75, 3.3))
    bpy.context.object.data.materials.append(galv)
    bpy.ops.object.shade_smooth()
    box("deck", (w + 0.6, 1.2, 0.08), (0, -0.5, 6.45), galv, bevel=0.01)
    for x in [i * 1.0 - 6 for i in range(13)]:
        box(f"rail-{x}", (0.04, 0.04, 0.55), (x, -1.08, 6.75), galv)
    box("rail-top", (w + 0.6, 0.05, 0.05), (0, -1.08, 7.02), galv)
    box("rail-mid", (w + 0.6, 0.03, 0.03), (0, -1.08, 6.78), galv)
    for x in (-4.5, -1.5, 1.5, 4.5):
        box(f"arm-{x}", (0.07, 1.25, 0.07), (x, -0.62, 11.25), galv)
        box(f"lamp-{x}", (0.55, 0.28, 0.16), (x, -1.3, 11.2), dark, bevel=0.01, rot=(-25, 0, 0))
    hdri(TEX / "kloofendal_2k.hdr", 1.0, aim=62)
    camera((-9.0, -27.0, 1.6), (0.3, 0.0, 8.4), lens=70, fstop=11)


def laterite():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.exposure = -1.7
    plane("ground", (3, 3), (0, 0, 0), pbr("laterite", "cracked_red_ground", scale=(2.0, 2.0), bump=0.4))
    printed_sheet("p1", "alabere", ("red", "starch", "pink", "ochre"), (0.6, 0.42), (-0.2, 0.13, 0.002), (0, 0, 7), 0.12)
    printed_sheet("p2", "oniko", ("indigo", "pink", "starch", "ochre"), (0.6, 0.42), (0.25, 0.05, 0.004), (0, 0, -10), 0.11)
    printed_sheet("p3", "bands", ("pink", "red", "indigo", "green"), (0.5, 0.36), (0.0, -0.25, 0.006), (0, 0, 3), 0.2)
    card("nb", "notebook", (0.2, 0.28), 0.012, (-0.12, -0.1, 0.008), (0, 0, -16), STARCH)
    card("c1", "card-front", (0.085, 0.055), 0.0006, (0.24, -0.2, 0.008), (0, 0, 22), STARCH)
    model("carved_wooden_plate", (0.33, 0.33, 0.0), (0, 0, 0), 1.0)
    sun((30, 0, -35), 5.5, 1.0, (1.0, 0.9, 0.76))
    hdri(TEX / "kloofendal_2k.hdr", 0.6, 0)
    camera((0.02, -0.04, 1.6), (0.02, -0.03, 0), lens=45, fstop=11)


def bolts():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
    scene.view_settings.exposure = -0.4
    table = box("table", (1.9, 0.9, 0.05), (0, 0.15, -0.025), wood("oak", (1.3, 0.7)), bevel=0.004)
    plane("wall", (6, 3), (0, 0.75, 1.0), pbr("clay", "clay_plaster", scale=(3, 1.5), bump=0.35), rot=(90, 0, 0))
    plane("floor", (8, 8), (0, 0, -0.85), pbr("ground", "cracked_red_ground", scale=(4, 4)))
    r = 0.075
    rolls = [
        ("r1", "pattern-oniko", (-0.02, 0.3, 0)), ("r2", "vec-rings", (-0.02, 0.15, 0)), ("r3", "pattern-aso-oke", (-0.02, 0.0, 0)),
        ("r4", "vec-seeds", (-0.02, 0.225, 2 * r * 0.866)), ("r5", "pattern-eleko-grid", (-0.02, 0.075, 2 * r * 0.866)),
    ]
    objs = []
    for nm, art, (x, y, z) in rolls:
        objs.append(roll(nm, art, r, 1.15, (x, y, z), 0))
    tail = drape_cloth("tail", fabric("tail-cloth", "pattern-aso-oke", (2.0, 1.2), glow=0.0), (1.12, 0.7), (-0.02, -0.28, r * 2 + 0.004), (0, 0, 0), pin_rows=lambda co: co.y > 0.33, colliders=[table] + objs)
    folded("f1", "vec-tones", (0.36, 0.26), (0.72, 0.05, 0), 8)
    folded("f2", "pattern-akwete", (0.36, 0.26), (0.72, 0.05, 0.022), -4)
    folded("f3", "vec-blocks", (0.36, 0.26), (0.73, 0.05, 0.044), 3)
    card("tag1", "tag-camwood", (0.05, 0.09), 0.0006, (0.7, 0.02, 0.067), (0, 0, -14), STARCH)
    simulate(70)
    sun((50, 0, -34), 5.5, 0.9, (1.0, 0.86, 0.68))
    hdri(TEX / "photo_studio_loft_hall_2k.hdr", 0.5, 140)
    camera((1.05, -2.45, 0.85), (0.15, 0.1, 0.12), lens=50, fstop=5.6)


def textured_wall(name, size, loc, asset, repeats, strength=0.05, cuts=(480, 160)):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=cuts[0], y_subdivisions=cuts[1], size=1, location=loc, rotation=(math.radians(90), 0, 0))
    obj = bpy.context.object
    obj.name = name
    obj.scale = (size[0], size[1], 1)
    bpy.ops.object.transform_apply(scale=True)
    img = bpy.data.textures.new(f"{name}-height", "IMAGE")
    img.image = bpy.data.images.load(str(TEX / f"{asset}_disp_2k.jpg"), check_existing=True)
    img.image.colorspace_settings.name = "Non-Color"
    img.extension = "REPEAT"
    img.repeat_x, img.repeat_y = (max(1, round(r)) for r in repeats)
    disp = obj.modifiers.new("height", "DISPLACE")
    disp.texture = img
    disp.texture_coords = "UV"
    disp.strength = strength
    disp.mid_level = 0.5
    obj.data.materials.append(pbr(f"{name}-mat", asset, scale=repeats, bump=0.4))
    bpy.ops.object.shade_smooth()
    return obj


def line():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
    scene.view_settings.exposure = 0.1
    plane("ground", (12, 12), (0, 0, 0), pbr("laterite", "cracked_red_ground", scale=(5, 5), bump=0.4))
    textured_wall("wall", (12, 3.6), (0, 1.6, 1.8), "clay_block_wall", (6, 2), 0.06)
    textured_wall("plinth", (12, 0.55), (0, 1.5, 0.27), "clay_plaster", (8, 1), 0.03, (400, 30))
    box("plinth-top", (12, 0.1, 0.04), (0, 1.53, 0.56), pbr("plinth-cap", "clay_plaster", coords="Object", scale=(2, 2)), bevel=0.01)
    box("eave", (12, 0.8, 0.07), (0, 1.25, 3.05), material("eave", (0.16, 0.1, 0.07), 0.7, bump=(200, 0.2)))
    for i in range(13):
        box(f"rafter{i}", (0.07, 0.85, 0.1), (i * 0.9 - 5.4, 1.22, 2.98), wood("rafter", (0.2, 0.2)), bevel=0.005)
    timber = wood("pole", (0.2, 2.0))
    for x in (-2.4, 2.4):
        box(f"pole{x}", (0.08, 0.08, 2.3), (x, 0, 1.15), timber, bevel=0.01)
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.006, depth=4.8, location=(0, 0, 2.0), rotation=(0, math.radians(90), 0))
    rope = bpy.context.object
    rope.data.materials.append(material("rope", (0.45, 0.36, 0.24), 0.9))
    cloths = [("w1", "pattern-alabere", -1.45, 0.22, 4), ("w2", "vec-bands", 0.0, -0.3, -3), ("w3", "pattern-fold", 1.45, 0.12, 6)]
    for nm, art, x, off, tilt in cloths:
        drape_cloth(nm, fabric(f"{nm}-cloth", art, (2.0, 3.0), glow=0.18), (1.25, 1.9), (x, 0, 2.012), (0, 0, tilt), pin_rows=lambda co, off=off: abs(co.y - off) < 0.025 and abs(co.x) < 0.6, subdiv=(60, 90), colliders=[rope])
    bpy.ops.object.effector_add(type="WIND", location=(0, -3, 1.5), rotation=(math.radians(-90), 0, 0))
    wind = bpy.context.object
    wind.field.strength = 260
    wind.field.noise = 2.5
    wind.field.seed = 7
    bpy.ops.object.effector_add(type="TURBULENCE", location=(0, 0, 1.5))
    turb = bpy.context.object
    turb.field.strength = 6
    turb.field.size = 0.6
    simulate(80)
    sun((50, 0, -68), 6.5, 0.6, (1.0, 0.88, 0.72))
    hdri(TEX / "kloofendal_2k.hdr", 0.7, 0)
    camera((1.6, -5.2, 1.5), (0.0, 0.3, 1.3), lens=40, fstop=8)


def soft_fold(name, art, size, z, loc, rz, thick=0.022, colliders=()):
    w, d = size
    core = box(f"{name}-core", (w - 0.03, d - 0.03, thick - 0.004), (loc[0], loc[1], z + (thick - 0.004) / 2), material(f"{name}-core-mat", (0.2, 0.2, 0.2), 0.9), bevel=0.004, rot=(0, 0, rz))
    core.hide_render = True
    core.modifiers.new("collision", "COLLISION")
    core.collision.thickness_outer = 0.0025
    core.collision.cloth_friction = 15
    sheet = drape_cloth(f"{name}-sheet", fabric(f"{name}-cloth", art, (w * 3.0, d * 3.0), glow=0.0, sheen=0.3), (w + 0.03, d + 0.03), (loc[0], loc[1], z + thick + 0.006), (0, 0, rz), subdiv=(48, 40), frames=45, colliders=list(colliders) + [core])
    cl = sheet.modifiers["cloth"]
    cl.settings.bending_stiffness = 1.2
    cl.settings.mass = 0.08
    cl.collision_settings.collision_quality = 4
    sheet.modifiers["solid"].thickness = 0.0025
    return core


def stack():
    scene = reset()
    scene.cycles.samples = 48 if QUALITY == "draft" else 512
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
    scene.view_settings.exposure = -0.5
    plane("floor", (6, 6), (0, 0, 0), mottled("floor", lin("#7a4b30"), lin("#6d4029"), 0.9, 2, (700, 0.02)))
    plane("wall", (6, 3), (0, 0.7, 1.5), mottled("wall", lin("#8a5a3c"), lin("#7d5034"), 0.95, 2, (900, 0.02)), rot=(90, 0, 0))
    bench = pbr("bench", "wood_table_001", "4k", (0.8, 0.4), 1.6, 0.8, 0.15, 0.0)
    top = box("bench-top", (1.1, 0.4, 0.05), (0, 0.1, 0.42), bench, bevel=0.006)
    top.modifiers.new("collision", "COLLISION")
    top.collision.thickness_outer = 0.003
    for x, nm in ((-0.48, "l"), (0.48, "r")):
        box(f"leg-{nm}", (0.06, 0.34, 0.4), (x, 0.1, 0.2), bench, bevel=0.004)
    cores = []
    arts = ["pattern-oniko", "vec-tones", "pattern-aso-oke", "vec-rings", "pattern-akwete", "vec-starch"]
    z = 0.445
    for i, art in enumerate(arts):
        cores.append(soft_fold(f"s{i}", art, (0.38, 0.28), z, (-0.25 + (-1) ** i * 0.008, 0.11 + (-1) ** i * 0.006), math.radians((-4, 3, -1, 5, -3, 2)[i])))
        z += 0.024
    arts2 = ["vec-seeds", "pattern-eleko-grid", "vec-blocks"]
    z2 = 0.445
    for i, art in enumerate(arts2):
        cores.append(soft_fold(f"t{i}", art, (0.38, 0.28), z2, (0.2, 0.13), math.radians((7, -3, 4)[i])))
        z2 += 0.024
    simulate(50)
    card("tag2", "tag-indigo", (0.05, 0.09), 0.0006, (-0.23, 0.07, z + 0.006), (0, 0, 18), STARCH)
    area((-1.0, -0.8, 1.6), (40, -35, -35), 1.8, 280, (1.0, 0.93, 0.84))
    area((1.1, -0.5, 0.9), (60, 0, 65), 1.0, 50, (0.95, 0.96, 1.0))
    hdri(TEX / "photo_studio_loft_hall_2k.hdr", 0.3, 0)
    camera((0.55, -1.55, 0.95), (0.0, 0.1, 0.5), lens=55, fstop=5.6)


SCENES = {"tags": tags, "boxes": boxes, "tape": tape, "flatlay": flatlay, "posters": posters, "cloth": cloth, "woodtable": woodtable, "drape": drape, "earth": earth, "studio": studio, "billboard": billboard, "laterite": laterite, "bolts": bolts, "line": line, "stack": stack}

if __name__ == "__main__":
    SCENES[SCENE]()
    scene = bpy.context.scene
    scene.view_settings.exposure += {"tape": 0.7, "boxes": 0.5, "posters": 0.55}.get(SCENE, 0.0)
    OUT.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(OUT / f"{SCENE}{'-draft' if QUALITY == 'draft' else ''}.png")
    bpy.ops.render.render(write_still=True)
