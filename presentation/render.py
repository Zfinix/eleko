import math
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent
ART = ROOT / "art"
OUT = ROOT / "renders"
HDRI = Path(bpy.utils.resource_path("LOCAL")) / "datafiles" / "studiolights" / "world"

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


SCENES = {"tags": tags, "boxes": boxes, "tape": tape, "flatlay": flatlay, "posters": posters, "cloth": cloth}

if __name__ == "__main__":
    SCENES[SCENE]()
    scene = bpy.context.scene
    scene.view_settings.exposure += {"tape": 0.7, "boxes": 0.5, "posters": 0.55}.get(SCENE, 0.0)
    OUT.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(OUT / f"{SCENE}{'-draft' if QUALITY == 'draft' else ''}.png")
    bpy.ops.render.render(write_still=True)
