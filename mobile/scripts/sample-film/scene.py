"""Blender scene: outdoor court at night, hoop, lamps, camera, materials."""
import math, os
import bpy, numpy as np
from mathutils import Matrix, Vector
import layout as L, physics as X
from wardrobe import mesh, cached, write_pc2

TEX = 4096
EXT = (-11.0, 4.0, -8.5, 6.5)  # floor texture covers x0..x1, y0..y1 in metres


def smooth_noise(n, cells, seed, octaves=4):
    import cv2
    r = np.random.default_rng(seed); out = np.zeros((n, n), np.float32); a = 1.0; tot = 0
    for o in range(octaves):
        c = cells * 2 ** o
        g = r.random((c + 3, c + 3), dtype=np.float32)
        out += a * cv2.resize(g, (n, n), interpolation=cv2.INTER_CUBIC); tot += a; a *= .55
    return out / tot


def floor_texture(path):
    """RGB: paint mask, key colour mask, wear/damp."""
    import cv2
    x = np.linspace(EXT[0], EXT[1], TEX, dtype=np.float32)[None]
    y = np.linspace(EXT[2], EXT[3], TEX, dtype=np.float32)[:, None]
    px = (EXT[1] - EXT[0]) / TEX
    wob = (smooth_noise(TEX, 90, 3) - .5) * .012
    line = lambda d, w=.05: np.clip((w / 2 - np.abs(d + wob)) / px + .5, 0, 1)
    m = np.zeros((TEX, TEX), np.float32)
    base, ft, hw = 1.575, -4.215, 2.44
    inx = ((x < base) & (x > ft)).astype(np.float32)
    m = np.maximum(m, line(np.abs(y) - hw) * inx)
    m = np.maximum(m, line(x - ft) * (np.abs(y) < hw))
    m = np.maximum(m, line(x - base) * (np.abs(y) < 7.6))
    rc = np.hypot(x - ft, y)
    dash = (np.floor(np.degrees(np.arctan2(y, x - ft)) / 14) % 2 == 0)
    m = np.maximum(m, line(rc - 1.83) * np.where(x < ft, 1, dash))
    r0 = np.hypot(x, y)
    m = np.maximum(m, line(r0 - 6.75) * (x < .2))
    m = np.maximum(m, line(np.abs(y) - 6.75) * ((x >= .2) & (x < base)))
    m = np.maximum(m, line(r0 - 1.25) * (x < 0))
    for bx in (-0.55, -1.4, -2.25, -3.1):
        m = np.maximum(m, ((np.abs(x - bx) < .04) & (np.abs(np.abs(y) - hw - .10) < .075)).astype(np.float32))
    key = ((np.abs(y) < hw) & (x > ft) & (x < base)).astype(np.float32)
    n1, n2 = smooth_noise(TEX, 26, 5, 6), smooth_noise(TEX, 300, 6, 3)
    wear = np.clip((n1 * .45 + n2 * .55 - .47) * 8 + .42, 0, 1)
    n3 = smooth_noise(TEX, 7, 11, 5)
    damp = np.clip((n3 - .60) * 5, 0, 1)
    # cracks: thin iso-lines of a warped noise field, only in a few places
    f = smooth_noise(TEX, 5, 21, 6)
    gy, gx = np.gradient(f); g = np.hypot(gx, gy) + 1e-7
    crack = np.clip(1.3 - np.abs(f - .5) / g / 1.6, 0, 1) * (smooth_noise(TEX, 4, 9, 2) > .5)
    img = np.stack([m * (.12 + .88 * wear) * (1 - crack), key * (.35 + .65 * np.clip(wear + .15, 0, 1)), damp, 1 - crack], 2)
    cv2.imwrite(path, (img[:, :, [2, 1, 0, 3]] * 255).astype(np.uint8)[::-1])


class Nodes:
    def __init__(self, name):
        self.m = bpy.data.materials.new(name); self.m.use_nodes = True
        self.t = self.m.node_tree; self.b = self.t.nodes["Principled BSDF"]

    def new(self, kind, **kw):
        n = self.t.nodes.new(kind)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def link(self, a, b):
        self.t.links.new(a, b)

    def math(self, op, a, b=0.0, c=None):
        n = self.new("ShaderNodeMath", operation=op)
        for i, v in enumerate((a, b) if c is None else (a, b, c)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                self.link(v, n.inputs[i])
        return n.outputs[0]

    def mix(self, f, a, b):
        n = self.new("ShaderNodeMix", data_type="RGBA")
        for i, v in ((0, f), (6, a), (7, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            elif isinstance(v, tuple):
                n.inputs[i].default_value = (*v, 1)
            else:
                self.link(v, n.inputs[i])
        return n.outputs[2]

    def set(self, **kw):
        for k, v in kw.items():
            i = self.b.inputs[{"color": "Base Color", "rough": "Roughness", "metal": "Metallic", "spec": "Specular IOR Level",
                               "normal": "Normal", "sheen": "Sheen Weight", "alpha": "Alpha"}[k]]
            if isinstance(v, (int, float)):
                i.default_value = v
            elif isinstance(v, tuple):
                i.default_value = (*v, 1)
            else:
                self.link(v, i)
        return self

    def bump(self, h, strength, dist=.01):
        n = self.new("ShaderNodeBump"); n.inputs["Strength"].default_value = strength
        n.inputs["Distance"].default_value = dist; self.link(h, n.inputs["Height"]); return n.outputs[0]

    def noise(self, scale, coord=None, detail=4):
        n = self.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = scale; n.inputs["Detail"].default_value = detail
        if coord is not None:
            self.link(coord, n.inputs["Vector"])
        return n.outputs[0]


def simple(name, color, rough=.6, metal=0.0, noise=0.0, **kw):
    n = Nodes(name).set(color=color, rough=rough, metal=metal, **kw)
    if noise:
        g = n.new("ShaderNodeNewGeometry").outputs["Position"]
        n.set(color=n.mix(n.noise(14, g, 6), tuple(c * (1 - noise) for c in color), tuple(min(1, c * (1 + noise)) for c in color)))
    return n.m


def tube(paths, r, sides=6, closed=False):
    """Tube mesh along polylines; paths (n, k, 3). Returns V, F."""
    P = np.asarray(paths, float); n, k, _ = P.shape
    d = np.gradient(P, axis=1) if not closed else np.roll(P, -1, 1) - np.roll(P, 1, 1)
    d /= np.linalg.norm(d, axis=2, keepdims=True) + 1e-9
    ref = np.where(np.abs(d[..., 2:3]) > .9, np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))
    a = np.cross(d, ref); a /= np.linalg.norm(a, axis=2, keepdims=True) + 1e-9
    b = np.cross(d, a)
    t = np.arange(sides) / sides * 2 * np.pi
    V = P[:, :, None] + r * (np.cos(t)[None, None, :, None] * a[:, :, None] + np.sin(t)[None, None, :, None] * b[:, :, None])
    F = []
    for i in range(n):
        for j in range(k if closed else k - 1):
            for s in range(sides):
                q = lambda jj, ss: (i * k + jj % k) * sides + ss % sides
                F.append([q(j, s), q(j + 1, s), q(j + 1, s + 1), q(j, s + 1)])
    return V.reshape(-1, 3), F


NET = X.Net()


def net_paths(x):
    """Each cord with a slight bend at the middle, so the diamonds look tied rather than drawn."""
    a, b = x[NET.E[:, 0]], x[NET.E[:, 1]]
    return np.stack([a, (a + b) / 2, b], 1)


def box(name, lo, hi, mat, bevel=.006):
    lo, hi = np.array(lo, float), np.array(hi, float)
    c = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    ob = mesh(name, lo + c * (hi - lo), [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]], False)
    if bevel:
        m = ob.modifiers.new("b", "BEVEL"); m.width, m.segments = bevel, 2
    ob.data.materials.append(mat)
    return ob


def spot(name, pos, aim, watts, color, angle, blend, radius):
    l = bpy.data.lights.new(name, "SPOT")
    l.energy, l.color, l.spot_size, l.spot_blend, l.shadow_soft_size = watts, color, math.radians(angle), blend, radius
    o = bpy.data.objects.new(name, l); bpy.context.scene.collection.objects.link(o)
    o.location = pos; o.rotation_euler = (Vector(aim) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    return o


def camera(cam=None, aim=None, focal=None):
    S = bpy.context.scene
    c = bpy.data.cameras.new("cam"); o = bpy.data.objects.new("cam", c); S.collection.objects.link(o); S.camera = o
    c.sensor_fit = "VERTICAL"; c.sensor_height = 24; c.lens = 24 * (focal or L.FOCAL)
    cam = np.array(L.CAM if cam is None else cam); aim = np.array(L.AIM if aim is None else aim)
    f = aim - cam; f /= np.linalg.norm(f); r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r); u = np.cross(r, f)
    M = np.eye(4); M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, u, -f, cam
    o.matrix_world = Matrix(M.tolist())
    return o


def build(work, hoop_light=1.0, key_light=1.0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    S = bpy.context.scene
    S.render.fps = 30
    S.unit_settings.system = "METRIC"
    # ---- floor
    tex = f"{work}/floor.png"
    if not os.path.exists(tex):
        floor_texture(tex)
    n = Nodes("floor")
    pos = n.new("ShaderNodeNewGeometry").outputs["Position"]
    mp = n.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (-EXT[0] / (EXT[1] - EXT[0]), -EXT[2] / (EXT[3] - EXT[2]), 0)
    mp.inputs["Scale"].default_value = (1 / (EXT[1] - EXT[0]), 1 / (EXT[3] - EXT[2]), 1)
    n.link(pos, mp.inputs["Vector"])
    im = n.new("ShaderNodeTexImage", extension="CLIP"); im.image = bpy.data.images.load(tex)
    im.image.colorspace_settings.name = "Non-Color"; im.image.alpha_mode = "CHANNEL_PACKED"
    n.link(mp.outputs[0], im.inputs[0])
    sp = n.new("ShaderNodeSeparateColor"); n.link(im.outputs["Color"], sp.inputs[0])
    paint, key, damp = sp.outputs[0], sp.outputs[1], sp.outputs[2]
    fine = n.noise(260, pos, 3); mid = n.noise(3.1, pos, 8)
    asph = n.mix(mid, (.010, .013, .018), (.024, .029, .037))
    asph = n.mix(n.math("MULTIPLY", n.math("GREATER_THAN", fine, .58), .6), asph, (.042, .047, .056))
    col = n.mix(n.math("MULTIPLY", key, .85), asph, (.014, .050, .080))
    col = n.mix(paint, col, (.50, .49, .45))
    col = n.mix(n.math("MULTIPLY", damp, .22), col, (.008, .010, .013))
    rough = n.math("SUBTRACT", n.math("ADD", .62, n.math("MULTIPLY", fine, .25)), n.math("MULTIPLY", damp, .26))
    n.set(color=col, rough=rough, spec=.10, normal=n.bump(fine, .30, .004))
    fl = mesh("floor", [[-40, -30, 0], [30, -30, 0], [30, 40, 0], [-40, 40, 0]], [[0, 1, 2, 3]], False); fl.data.materials.append(n.m)
    # ---- hoop
    steel = simple("steel", (.09, .095, .10), .45, .6, .35)
    orange = simple("rim", (.62, .11, .022), .42, .1, .25)
    white = Nodes("board")
    bp = white.new("ShaderNodeNewGeometry").outputs["Position"]
    xyz = white.new("ShaderNodeSeparateXYZ"); white.link(bp, xyz.inputs[0])
    y, z = xyz.outputs[1], xyz.outputs[2]
    # shooter's square: 24 x 18 in, 2 in lines, plus the border
    ay = white.math("ABSOLUTE", y)
    zc = white.math("ABSOLUTE", white.math("SUBTRACT", z, 3.275))
    sq = white.math("MAXIMUM", white.math("DIVIDE", ay, .305), white.math("DIVIDE", zc, .229))
    insq = white.math("MULTIPLY", white.math("LESS_THAN", sq, 1.0), white.math("GREATER_THAN", white.math("MAXIMUM", white.math("SUBTRACT", ay, .255), white.math("SUBTRACT", zc, .179)), 0))
    zb = white.math("ABSOLUTE", white.math("SUBTRACT", z, 3.435))
    bord = white.math("GREATER_THAN", white.math("MAXIMUM", white.math("SUBTRACT", ay, .855), white.math("SUBTRACT", zb, .475)), 0)
    grime = white.noise(5, bp, 7)
    base = white.mix(white.math("MULTIPLY", grime, .8), (.42, .42, .41), (.22, .22, .22))
    c = white.mix(insq, base, (.50, .085, .02)); c = white.mix(bord, c, (.50, .085, .02))
    white.set(color=c, rough=.35, spec=.5)
    box("board", (X.BOARD_X, -.915, 2.90), (X.BOARD_X + .03, .915, 3.97), white.m)
    box("frame", (X.BOARD_X + .03, -.6, 3.02), (X.BOARD_X + .09, .6, 3.10), steel)
    box("frame2", (X.BOARD_X + .03, -.6, 3.66), (X.BOARD_X + .09, .6, 3.74), steel)
    box("plate", (.262, -.10, 2.95), (X.BOARD_X, .10, 3.045), orange)
    box("arm", (X.BOARD_X + .05, -.06, 3.02), (2.05, .06, 3.14), steel)
    a = np.linspace(0, 1, 8)[:, None]
    V, F = tube([np.array([1.95, 0, 2.3]) * (1 - a) + np.array([.47, 0, 3.68]) * a], .035, 10)
    mesh("brace", V, F).data.materials.append(steel)
    V, F = tube([[[2.0, 0, 0], [2.0, 0, 1.6], [2.0, 0, 3.16]]], .08, 20); mesh("post", V, F).data.materials.append(steel)
    V, F = tube([[[2.0, 0, .1], [2.0, 0, .9], [2.0, 0, 1.75]]], .15, 20)
    mesh("pad", V, F).data.materials.append(simple("pad", (.02, .035, .06), .5, 0, .2))
    t = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    V, F = tube([np.stack([X.RIM_R * np.cos(t), X.RIM_R * np.sin(t), np.full(72, X.RIM_Z)], 1)], X.RIM_T, 10, True)
    mesh("rimring", V, F).data.materials.append(orange)
    t = np.linspace(-1.05, 1.05, 24)
    V, F = tube([np.stack([X.RIM_R * np.cos(t), X.RIM_R * np.sin(t), X.RIM_Z - .045 * np.cos(t / 1.05 * np.pi / 2) - .005], 1)], .006, 8)
    mesh("rimbrace", V, F).data.materials.append(orange)
    # ---- fence
    n = Nodes("fence")
    fp = n.new("ShaderNodeNewGeometry").outputs["Position"]
    q = n.new("ShaderNodeSeparateXYZ"); n.link(fp, q.inputs[0])
    h = n.math("ADD", q.outputs[0], q.outputs[1])
    d1 = n.math("PINGPONG", n.math("ADD", h, n.math("ADD", q.outputs[2], 60)), .045)
    d2 = n.math("PINGPONG", n.math("ADD", n.math("SUBTRACT", h, q.outputs[2]), 60), .045)
    wire = n.math("LESS_THAN", n.math("MINIMUM", d1, d2), .0036)
    n.set(color=(.30, .31, .32), rough=.45, metal=.7, alpha=wire)
    galv = simple("galv", (.20, .21, .22), .45, .7, .2)
    FY, FH = 7.4, 3.6
    fence = mesh("fence", [[-26, FY, 0], [14, FY, 0], [14, FY, FH], [-26, FY, FH]], [[0, 1, 2, 3]], False)
    fence.data.materials.append(n.m)
    posts = [[[px, FY + .05, 0], [px, FY + .05, 1.8], [px, FY + .05, FH + .05]] for px in np.arange(-25, 14, 3.0)]
    V, F = tube(posts, .032, 10); mesh("posts", V, F).data.materials.append(galv)
    for rz in (.08, FH):
        V, F = tube([[[-26, FY + .05, rz], [-6, FY + .05, rz], [14, FY + .05, rz]]], .024, 8); mesh("rail", V, F).data.materials.append(galv)
    # ---- far background: unlit blocks with a few windows and street lamps
    dark = simple("dark", (.010, .012, .016), .9)
    r = np.random.default_rng(12)
    for i in range(9):
        x0 = -38 + i * 7 + r.uniform(-1, 1)
        box("bld", (x0, 34 + r.uniform(0, 8), 0), (x0 + r.uniform(5, 8), 50, r.uniform(3.5, 9)), dark, 0)
    em = []
    for name, cc, s in (("warm", (1, .56, .22), 2.4), ("cool", (.55, .75, 1), 1.5)):
        m = Nodes(name); m.set(color=(0, 0, 0)); m.b.inputs["Emission Color"].default_value = (*cc, 1); m.b.inputs["Emission Strength"].default_value = s
        em.append(m.m)
    for i in range(9):
        bx, bz = r.uniform(-30, 22), r.uniform(1.2, 5.5)
        s = r.uniform(.05, .11)
        box("win", (bx, 33, bz), (bx + s * 1.6, 33.05, bz + s * 2.0), em[int(r.random() > .6)], 0)
    # ---- light
    warm = (1.0, .77, .50)
    spot("lamp", (-2.0, 2.4, 7.6), (-2.75, -.75, 0), 8200 * key_light, warm, 43, .06, .06)
    spot("hooplamp", (-3.2, -3.4, 7.8), (.05, .05, 3.2), 1500 * hoop_light, (1, .80, .56), 19, .35, .08)
    # edge lights reach the player and ball only (light linking), so the floor outside the pool stays black
    only = bpy.data.collections.new("actors"); S.collection.children.link(only)
    # an empty receiver collection would light everything, so keep one hidden triangle in it
    only.objects.link(mesh("dummy", [[0, 0, -5], [.01, 0, -5], [0, .01, -5]], [[0, 1, 2]]))
    for nm, p, e, c in (("rimcool", (-6.6, 5.2, 3.6), 5200, (.40, .62, 1.0)), ("rimwarm", (-1.2, 4.6, 4.2), 3000, (1.0, .66, .36)),
                        ("fill", (-6.5, -7.5, 3.0), 260, (.45, .62, 1.0))):
        spot(nm, p, (-3.5, -.4, 1.4), e, c, 50, .6, .22).light_linking.receiver_collection = only
    # the ball flies much closer to the lamps than anything else: give it its own, gentler set
    lamp = bpy.data.objects["lamp"]
    notball = bpy.data.collections.new("notball"); lamp.light_linking.receiver_collection = notball
    ballc = bpy.data.collections.new("ballset"); S.collection.children.link(ballc)
    ballc.objects.link(mesh("dummy2", [[0, 0, -5], [.01, 0, -5], [0, .01, -5]], [[0, 1, 2]]))
    for nm, p, a, e, c, ang in (("ball_lamp", lamp.location[:], (-2.75, -.75, 0), 4300, warm, 62), ("ball_cool", (-6.6, 5.2, 3.6), (-2.5, -.4, 2.2), 420, (.40, .62, 1.0), 80),
                                ("ball_fill", (-6.5, -7.5, 3.0), (-2, -.4, 2.4), 170, (.6, .72, 1.0), 70)):
        spot(nm, p, a, e, c, ang, .5, .1).light_linking.receiver_collection = ballc
    spot("fencewash", (-1.5, 4.5, 6.5), (-2.0, 8.0, .5), 170, (1, .7, .42), 95, 1, .2)
    w = bpy.data.worlds.new("w"); S.world = w; w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (.0030, .0040, .0062, 1)
    # ---- render settings
    S.render.engine = "CYCLES"
    c = S.cycles
    c.device = "CPU"; c.use_denoising = True; c.denoiser = "OPENIMAGEDENOISE"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transparent_max_bounces = 2, 2, 1, 4
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect = 3
    c.use_adaptive_sampling = True
    S.render.use_persistent_data = True
    S.view_settings.view_transform = "Raw" if "Raw" in [i.identifier for i in S.view_settings.bl_rna.properties["view_transform"].enum_items] else "Standard"
    S.render.image_settings.file_format = "OPEN_EXR"
    S.render.image_settings.color_depth = "16"
    S.render.image_settings.exr_codec = "ZIP"
    S.render.resolution_x, S.render.resolution_y = L.W, L.H
    S.render.resolution_percentage = 100
    if os.environ.get("THREADS"):
        S.render.threads_mode, S.render.threads = "FIXED", int(os.environ["THREADS"])
    return S


def ball_mesh():
    n = Nodes("ball")
    a = n.new("ShaderNodeAttribute"); a.attribute_name = "rest"
    q = n.new("ShaderNodeSeparateXYZ"); n.link(a.outputs["Vector"], q.inputs[0])
    x, y, z = q.outputs
    ax = n.math("ABSOLUTE", x)
    curve = n.math("ABSOLUTE", n.math("SUBTRACT", ax, n.math("SUBTRACT", .80, n.math("MULTIPLY", n.math("MULTIPLY", z, z), .42))))
    d = n.math("MINIMUM", n.math("MINIMUM", ax, n.math("ABSOLUTE", y)), n.math("MULTIPLY", curve, .8))
    seam = n.math("SUBTRACT", 1, n.math("SMOOTH_MIN", n.math("DIVIDE", d, .038), 1.0, .05))
    seam = n.math("MAXIMUM", seam, 0)
    seam = n.math("MINIMUM", n.math("MULTIPLY", seam, 2.2), 1)
    peb = n.noise(75, a.outputs["Vector"], 1)
    col = n.mix(n.noise(3, a.outputs["Vector"], 5), (.52, .165, .042), (.38, .105, .026))
    n.set(color=n.mix(seam, col, (.018, .012, .010)), rough=.50, spec=.4, normal=n.bump(n.math("SUBTRACT", peb, n.math("MULTIPLY", seam, 1.5)), .5, .004))
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=1)
    o = bpy.context.object; o.name = "ball"
    V = np.empty(len(o.data.vertices) * 3, np.float32); o.data.vertices.foreach_get("co", V); V = V.reshape(-1, 3)
    at = o.data.attributes.new("rest", "FLOAT_VECTOR", "POINT"); at.data.foreach_set("vector", V.ravel())
    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    o.data.materials.append(n.m)
    return o, V


def actors(work, parts, ball, spin, net):
    """Add moving objects. parts: name -> (frames, F) in world space."""
    from scipy.spatial.transform import Rotation as Ro
    skin = simple("skin", (.20, .105, .066), .48, 0, .12, spec=.5)
    mats = dict(body=skin, tee=simple("tee", (.030, .034, .042), .85, 0, .2, sheen=.25), shorts=simple("shorts", (.016, .018, .024), .55, 0, .2, sheen=.2),
                hair=simple("hair", (.003, .003, .003), .9), shoeL=simple("shoe", (.17, .175, .18), .5), shoeR=None)
    mats["shoeR"] = mats["shoeL"]
    obs = []
    for k, (fr, F) in (parts or {}).items():
        write_pc2(f"{work}/{k}.pc2", fr)
        o = mesh(k, fr[0], F); cached(o, f"{work}/{k}.pc2", 0); o.data.materials.append(mats[k])
        if k in ("tee", "shorts"):
            m = o.modifiers.new("s", "SOLIDIFY"); m.thickness = .004
            m = o.modifiers.new("u", "SUBSURF"); m.levels = m.render_levels = 1
        obs.append(o)
    lit = bpy.data.collections["actors"]
    if ball is not None:
        o, V = ball_mesh()
        fr = np.stack([Ro.from_quat(q).apply(V) * X.R + p for p, q in zip(ball, spin)])
        write_pc2(f"{work}/ball.pc2", fr); cached(o, f"{work}/ball.pc2", 0)
        bpy.data.collections["ballset"].objects.link(o)
        nb = bpy.data.collections["notball"]; nb.objects.link(o)
        nb.collection_objects[0].light_linking.link_state = "EXCLUDE"
    if net is not None:
        fr = [tube(net_paths(x), .0038, 5) for x in net]
        write_pc2(f"{work}/net.pc2", np.stack([f[0] for f in fr]))
        o = mesh("net", fr[0][0], fr[0][1]); cached(o, f"{work}/net.pc2", 0)
        o.data.materials.append(simple("cord", (.62, .61, .58), .75)); obs.append(o)
    for o in obs:
        if o.name != "net":
            lit.objects.link(o)
    return obs


def set_hoop_light(k):
    bpy.data.lights['hooplamp'].energy = 1500 * k


def blur(on=True, shutter=.38):
    r = bpy.context.scene.render
    r.use_motion_blur, r.motion_blur_shutter = on, shutter
