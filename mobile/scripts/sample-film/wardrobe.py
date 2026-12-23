"""Dress the shooter: tee and shorts (Blender cloth), shoes and hair skinned with the body."""
import os, struct
import bpy, numpy as np
from scipy.spatial import cKDTree

PRE = 14  # settle frames before the clip starts


def write_pc2(path, frames):
    f32 = np.ascontiguousarray(frames, np.float32)
    with open(path, "wb") as f:
        f.write(b"POINTCACHE2\0" + struct.pack("<iiffi", 1, f32.shape[1], 0.0, 1.0, f32.shape[0]))
        f.write(f32.tobytes())


def mesh(name, V, F, smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.asarray(V).tolist(), [], [list(map(int, f)) for f in F])
    me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def cached(ob, path, start):
    m = ob.modifiers.new("cache", "MESH_CACHE")
    m.cache_format, m.filepath, m.frame_start = "PC2", path, start
    m.interpolation = "LINEAR"
    m.forward_axis, m.up_axis = "POS_Y", "POS_Z"
    return m


def compact(F):
    ids = np.unique(np.concatenate([np.asarray(f) for f in F]))
    re = {int(v): i for i, v in enumerate(ids)}
    return ids, [[re[v] for v in f] for f in F]


def evaluated(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    e = ob.evaluated_get(dg)
    me = e.to_mesh()
    V = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", V)
    F = [list(p.vertices) for p in me.polygons]
    e.to_mesh_clear()
    return V.reshape(-1, 3), F


def normals(V, F):
    N = np.zeros_like(V)
    for f in F:
        n = np.cross(V[f[1]] - V[f[0]], V[f[-1]] - V[f[0]])
        N[f] += n
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)


class Wardrobe:
    """Garments as extra vertices on the body's rest mesh, with weights copied from it."""

    def __init__(self, body):
        self.b, V = body, body.V
        H = body.head
        self.parts = {}
        tights = [f for f, g in zip(body.faces, body.groups) if g == "helper-tights"]
        ids, F = compact(tights)
        T = V[ids]
        N = normals(T, F)
        waist, knee, neck = H["Hips"][2], H["LeftLeg"][2], H["Neck"][2]
        cen = np.array([T[f].mean(0) for f in F])
        elbow = H["LeftForeArm"]
        sh = H["LeftArm"]
        a = elbow - sh
        arm = lambda P: ((np.abs(P) * [0, 1, 0] + P * [1, 0, 1] - sh) @ a) / (a @ a)
        def on_arm(P):
            q = np.abs(P) * [0, 1, 0] + P * [1, 0, 1] - sh
            return np.linalg.norm(q - (q @ a / (a @ a)) * a) < .085 and P[2] < sh[2] and abs(P[1]) > .20
        tee = [f for f, c in zip(F, cen) if c[2] > waist - 0.085 and (not on_arm(c) or arm(c) < 0.66) and c[2] < neck - 0.012
               and not (abs(c[1]) > 0.24 and arm(c) >= 0.66)]
        shorts = [f for f, c in zip(F, cen) if knee + 0.045 < c[2] < waist + 0.035 and abs(c[1]) < 0.30]

        def grow(faces, fn):
            i, f = compact(faces)
            P, n = T[i].copy(), N[i]
            out = fn(P, n)
            return i, f, out

        def fn_tee(P, n):
            t = np.clip((neck + .02 - P[:, 2]) / 0.5, 0.12, 1)[:, None]
            torso = (np.abs(P[:, 1]) < 0.24)[:, None]
            Q = P + n * (0.008 + 0.026 * t)
            Q = np.where(torso, Q * [1.05, 1.08, 1], Q)
            low = np.clip((waist + .15 - P[:, 2]) / .25, 0, 1)[:, None]
            Q = np.where(torso, Q + n * [1, 1, 0] * .022 * low, Q)
            chest = waist + 0.26  # long hem: the shirt still covers the waistband with the arms up
            Q[:, 2] = np.where(torso[:, 0] & (Q[:, 2] < chest), chest - (chest - Q[:, 2]) * 1.30, Q[:, 2])
            return Q

        def fn_shorts(P, n):
            t = np.clip((waist - P[:, 2]) / (waist - knee), 0, 1)[:, None]
            return P + n * (0.010 + 0.046 * t)

        for name, faces, fn in (("tee", tee, fn_tee), ("shorts", shorts, fn_shorts)):
            i, f, Q = grow(faces, fn)
            self.add(name, Q, f, ids[i], subdiv=1)
        # hair: a close crop over the scalp
        bf = [f for f, g in zip(body.faces, body.groups) if g == "body"]
        top = V[:13380, 2].max()
        hx = H["Head"][0]
        def scalp(c):
            line = top - 0.082 if c[0] > hx + 0.045 else (top - 0.082 - (hx + 0.045 - c[0]) * 1.0)
            return c[2] > max(line, top - 0.20) and abs(c[1]) < 0.088
        hf = [f for f in bf if scalp(V[f].mean(0))]
        i, f = compact(hf)
        n = normals(V[i], f)
        edge = np.clip((V[i][:, 2] - (top - 0.17)) / 0.10, 0.25, 1)[:, None]
        self.add("hair", V[i] + n * 0.0075 * edge, f, i, subdiv=0)
        # shoes: offset foot, voxel remeshed so the toes merge, flat sole
        for side, sg in (("L", 1), ("R", -1)):
            ff = [f for f in bf if V[f].mean(0)[2] < 0.125 and V[f].mean(0)[1] * sg > 0]
            i, f = compact(ff)
            P = V[i] + normals(V[i], f) * 0.011
            P[:, 0] += np.where(P[:, 0] > .1, 0.014, 0)
            sole = P[:, 2] < 0.03
            P[sole, 2] = np.maximum(P[sole, 2] - .004, -0.004)
            ob = mesh("shoe", P, f)
            m = ob.modifiers.new("s", "SOLIDIFY"); m.thickness, m.offset = 0.012, 0
            m = ob.modifiers.new("r", "REMESH"); m.mode, m.voxel_size = "VOXEL", 0.0075
            m = ob.modifiers.new("sm", "SMOOTH"); m.factor, m.iterations = 0.5, 5
            Q, QF = evaluated(ob)
            bpy.data.objects.remove(ob)
            Q = Q.astype(float)
            Q[:, 2] = np.maximum(Q[:, 2], -0.001)
            self.add("shoe" + side, Q, QF, None, subdiv=0)

    def add(self, name, Q, F, src, subdiv):
        b = self.b
        if subdiv:
            ob = mesh("tmp", Q, F)
            m = ob.modifiers.new("s", "SUBSURF"); m.levels = m.render_levels = subdiv
            Q, F = evaluated(ob); Q = Q.astype(float)
            bpy.data.objects.remove(ob)
        d, k = cKDTree(b.V[:13380]).query(Q, k=4)
        w = 1 / (d + 1e-4); w /= w.sum(1, keepdims=True)
        W = np.einsum("ij,ijk->ik", w, b.W[k])
        s = len(b.V)
        b.V = np.vstack([b.V, Q]); b.W = np.vstack([b.W, W])
        self.parts[name] = (np.arange(s, s + len(Q)), F)

    def simulate(self, V, work):
        """V: posed vertices (frames, all, 3). Returns dict name -> (frames, F)."""
        bpy.ops.wm.read_factory_settings(use_empty=True)
        S = bpy.context.scene
        n = len(V)
        full = np.concatenate([np.repeat(V[:1], PRE, 0), V])
        S.frame_start, S.frame_end = 0, len(full) - 1
        S.render.fps = 30
        bf = [f for f, g in zip(self.b.faces, self.b.groups) if g == "body"]
        os.makedirs(work, exist_ok=True)
        write_pc2(f"{work}/body.pc2", full[:, :13380])
        col = mesh("col", full[0, :13380], bf)
        cached(col, f"{work}/body.pc2", 0)
        c = col.modifiers.new("c", "COLLISION")
        col.collision.thickness_outer = 0.004
        col.collision.cloth_friction = 8
        out, obs = {}, {}
        for name in ("shorts", "tee"):
            ids, F = self.parts[name]
            P0 = full[0][ids]
            ob = mesh(name, P0, F)
            rest = self.b.V[ids]
            g = ob.vertex_groups.new(name="pin")
            if name == "shorts":
                w = np.clip((rest[:, 2] - (rest[:, 2].max() - 0.05)) / 0.03, 0, 1)
            else:
                w = np.clip((rest[:, 2] - (rest[:, 2].max() - 0.055)) / 0.04, 0, 1)
                top = (np.abs(rest[:, 1]) > 0.17) & (rest[:, 2] > self.b.head["LeftArm"][2] - 0.10)
                w = np.maximum(w, 0.55 * top)  # sleeves sit on the shoulders
            for i, x in enumerate(w):
                if x > 0:
                    g.add([i], float(x), "REPLACE")
            # pinned vertices follow the skinned garment
            write_pc2(f"{work}/{name}_pin.pc2", full[:, ids])
            cached(ob, f"{work}/{name}_pin.pc2", 0)
            m = ob.modifiers.new("cloth", "CLOTH")
            st = m.settings
            st.quality, st.mass, st.air_damping = 7, 0.22, 1.2
            st.tension_stiffness = st.compression_stiffness = 14
            st.shear_stiffness, st.bending_stiffness = 6, 0.35
            st.tension_damping = st.compression_damping = 6
            st.vertex_group_mass = "pin"
            st.pin_stiffness = 5
            m.collision_settings.distance_min = 0.004
            m.collision_settings.collision_quality = 3
            m.collision_settings.use_self_collision = False
            m.point_cache.frame_start, m.point_cache.frame_end = 0, len(full) - 1
            obs[name] = (ob, F)
            out[name] = []
        for fr in range(len(full)):
            S.frame_set(fr)
            dg = bpy.context.evaluated_depsgraph_get()
            for name, (ob, F) in obs.items():
                me = ob.evaluated_get(dg).data
                a = np.empty(len(me.vertices) * 3, np.float32)
                me.vertices.foreach_get("co", a)
                if fr >= PRE:
                    out[name].append(a.reshape(-1, 3))
        res = {k: (np.array(v), obs[k][1]) for k, v in out.items()}
        # skin hidden by clothes is dropped, so it can never poke through
        R0, H = self.b.V, self.b.head
        def hidden(f):
            c = R0[f].mean(0)
            torso = abs(c[1]) < 0.205 and H["Hips"][2] - .05 < c[2] < H["Neck"][2] - 0.06
            return torso or (abs(c[1]) < .27 and H["LeftLeg"][2] + .16 < c[2] <= H["Hips"][2] - .05)
        res["body"] = (V[:, :13380], [f for f in bf if not hidden(f)])
        for k in ("hair", "shoeL", "shoeR"):
            ids, F = self.parts[k]
            res[k] = (V[:, ids], F)
        return res
