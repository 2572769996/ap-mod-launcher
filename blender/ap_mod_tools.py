"""AP Mod Tools: natural body sliders, jiggle zones with motion preview, part removal and
mod export for Azur Promilia characters.

Install: Edit > Preferences > Add-ons > (v) > Install from Disk... > pick this file > enable.
Use: in the 3D view press N, open the "AP Mod" tab, click "Start shaping".

Shaping model
- Chest: the surface inflates along its own (seam-averaged) normals inside the region the
  game's skin weights mark as breast, plus a soft margin. Upward-facing surface grows less,
  the lower half fills, and the outer part droops with size (Lift fights that).
- Butt: a balloon pushed out from inside the pelvis, so a skirt over it moves with it. The
  region stops at the gluteal fold, so the back of the thigh is not stretched.
- Belly: a broad smooth forward bump (height, width and sag adjustable) with very little
  droop; an optional fat fold adds a soft crease with a small roll above it.
- Skirt length: skirt vertices follow their skirt bones as each skirt chain is scaled from
  its first bone; the mod builder scales the game's skirt bones the same way.
- Thighs/waist change girth around the bone axis; hips widen sideways.
- The final displacement is smoothed over the mesh (seam-aware) and may not cross the
  body's centre line, which keeps the cleavage clean.
Results live in the shape key "AP_regions" (applied before the skeleton, like the game).

Jiggle model (the game's own chest physics, MagicaCloth2 BoneSpring). Flesh is anchored:
each zone gets a small jiggle bone under every body bone that carries its flesh (the leg's
twist/adjust bones for thighs and butt, hips and spine for the belly), and each vertex
hands part of its strongest carrier's weight to that bone's jiggle child. With no jiggle
the body moves exactly like the game's own skinning; the jiggle only adds a wobble on
top, so flesh shakes in place instead of detaching. "Impact reach" moves the point that
feels the motion further out along the carrying bone (a lever): when a foot lands and the
leg stops, that point is jolted harder, so firm flesh gets a short, strong shake along and
across the bone instead of a slow sway. In the game each zone has its own
spring component, so chest, butt, belly and thighs each have their own settings.
Per game physics step (90 per second) the point keeps its speed minus "Damping", feels
"Sway" of the body's own movement (the rest moves it rigidly), is pulled back by
"Firmness" and stays within "Max travel" of rest; "Limit" restricts one direction
(up/down, front/back or side to side). The game then shows "Strength" of the simulated
offset: the game's own physics use 20%. The preview computes exactly these steps.
Chest settings are the game's chest component, which also moves the ears.
"""

bl_info = {
    "name": "AP Mod Tools",
    "author": "AP-Modding",
    "version": (0, 9, 10),
    "blender": (4, 2, 0),
    "location": "3D View > Sidebar (N) > AP Mod",
    "description": "Body sliders, jiggle zones, motion preview and mod export for Azur Promilia",
    "category": "Object",
}

import datetime  # noqa: E402
import glob  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

REGION_KEY = "AP_regions"
SCULPT_KEY = "AP_sculpt"
ORIG_ATTR = "ap_orig"
UP = np.array([0.0, 0.0, 1.0])
# game (Unity) space -> Blender space: x -> -x, up y -> z, forward z -> -y
C = np.array([[-1.0, 0, 0, 0], [0, 0, -1.0, 0], [0, 1.0, 0, 0], [0, 0, 0, 1.0]])
C_INV = C.T

# property -> (label, default, min, max, group, description)
SLIDERS = {
    "chest_size": ("Size", 1.0, 0.6, 2.2, "Chest", "Breast volume"),
    "chest_lift": (
        "Lift",
        0.0,
        -1.0,
        1.0,
        "Chest",
        "Negative: heavier, hangs lower. Positive: perkier",
    ),
    "chest_shape": ("Shape", 1.0, 0.0, 2.0, "Chest", "Low: round and wide. High: projected"),
    "chest_spacing": (
        "Spacing",
        0.0,
        -1.0,
        1.0,
        "Chest",
        "Negative: closer together. Positive: apart",
    ),
    "chest_height": ("Height", 0.0, -1.0, 1.0, "Chest", "Move both breasts up or down"),
    "butt_size": ("Size", 1.0, 0.6, 2.0, "Butt", "Buttock volume"),
    "butt_lift": (
        "Lift",
        0.0,
        -1.0,
        1.0,
        "Butt",
        "Negative: heavier. Positive: rounder and higher",
    ),
    "hips": ("Hip width", 1.0, 0.7, 1.6, "Body", "Pelvis width"),
    "thighs": ("Thighs", 1.0, 0.7, 1.6, "Body", "Thigh girth"),
    "waist": ("Waist", 1.0, 0.7, 1.4, "Body", "Waist girth"),
    "belly": ("Size", 1.0, 0.7, 2.0, "Belly", "Belly roundness"),
    "belly_height": ("Height", 0.0, -1.0, 1.0, "Belly", "Move the belly up or down"),
    "belly_width": ("Width", 1.0, 0.6, 1.6, "Belly", "Narrow or wide belly"),
    "belly_sag": (
        "Sag",
        0.0,
        -1.0,
        1.0,
        "Belly",
        "Negative: high and round. Positive: heavier, sits lower",
    ),
    "belly_fold": ("Fat fold", 0.0, 0.0, 1.0, "Belly", "A soft crease with a small roll above"),
    "belly_fold_height": ("Fold height", 0.0, -1.0, 1.0, "Belly", "Where the fold sits"),
    "skirt_length": (
        "Skirt length",
        1.0,
        0.4,
        1.6,
        "Clothes",
        "Shorter or longer skirt. In the game the skirt's physics bones change with it",
    ),
}
GROUPS = ("Chest", "Butt", "Belly", "Body", "Clothes")

# zone -> (label, sides, parent bone pattern)
ZONES = {
    "butt": ("Butt", ("L", "R"), "Hips"),
    "belly": ("Belly", ("C",), "LowerBack"),
    "thighs": ("Thighs", ("L", "R"), "{side}UpLeg"),
}
SIDE_NAME = {"L": "Left", "R": "Right", "C": ""}

# physics setting -> (label, min, max, game field, description)
PHYSICS = {
    "spring": (
        "Firmness",
        0.005,
        0.4,
        "springPower",
        "How strongly the jiggle point is pulled back to rest. Lower = looser, slower bounce",
    ),
    "damping": (
        "Damping",
        0.0,
        0.6,
        "damping",
        "Speed lost per physics step. The game's chest uses 0.3: one soft sway, no bounce. "
        "0.05-0.1 bounces a few times, 0 never settles",
    ),
    "travel": (
        "Max travel",
        0.01,
        0.3,
        "limitDistance",
        "Furthest the jiggle point may move away from rest, in metres",
    ),
    "sway": (
        "Sway",
        0.0,
        1.0,
        "localInertia",
        "How much of the body's own movement is felt. The game's chest uses 0.1",
    ),
    "strength": (
        "Strength",
        0.05,
        1.0,
        "blendWeight",
        "How much of the simulated movement is shown. The game's own physics show 20%",
    ),
    "limit": (
        "Limit",
        0.0,
        1.0,
        "normalLimitRatio",
        "Travel allowed in the limited direction, compared to Max travel. Lower = little "
        "movement that way (e.g. thighs barely bounce up and down)",
    ),
    "gravity": ("Gravity", 0.0, 5.0, "gravity", "Downward pull on the jiggle point"),
    "reach": (
        "Impact reach",
        1.0,
        8.0,
        None,  # Blender only: where the jiggle bones sit
        "Moves the point that feels the motion further out along the bone. Higher = each "
        "footstep or stop hits harder, for a short strong shake (use with high Firmness)",
    ),
    "bounce": (
        "Up/down shake",
        0.0,
        1.0,
        None,  # Blender only: moves the thigh's jiggle point in front of the bone
        "Adds an up-and-down bounce to the thigh shake (visible from the front). "
        "0 = only front/back and sideways",
    ),
}
PHYSICS_PARTS = ("chest", "butt", "belly", "thighs")
CHEST_KEYS = tuple(k for k in PHYSICS if k not in ("limit", "reach", "bounce"))  # game's own bones
# limited direction -> (Blender direction, label, description)
LIMIT_AXES = {
    "UPDOWN": ((0.0, 0.0, 1.0), "Up/down", "Limit movement along the body's length"),
    "FRONTBACK": ((0.0, 1.0, 0.0), "Front/back", "Limit movement in and out of the body"),
    "SIDE": ((1.0, 0.0, 0.0), "Side to side", "Limit sideways movement"),
}
PART_AXIS = {"chest": "UPDOWN", "butt": "FRONTBACK", "belly": "UPDOWN", "thighs": "UPDOWN"}
GAME_CHEST = {
    "spring": 0.04,
    "damping": 0.3,
    "travel": 0.10,
    "sway": 0.1,
    "strength": 0.2,
    "limit": 1.0,
    "gravity": 0.0,
    "reach": 1.0,
    "bounce": 0.0,
}
PART_DEFAULTS = {
    "chest": GAME_CHEST,
    # firm muscle: short strong shake on impacts, no swaying (front/back limited)
    "butt": {
        "spring": 0.3,
        "damping": 0.12,
        "travel": 0.05,
        "sway": 1.0,
        "strength": 1.0,
        "limit": 0.5,
        "gravity": 0.0,
        "reach": 4.0,
        "bounce": 0.0,
    },
    "belly": {
        "spring": 0.12,
        "damping": 0.15,
        "travel": 0.03,
        "sway": 0.6,
        "strength": 0.7,
        "limit": 0.7,
        "gravity": 0.0,
        "reach": 1.0,
        "bounce": 0.0,
    },
    # flesh on a bone: shakes along and across the thigh when the foot lands
    "thighs": {
        "spring": 0.18,
        "damping": 0.2,
        "travel": 0.05,
        "sway": 1.0,
        "strength": 1.0,
        "limit": 1.0,
        "gravity": 0.0,
        "reach": 5.0,
        "bounce": 0.6,
    },
}
# very visible, for checking in the game that a part moves at all (Up/down is kept)
STRONG_TEST = {
    "spring": 0.03,
    "damping": 0.03,
    "travel": 0.15,
    "sway": 1.0,
    "strength": 1.0,
    "gravity": 0.0,
}
MESH_REGISTRY = "ap_known_meshes"  # scene property: every game mesh seen (JSON)

_cache: dict = {}
_capabilities: dict | None = None
_motions: dict = {}
_motion_items: list = []


# =========================================================================== helpers
def skeleton():
    return next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)


def game_meshes():
    return [o for o in bpy.data.objects if o.type == "MESH" and "ap_mesh_name" in o]


def shaped_meshes():
    return [o for o in game_meshes() if any(m.type == "ARMATURE" for m in o.modifiers)]


def bone_head(arm, name):
    bone = arm.data.bones.get(name)
    return np.array(arm.matrix_world @ bone.head_local) if bone else None


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def unit(v):
    return v / (np.linalg.norm(v) + 1e-12)


def mesh_data(obj):
    """Cached rest positions/normals (world), seam groups, edges and breast weights."""
    n = len(obj.data.vertices)
    entry = _cache.get(obj.name)
    if entry and entry["n"] == n:
        return entry
    key = obj.data.shape_keys.key_blocks["Basis"]
    co = np.empty(n * 3)
    key.data.foreach_get("co", co)
    m = np.array(obj.matrix_world)
    base = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
    nrm = np.empty(n * 3)
    obj.data.vertices.foreach_get("normal", nrm)
    nrm = nrm.reshape(-1, 3) @ m[:3, :3].T
    # vertices split at UV seams share a position: treat them as one so nothing cracks
    _, group = np.unique(np.round(base, 5), axis=0, return_inverse=True)
    group = group.ravel()
    ngroups = int(group.max()) + 1
    summed = np.zeros((ngroups, 3))
    np.add.at(summed, group, nrm)
    nrm = summed[group]
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
    edges = np.empty(len(obj.data.edges) * 2, dtype=np.int64)
    obj.data.edges.foreach_get("vertices", edges)
    gedges = group[edges.reshape(-1, 2)]
    gedges = gedges[gedges[:, 0] != gedges[:, 1]]
    gedges = np.unique(np.sort(gedges, axis=1), axis=0) if len(gedges) else gedges
    weights = {}
    for side, names in (
        ("L", ("LeftInnerBreast", "LeftOuterBreast")),
        ("R", ("RightInnerBreast", "RightOuterBreast")),
    ):
        idx = {obj.vertex_groups[g].index for g in names if g in obj.vertex_groups}
        w = np.zeros(n)
        if idx:
            for v in obj.data.vertices:
                for g in v.groups:
                    if g.group in idx:
                        w[v.index] += g.weight
        weights[side] = np.clip(w, 0, 1)
    entry = {
        "n": n,
        "part": obj.get("ap_part", ""),
        "base": base,
        "nrm": nrm,
        "group": group,
        "ngroups": ngroups,
        "gedges": gedges,
        "w": weights,
        "inv": np.array(obj.matrix_world.inverted()),
    }
    _cache[obj.name] = entry
    return entry


# =========================================================================== body frames
class Mound:
    """A mass on the body wall: base point, outward normal, up/lateral axes, size."""

    def __init__(self, base, normal, lateral_hint, a, b, hmax, b_down=None):
        self.N = unit(np.asarray(normal, dtype=float))
        self.U = unit(UP - UP.dot(self.N) * self.N)
        lat = np.cross(self.U, self.N)
        self.L = lat if lat.dot(lateral_hint) >= 0 else -lat
        self.B = np.asarray(base, dtype=float)
        self.a, self.b, self.hmax = a, b, max(hmax, 0.02)
        self.b_down = b if b_down is None else b_down

    def coords(self, P):
        d = P - self.B
        return d @ self.N, d @ self.L, d @ self.U


def breast_mound(side, scale, lm=None):
    """Chest frame from native breast weights, or from torso geometry on simpler rigs."""
    pts, ws = [], []
    for obj in shaped_meshes():
        data = mesh_data(obj)
        w = data["w"][side]
        sel = w > 0.02
        pts.append(data["base"][sel])
        ws.append(w[sel])
    if not pts or sum(len(p) for p in pts) < 20:
        return geometric_breast_mound(side, scale, lm)
    pts, ws = np.concatenate(pts), np.concatenate(ws)
    rim = pts[(ws > 0.02) & (ws < 0.3)]
    core = pts[ws > 0.6] if (ws > 0.6).sum() > 10 else pts[ws > 0.3]
    c0 = rim.mean(axis=0)
    normal = np.linalg.svd(rim - c0, full_matrices=False)[2][2]
    if normal.dot([0, -1, 0]) < 0:  # characters face -Y in Blender
        normal = -normal
    normal = unit(normal + np.array([0, -0.6, 0]))
    centroid = core.mean(axis=0)
    base = centroid - (centroid - c0).dot(normal) * normal
    outward = np.array([1.0 if side == "L" else -1.0, 0, 0])
    m = Mound(base, normal, outward, 0.1, 0.1, 0.1)
    h, x, y = m.coords(pts[ws > 0.3])
    m.a = max(np.abs(x).max() * 1.15, 0.05 * scale)
    m.b = m.b_down = max(np.abs(y).max() * 1.3, 0.05 * scale)
    m.hmax = max(h.max(), 0.03 * scale)
    return m


def geometric_breast_mound(side, scale, lm=None):
    """Find a symmetric chest surface without relying on breast vertex groups.

    Bodies 01-03 are skinned to the torso only. Their spine landmarks still define the
    chest reliably; front-facing, body-weighted outfit vertices determine its depth. The
    same spatial frame then moves skin and clothing together.
    """
    lm = lm or landmarks()
    sx = 1.0 if side == "L" else -1.0
    spine1 = lm["spine1"]
    chest_z = spine1[2] - 0.018 * scale
    torso_y = (lm["spine"][1] + spine1[1]) * 0.5
    base = np.array([sx * 0.055 * scale, torso_y, chest_z])
    candidates = []
    for obj in shaped_meshes():
        if "_cloth_" not in obj.get("ap_part", ""):
            continue
        data = mesh_data(obj)
        P, N = data["base"], data["nrm"]
        body = body_fraction(obj)
        select = (
            (body > 0.5)
            & (sx * P[:, 0] > 0.012 * scale)
            & (sx * P[:, 0] < 0.15 * scale)
            & (np.abs(P[:, 2] - chest_z) < 0.085 * scale)
            & ((N @ np.array([0.0, -1.0, 0.0])) > 0.12)
        )
        if select.any():
            candidates.append(P[select])
    if not candidates:
        return None
    points = np.concatenate(candidates)
    depth = torso_y - points[:, 1]
    depth = depth[depth > 0.005 * scale]
    if len(depth) < 12:
        return None
    hmax = max(float(np.percentile(depth, 85)), 0.035 * scale)
    return Mound(
        base,
        [0.0, -1.0, 0.05],
        [sx, 0.0, 0.0],
        0.075 * scale,
        0.075 * scale,
        hmax,
        b_down=0.065 * scale,
    )


def landmarks():
    arm = skeleton()

    def g(name, fallback=None):
        v = bone_head(arm, name)
        return v if v is not None else fallback

    hips = g("Hips")
    lowback = g("LowerBack", hips + [0, 0, 0.07])
    spine = g("Spine", lowback + [0, 0, 0.1])
    spine1 = g("Spine1", spine + [0, 0, 0.1])
    neck = g("Neck", spine1 + [0, 0, 0.12])
    upleg = g("LeftUpLeg", hips + [0.08, 0, 0])
    knee = g("LeftLeg", upleg - [0, 0, 0.42])
    height = max(np.ptp(mesh_data(o)["base"][:, 2]) for o in shaped_meshes()) or 1.7
    return {
        "hips": hips,
        "lowback": lowback,
        "spine": spine,
        "spine1": spine1,
        "neck": neck,
        "upleg": upleg,
        "knee": knee,
        "k": height / 1.7,
    }


def body_frames():
    lm = landmarks()
    k = lm["k"]
    frames = {"lm": lm}
    for side in ("L", "R"):
        frames[f"chest_{side}"] = breast_mound(side, k, lm)
        sx = 1.0 if side == "L" else -1.0
        hips, upleg = lm["hips"], lm["upleg"]
        base = np.array([sx * abs(upleg[0]) * 0.85, hips[1] + 0.01 * k, hips[2] - 0.09 * k])
        normal = np.array([sx * 0.25, 1.0, -0.15])  # backward, a bit outward and down
        frames[f"butt_{side}"] = Mound(
            base, normal, [sx, 0, 0], 0.11 * k, 0.13 * k, 0.12 * k, b_down=0.075 * k
        )
    belly_base = np.array([0, lm["lowback"][1], (lm["hips"][2] + lm["lowback"][2]) / 2 + 0.02 * k])
    frames["belly"] = Mound(belly_base, [0, -1, 0], [1, 0, 0], 0.11 * k, 0.10 * k, 0.10 * k)
    return frames


def model_capabilities(refresh=False):
    """Features the opened outfit can actually support; UI and export share this."""
    global _capabilities
    if _capabilities is not None and not refresh:
        return _capabilities
    arm = skeleton()
    names = [b.name for b in arm.data.bones] if arm else []

    def removable(keyword):
        if any(removable_bone(name, keyword) for name in names):
            return True
        return any(
            keyword in obj.get("ap_mesh_name", "").lower()
            or any(removable_bone(group.name, keyword) for group in obj.vertex_groups)
            for obj in shaped_meshes()
        )

    frames = body_frames() if arm and shaped_meshes() else {}
    _capabilities = {
        "chest_shape": all(frames.get(f"chest_{side}") is not None for side in ("L", "R")),
        "native_chest": any(name in names for name in ("LeftInnerBreast", "RightInnerBreast")),
        "skirt": removable("skirt"),
        "tail": removable("tail"),
    }
    _capabilities["clothes"] = _capabilities["skirt"] or _capabilities["tail"]
    return _capabilities


# =========================================================================== deformers
def footprint(P, m, scale=1.0):
    _, x, y = m.coords(P)
    b = np.where(y >= 0, m.b, m.b_down) * scale
    s2 = (x / (m.a * scale)) ** 2 + (y / b) ** 2
    return np.clip(1 - s2, 0, 1) ** 2


def grow_mound(P, nrm, m, mask, size, lift, shape=1.0):
    """Chest growth: inflate along normals with gravity weighting and droop."""
    h, _, y = m.coords(P)
    mask = mask * smoothstep(-0.012, 0.012, h)
    if not mask.any() or abs(size - 1) < 1e-6 and abs(lift) < 1e-6:
        return np.zeros_like(P)
    grow = size - 1.0
    h_rel = np.clip(np.maximum(h, 0) / m.hmax, 0, 1.3)
    n_up, n_out, n_side = nrm @ m.U, nrm @ m.N, np.abs(nrm @ m.L)
    gain = 0.45 + 0.55 * h_rel
    gain *= 1 - 0.8 * np.maximum(n_up, 0) + 0.3 * np.maximum(-n_up, 0)
    gain *= 1 + 0.6 * (shape - 1) * np.maximum(n_out, 0) - 0.4 * (shape - 1) * n_side
    amount = grow * m.hmax * 0.85 * gain
    d = amount[:, None] * nrm
    d += (grow * 0.25 * np.minimum(y, 0))[:, None] * m.U
    h_new = np.maximum(h, 0) + amount * np.maximum(n_out, 0)
    droop = max(0.0, 0.36 * grow) - 0.28 * lift
    tip = np.clip(h_new / (m.hmax * max(size, 0.5)), 0, 1.4)
    d -= (droop * h_new * tip)[:, None] * m.U
    return d * mask[:, None]


def move_mound(P, m, mask, spacing, height):
    """Shift a mound sideways/vertically with a wide soft falloff (no folds)."""
    if abs(spacing) < 1e-9 and abs(height) < 1e-9:
        return np.zeros_like(P)
    shift = spacing * m.L + height * m.U
    return mask[:, None] * shift[None, :]


def grow_balloon(P, m, center, mask, size, lift):
    """Push everything in the mask outward from an interior center (skirts follow)."""
    h, _, _ = m.coords(P)
    mask = mask * smoothstep(-0.01, 0.02, h)
    if not mask.any() or abs(size - 1) < 1e-6 and abs(lift) < 1e-6:
        return np.zeros_like(P)
    grow = size - 1.0
    r = P - center
    dist = np.linalg.norm(r, axis=1, keepdims=True) + 1e-9
    up = (r / dist) @ m.U
    gain = 1 - 0.55 * np.maximum(up, 0) + 0.25 * np.maximum(-up, 0)
    d = r * (grow * 0.9 * gain)[:, None]
    droop = max(0.0, 0.2 * grow) - 0.2 * lift
    reach = np.clip(np.maximum(h, 0) / m.hmax, 0, 1.5)
    d -= (droop * m.hmax * reach * reach)[:, None] * m.U
    return d * mask[:, None]


def belly_params(s, k):
    """Centre height, half width and sag of the belly bump (from the belly sliders)."""
    return {
        "yc": (-0.01 + 0.05 * s.get("belly_height", 0.0)) * k,
        "wx": 0.08 * k * s.get("belly_width", 1.0),
        "sag": s.get("belly_sag", 0.0),
    }


def belly_mask(P, m, k, bp=None):
    bp = bp or belly_params({}, k)
    h, x, y = m.coords(P)
    sag = bp["sag"]
    below = 0.085 * k * max(1 + 0.4 * sag, 0.6)
    above = 0.06 * k * max(1 - 0.3 * sag, 0.6)
    dy = y - bp["yc"]
    sy = np.where(dy >= 0, above, below)
    bump = np.exp(-0.5 * ((x / bp["wx"]) ** 2 + (dy / sy) ** 2))
    return bump * smoothstep(-0.05, 0.03, h)


def grow_belly(P, m, s, k):
    """A broad, smooth forward bump; height, width and sag from the belly sliders."""
    grow = s["belly"] - 1.0
    if abs(grow) < 1e-6:
        return np.zeros_like(P)
    bp = belly_params(s, k)
    h, x, y = m.coords(P)
    w = belly_mask(P, m, k, bp)
    sag = bp["sag"]
    lower = np.clip(-(y - bp["yc"]) / (0.07 * k), -1.0, 1.0)  # +1 below the centre
    d = (grow * 0.055 * k * w * (1 + 0.35 * sag * lower))[:, None] * m.N
    d += (grow * 0.25 * s.get("belly_width", 1.0) * w * x)[:, None] * m.L
    droop = 0.1 + 0.25 * max(sag, 0.0) - 0.15 * max(-sag, 0.0)
    d -= (grow * droop * w * np.maximum(h, 0))[:, None] * m.U
    return d


def belly_fold(P, m, s, k):
    """A soft crease under the belly with a small roll of flesh above it (not smoothed, so
    it stays crisp; deeper on a bigger belly)."""
    fold = s.get("belly_fold", 0.0)
    if fold <= 0:
        return np.zeros_like(P)
    bp = belly_params(s, k)
    h, x, y = m.coords(P)
    yf = bp["yc"] + (0.01 + 0.07 * s.get("belly_fold_height", 0.0)) * k  # 0 = navel
    lat = np.exp(-0.5 * (x / (0.11 * k * s.get("belly_width", 1.0))) ** 2)
    front = smoothstep(0.02 * k, 0.07 * k, h)
    amount = fold * (1.0 + max(s["belly"] - 1.0, 0.0)) * lat * front
    crease = np.exp(-0.5 * ((y - yf) / (0.012 * k)) ** 2)
    roll = np.exp(-0.5 * ((y - yf - 0.03 * k) / (0.02 * k)) ** 2)
    d = (-0.02 * k * amount * crease)[:, None] * m.N
    d += (0.016 * k * amount * roll)[:, None] * (0.8 * m.N - 0.5 * m.U)
    return d


def thigh_mask(P, a0, a1, radius, side_sign):
    axis = a1 - a0
    t = (P - a0) @ axis / axis.dot(axis)
    closest = a0 + np.clip(t, 0, 1)[:, None] * axis
    dist = np.linalg.norm(P - closest, axis=1)
    # soft tissue of the upper thigh: full near the top, fading out well above the knee
    w = smoothstep(-0.05, 0.12, t) * (1 - smoothstep(0.3, 0.7, t))
    w *= 1 - smoothstep(radius * 0.75, radius, dist)
    w *= smoothstep(0.0, 0.02, side_sign * P[:, 0])
    return w


def girth(P, a0, a1, factor, t_lo, t_hi, radius, side_sign=0.0):
    """Scale distance from the a0->a1 axis by factor, faded along the axis and by distance."""
    if abs(factor - 1) < 1e-6:
        return np.zeros_like(P)
    axis = a1 - a0
    t = (P - a0) @ axis / axis.dot(axis)
    closest = a0 + np.clip(t, 0, 1)[:, None] * axis
    r = P - closest
    dist = np.linalg.norm(r, axis=1)
    w = smoothstep(t_lo[0], t_lo[1], t) * (1 - smoothstep(t_hi[0], t_hi[1], t))
    w *= 1 - smoothstep(radius * 0.75, radius, dist)
    if side_sign:
        w *= smoothstep(0.0, 0.02, side_sign * P[:, 0])
    return r * (factor - 1) * w[:, None]


def displacement(P, data, s, frames):
    lm, k = frames["lm"], frames["lm"]["k"]
    N = data["nrm"]
    d = np.zeros_like(P)
    for side, sx in (("L", 1.0), ("R", -1.0)):
        chest = frames[f"chest_{side}"]
        if chest is not None and "_cloth_" in data["part"]:
            h = chest.coords(P)[0]
            mask = np.maximum(smoothstep(0.0, 0.5, data["w"][side]), 0.8 * footprint(P, chest))
            d += grow_mound(P, N, chest, mask, s["chest_size"], s["chest_lift"], s["chest_shape"])
            wide = np.maximum(smoothstep(0.0, 0.5, data["w"][side]), footprint(P, chest, 1.6))
            wide *= smoothstep(-0.03, 0.02, h)
            d += move_mound(
                P, chest, wide, s["chest_spacing"] * 0.025 * k, s["chest_height"] * 0.03 * k
            )
        butt = frames[f"butt_{side}"]
        center = butt.B + butt.N * 0.03 * k
        d += grow_balloon(P, butt, center, footprint(P, butt), s["butt_size"], s["butt_lift"])
        up, kn = lm["upleg"] * [sx, 1, 1], lm["knee"] * [sx, 1, 1]
        d += girth(P, up, kn, s["thighs"], (-0.05, 0.12), (0.75, 1.0), 0.16 * k, sx)
    hips = lm["hips"]
    if abs(s["hips"] - 1) > 1e-6:
        band = smoothstep(hips[2] - 0.2 * k, hips[2] - 0.1 * k, P[:, 2]) * (
            1 - smoothstep(hips[2] + 0.02 * k, hips[2] + 0.1 * k, P[:, 2])
        )
        band *= 1 - smoothstep(0.2 * k, 0.26 * k, np.abs(P[:, 0]))
        d[:, 0] += P[:, 0] * (s["hips"] - 1) * band
    waist_c = (lm["lowback"] + lm["spine"]) / 2
    top, bottom = waist_c + [0, 0, 0.12 * k], waist_c - [0, 0, 0.1 * k]
    d += girth(P, bottom, top, s["waist"], (0.0, 0.35), (0.65, 1.0), 0.22 * k)
    d += grow_belly(P, frames["belly"], s, k)
    return d


def smooth_field(disp, data, iterations=6, lam=0.5):
    """Laplacian-smooth a displacement field over the mesh, treating seam twins as one."""
    group, gedges, n = data["group"], data["gedges"], data["ngroups"]
    if not len(gedges) or not np.any(disp):
        return disp
    cnt = np.bincount(group, minlength=n).astype(float)
    g = np.stack([np.bincount(group, disp[:, i], minlength=n) for i in range(3)], axis=1)
    g /= np.maximum(cnt, 1)[:, None]
    a, b = gedges[:, 0], gedges[:, 1]
    deg = np.bincount(a, minlength=n) + np.bincount(b, minlength=n)
    has = deg > 0
    for _ in range(iterations):
        acc = np.stack(
            [
                np.bincount(a, g[b, i], minlength=n) + np.bincount(b, g[a, i], minlength=n)
                for i in range(3)
            ],
            axis=1,
        )
        avg = np.where(has[:, None], acc / np.maximum(deg, 1)[:, None], g)
        g = g + lam * (avg - g)
    return g[group]


def keep_midline(P, d):
    """Nothing may cross the body's centre plane (keeps the cleavage from folding)."""
    x0 = P[:, 0]
    x1 = x0 + d[:, 0]
    crossing = (np.abs(x0) > 0.002) & ((x1 * x0 < 0) | (np.abs(x1) < 0.2 * np.abs(x0)))
    d[crossing, 0] = 0.2 * x0[crossing] - x0[crossing]
    return d


def skirt_deltas(arm, length):
    """Rest-position change of every skirt bone when each skirt chain is scaled from its
    first bone (the same change the mod builder makes to the game's skirt bones)."""
    out = {}
    if abs(length - 1.0) < 1e-6 or arm is None:
        return out
    mw = arm.matrix_world
    for b in arm.data.bones:
        if "skirt" not in b.name.lower():
            continue
        root = b
        while root.parent is not None and "skirt" in root.parent.name.lower():
            root = root.parent
        if root is not b:
            out[b.name] = (length - 1.0) * (
                np.array(mw @ b.head_local) - np.array(mw @ root.head_local)
            )
    return out


def skirt_displacement(obj, deltas):
    """Vertices follow their skirt bones' rest change by their original skin weights."""
    names, idx, wts = weight_backup(obj)
    table = np.zeros((len(names), 3))
    for j, name in enumerate(names):
        if name in deltas:
            table[j] = deltas[name]
    return np.einsum("nk,nkc->nc", wts, table[idx])


def recompute(context=None):
    scene = bpy.context.scene
    meshes = [
        o
        for o in shaped_meshes()
        if o.data.shape_keys and REGION_KEY in o.data.shape_keys.key_blocks
    ]
    if not meshes:
        return
    s = {key: getattr(scene, f"ap_{key}") for key in SLIDERS}
    frames = body_frames()
    deltas = skirt_deltas(skeleton(), s["skirt_length"])
    for obj in meshes:
        data = mesh_data(obj)
        P = data["base"]
        d = displacement(P, data, s, frames)
        d = keep_midline(P, smooth_field(d, data))
        fold = belly_fold(P, frames["belly"], s, frames["lm"]["k"])
        if fold.any():  # flesh only: belts and buckles in front keep their shape
            d += fold * smoothstep(0.5, 0.9, body_fraction(obj))[:, None]
        if deltas:
            d += skirt_displacement(obj, deltas)
        moved = P + d
        inv = data["inv"]
        local = moved @ inv[:3, :3].T + inv[:3, 3]
        obj.data.shape_keys.key_blocks[REGION_KEY].data.foreach_set("co", local.ravel())
        obj.data.update()


def _slider_update(self, context):
    recompute()


def ensure_keys(obj):
    if obj.data.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    keys = obj.data.shape_keys.key_blocks
    for name in (REGION_KEY, SCULPT_KEY):
        if name not in keys:
            obj.shape_key_add(name=name, from_mix=False).value = 1.0
    if ORIG_ATTR not in obj.data.attributes:
        attr = obj.data.attributes.new(ORIG_ATTR, "FLOAT_VECTOR", "POINT")
        co = np.empty(len(obj.data.vertices) * 3)
        keys["Basis"].data.foreach_get("co", co)
        attr.data.foreach_set("vector", co)


def _keep_update(self, context):
    self.hide_set(not self.ap_keep)


# =========================================================================== jiggle zones
def bone_name(zone, side):
    return f"AP_{ZONES[zone][0]}_{side}"


def zone_specs():
    """Spring point, direction and area (0..1 per vertex) of every zone side."""
    frames = body_frames()
    lm, k = frames["lm"], frames["lm"]["k"]
    scene = bpy.context.scene
    s = {key: getattr(scene, f"ap_{key}") for key in SLIDERS}
    specs = {}
    for side, sx in (("L", 1.0), ("R", -1.0)):
        b = frames[f"butt_{side}"]
        specs[("butt", side)] = {
            "pivot": lm["upleg"] * [sx, 1, 1],  # the leg swings about the hip joint
            "head": b.B + b.N * 0.06 * k,
            "dir": b.N,
            "mask": lambda P, b=b: footprint(P, b) * smoothstep(-0.01, 0.02, b.coords(P)[0]),
        }
        up, kn = lm["upleg"] * [sx, 1, 1], lm["knee"] * [sx, 1, 1]
        # Chibi bodies have short overall height but relatively thick legs, so height alone
        # can put the entire thigh surface outside the zone.  The upper-leg bone length is
        # a second scale reference that keeps those proportions inside the soft-tissue mask.
        thigh_radius = max(0.14 * k, 0.35 * np.linalg.norm(kn - up))
        specs[("thighs", side)] = {
            "pivot": up,
            # in front of the bone: the leg's stop then also throws the flesh up/down
            "head": up
            + (kn - up) * 0.4
            + np.array([0.0, -0.17 * k * scene.ap_phys_thighs_bounce, 0.0]),
            "dir": unit(np.array([sx * 0.5, 0.85, 0.0])),
            "mask": lambda P, up=up, kn=kn, radius=thigh_radius, sx=sx: thigh_mask(
                P, up, kn, radius, sx
            ),
        }
    belly = frames["belly"]
    bp = belly_params(s, k)
    specs[("belly", "C")] = {
        "pivot": lm["hips"],
        "head": belly.B + belly.N * 0.06 * k + belly.U * (bp["yc"] + 0.01 * k),
        "dir": belly.N,
        "mask": lambda P, m=belly: belly_mask(P, m, k, bp),
    }
    return specs


def _edit_bones(arm, fn):
    was_hidden = arm.hide_get()
    arm.hide_set(False)
    view_layer = bpy.context.view_layer
    prev_active = view_layer.objects.active
    view_layer.objects.active = arm
    prev_mode = bpy.context.object.mode if bpy.context.object else "OBJECT"
    if prev_mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        fn(arm.data.edit_bones)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
        view_layer.objects.active = prev_active
        arm.hide_set(was_hidden)


def zone_bones(arm, group):
    """Jiggle bones of a zone side: <group>_<carrier>, one per carrying body bone."""
    prefix = group + "_"
    return [b for b in arm.data.bones if b.name.startswith(prefix)]


def is_body_bone(name):
    return not name.startswith("AP_") and not any(k in name.lower() for k in NON_BODY)


CARRIER_MIN_SHARE = 0.04


def carriers_for(z_by_obj):
    """Body bones carrying a zone's flesh: each vertex's strongest body influence, kept
    when it carries at least 4% of the zone (vertices fall back to their next carrier)."""
    mass = {}
    for obj, z in z_by_obj:
        names, idx, wts = weight_backup(obj)
        body = np.array([is_body_bone(n) for n in names])
        w = np.where(body[idx], wts, 0.0)
        best = np.argmax(w, axis=1)
        for i in np.nonzero((z > 0) & (w.max(axis=1) > 0))[0]:
            name = names[idx[i, best[i]]]
            mass[name] = mass.get(name, 0.0) + float(z[i] * w[i, best[i]])
    total = sum(mass.values())
    return sorted(n for n, v in mass.items() if total and v >= CARRIER_MIN_SHARE * total)


def set_zone_bones(group, spec, carriers, reach=1.0):
    """Create or move the zone side's jiggle bones (children of their carriers) and delete
    bones no longer wanted. Each bone sits on the line from its carrier's joint through
    the zone's spring point from the joint the zone swings about (hip joint for legs and
    butt, hips for the belly), `reach` times as far out (a lever for impacts), a few mm
    apart so the game keeps them as separate points."""
    arm = skeleton()
    mw = arm.matrix_world
    inv = mw.inverted()
    wanted = {f"{group}_{c}": c for c in carriers}

    def edit(edit_bones):
        for eb in list(edit_bones):
            if eb.name == group or (eb.name.startswith(group + "_") and eb.name not in wanted):
                edit_bones.remove(eb)
        for j, (name, carrier) in enumerate(sorted(wanted.items())):
            parent = edit_bones.get(carrier)
            if parent is None:
                continue
            pivot = spec["pivot"]
            head = pivot + (spec["head"] - pivot) * reach + spec["dir"] * 0.004 * j
            eb = edit_bones.get(name) or edit_bones.new(name)
            eb.head = inv @ Vector(head)
            eb.tail = inv @ Vector(head + spec["dir"] * 0.05)
            eb.parent = parent
            eb.use_connect = False
            eb.use_deform = True

    _edit_bones(arm, edit)


def place_zone_bones(zone):
    """Move an active zone's jiggle bones after its Impact reach changed (weights stay)."""
    scene = bpy.context.scene
    arm = skeleton()
    if arm is None or not getattr(scene, f"ap_jz_{zone}"):
        return
    specs = zone_specs()
    reach = getattr(scene, f"ap_phys_{zone}_reach")
    for side in ZONES[zone][1]:
        group = bone_name(zone, side)
        carriers = [b.parent.name for b in zone_bones(arm, group) if b.parent]
        if carriers:
            set_zone_bones(group, specs[(zone, side)], carriers, reach)


def _reach_update(self, context):
    for zone in ZONES:
        place_zone_bones(zone)


def read_attr(obj, name):
    attr = obj.data.attributes.get(name)
    if attr is None:
        return None
    values = np.empty(len(obj.data.vertices), dtype=np.float32)
    attr.data.foreach_get("value", values)
    return values


W0_SLOTS = 4  # game meshes have at most 4 influences per vertex
W0_NAMES = "ap_w0_names"


def weight_backup(obj):
    """The original (game) skin weights: group names, (n x 4) group indices and weights.
    Stored on the mesh, so jiggle zones can be added and removed any number of times
    without changing them. Older sessions may already have lost weights where a zone had
    full amount (the zone took everything); those vertices take the weights of the
    nearest intact vertex."""
    data = mesh_data(obj)
    if "w0" in data:
        return data["w0"]
    n = len(obj.data.vertices)
    attrs = obj.data.attributes
    idx = np.zeros((n, W0_SLOTS), dtype=np.int32)
    wts = np.zeros((n, W0_SLOTS), dtype=np.float32)
    if W0_NAMES in obj and attrs.get("ap_w0_g0") is not None:
        names = json.loads(obj[W0_NAMES])
        for k in range(W0_SLOTS):
            col_i = np.empty(n, dtype=np.int32)
            col_w = np.empty(n, dtype=np.float32)
            attrs[f"ap_w0_g{k}"].data.foreach_get("value", col_i)
            attrs[f"ap_w0_w{k}"].data.foreach_get("value", col_w)
            idx[:, k], wts[:, k] = col_i, col_w
        data["w0"] = (names, idx, wts)
        return data["w0"]
    names = [g.name for g in obj.vertex_groups]
    ap = {g.index for g in obj.vertex_groups if g.name.startswith("AP_")}
    keep = np.ones(n)
    for attr in attrs:
        if attr.name.startswith("apjw_"):
            w = np.empty(n, dtype=np.float32)
            attr.data.foreach_get("value", w)
            keep *= 1.0 - w
    valid = np.zeros(n, dtype=bool)
    for v in obj.data.vertices:
        i = v.index
        if keep[i] < 1e-3:
            continue
        row = sorted(
            ((g.group, g.weight) for g in v.groups if g.group not in ap), key=lambda x: -x[1]
        )
        row = row[:W0_SLOTS]
        total = sum(w for _, w in row)
        if total <= 1e-6:
            continue
        for k, (g, w) in enumerate(row):
            idx[i, k], wts[i, k] = g, w / total
        valid[i] = True
    bad = np.nonzero(~valid)[0]
    if len(bad) and valid.any():
        source = repair_sources(obj, data, valid)
        idx[bad], wts[bad] = idx[source[bad]], wts[source[bad]]
        print(f"AP Mod Tools: repaired lost skin weights of {len(bad)} vertices in {obj.name}")
    obj[W0_NAMES] = json.dumps(names)
    for k in range(W0_SLOTS):
        for name, kind, col in (
            (f"ap_w0_g{k}", "INT", idx[:, k]),
            (f"ap_w0_w{k}", "FLOAT", wts[:, k]),
        ):
            if attrs.get(name) is not None:
                attrs.remove(attrs[name])
            attrs.new(name, kind, "POINT").data.foreach_set("value", col)
    data["w0"] = (names, idx, wts)
    return data["w0"]


def repair_sources(obj, data, valid):
    """For every vertex: the nearest vertex with intact weights, walking along the surface
    (mesh edges and seam twins), so a thigh vertex never borrows from the skirt above it.
    Vertices on islands without intact weights fall back to the nearest one in space."""
    n = len(obj.data.vertices)
    edges = np.empty(len(obj.data.edges) * 2, dtype=np.int64)
    obj.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    group = data["group"]  # vertices split at UV seams share a position group
    rep = np.full(data["ngroups"], -1, dtype=np.int64)
    rep[group[::-1]] = np.arange(n)[::-1]
    twins = np.stack([np.arange(n), rep[group]], axis=1)
    links = np.concatenate([edges, twins[twins[:, 0] != twins[:, 1]]])
    links = np.concatenate([links, links[:, ::-1]])
    links = links[np.argsort(links[:, 0], kind="stable")]
    starts = np.searchsorted(links[:, 0], np.arange(n + 1))
    source = np.where(valid, np.arange(n), -1)
    frontier = list(np.nonzero(valid)[0])
    while frontier:
        nxt = []
        for v in frontier:
            for u in links[starts[v] : starts[v + 1], 1]:
                if source[u] < 0:
                    source[u] = source[v]
                    nxt.append(u)
        frontier = nxt
    left = np.nonzero(source < 0)[0]
    if len(left):
        from mathutils.kdtree import KDTree

        good = np.nonzero(valid)[0]
        tree = KDTree(len(good))
        for j, i in enumerate(good):
            tree.insert(data["base"][i], j)
        tree.balance()
        for i in left:
            source[i] = good[tree.find(data["base"][i])[1]]
    return source


def split_info(obj):
    """Active zone sides of a mesh: [(share z per vertex, {carrier group: jiggle group})]."""
    arm = skeleton()
    groups = obj.vertex_groups
    out = []
    for name in [a.name for a in obj.data.attributes if a.name.startswith("apjw_")]:
        pairs = {}
        for b in zone_bones(arm, name[5:]):
            carrier = groups.get(b.parent.name) if b.parent else None
            if carrier is None:
                continue
            jiggle = groups.get(b.name) or groups.new(name=b.name)
            pairs[carrier.index] = jiggle.index
        if pairs:
            out.append((read_attr(obj, name), pairs))
    return out


def rebuild_weights(obj, verts):
    """Skin weights of `verts`: the original weights, except that each active zone moves
    z of the vertex's strongest carrier's weight onto that carrier's jiggle bone (the same
    rule the mod builder uses in the game)."""
    names, idx, wts = weight_backup(obj)
    groups = obj.vertex_groups
    current = [groups.get(name) for name in names]
    splits = split_info(obj)
    jiggle_groups = {j for _, pairs in splits for j in pairs.values()}
    ap = {g.index for g in groups if g.name.startswith("AP_")}
    for i in verts:
        i = int(i)
        orig = {}
        for k in range(W0_SLOTS):
            g = current[idx[i, k]] if wts[i, k] > 0 else None
            if g is not None:
                orig[g.index] = orig.get(g.index, 0.0) + float(wts[i, k])
        takes, load = [], {}
        for z, pairs in splits:
            zi = float(z[i])
            cands = [g for g in orig if g in pairs]
            if zi <= 0 or not cands:
                continue
            c = max(cands, key=orig.get)
            takes.append((c, pairs[c], zi))
            load[c] = load.get(c, 0.0) + zi
        final = dict(orig)
        for c, j, zi in takes:
            moved = orig[c] * zi / max(load[c], 1.0)
            final[c] -= moved
            final[j] = final.get(j, 0.0) + moved
        member = set()
        for g in obj.data.vertices[i].groups:
            member.add(g.group)
            if g.group in jiggle_groups or g.group not in ap:
                g.weight = max(final.get(g.group, 0.0), 0.0)
        for gi, w in final.items():
            if gi not in member and w > 0:
                groups[gi].add([i], w, "REPLACE")


def drop_zone_groups(obj, group, keep=()):
    """Remove a zone side's vertex groups (old single-bone ones too) except `keep`."""
    for g in list(obj.vertex_groups):
        if g.name == group or (g.name.startswith(group + "_") and g.name not in keep):
            obj.vertex_groups.remove(g)


def legacy_zones():
    """Zones made by add-on 0.3/0.4 (one bone named like the zone side)."""
    arm = skeleton()
    return [
        zone
        for zone, (_, sides, _) in ZONES.items()
        if arm and any(bone_name(zone, s) in arm.data.bones for s in sides)
    ]


NON_BODY = ("cloth", "skirt", "hair", "tail", "ear", "weapon", "sleeve", "ribbon", "cape", "furry")


def body_fraction(obj):
    """Share of each vertex's original skinning that comes from body bones. Cloth, hair and
    tail bones already have their own physics in the game, so jiggle zones leave them."""
    data = mesh_data(obj)
    if "body_frac" in data:
        return data["body_frac"]
    names, idx, wts = weight_backup(obj)
    is_body = np.array(
        [not any(k in n.lower() for k in NON_BODY) and not n.startswith("AP_") for n in names]
    )
    body = (wts * is_body[idx]).sum(axis=1)
    total = wts.sum(axis=1)
    data["body_frac"] = np.where(total > 0, body / np.maximum(total, 1e-9), 0.0)
    return data["body_frac"]


def apply_zone(zone):
    """(Re)build a zone: share per vertex (amount x area), carriers, jiggle bones, weights."""
    scene = bpy.context.scene
    amount = getattr(scene, f"ap_ja_{zone}")
    specs = zone_specs()
    meshes = shaped_meshes()
    for obj in meshes:
        weight_backup(obj)  # before anything changes
    count = 0
    for side in ZONES[zone][1]:
        group = bone_name(zone, side)
        spec = specs[(zone, side)]
        z_by_obj = []
        for obj in meshes:  # the outfit mesh holds the body; hair and head never jiggle
            mask = spec["mask"](mesh_data(obj)["base"])
            z = amount * mask
            if "_cloth_" not in obj.get("ap_part", ""):
                mask = np.zeros_like(mask)
                z = np.zeros_like(z)
            # Intensity controls only how much weight moves to the jiggle bone.  Applying
            # the footprint cutoff after intensity made low settings progressively lose
            # vertices and, on smaller bodies, every viable carrier bone.
            z_by_obj.append((obj, np.where(mask > 0.005, z, 0.0).astype(np.float32)))
        carriers = carriers_for(z_by_obj)
        wanted = {f"{group}_{c}" for c in carriers}
        touched = []
        for obj, z in z_by_obj:
            old = read_attr(obj, f"apjw_{group}")
            affected = z > 0 if old is None else (z > 0) | (old > 0)
            if old is not None:
                obj.data.attributes.remove(obj.data.attributes[f"apjw_{group}"])
            drop_zone_groups(obj, group, keep=wanted)
            obj.data.attributes.new(f"apjw_{group}", "FLOAT", "POINT").data.foreach_set("value", z)
            touched.append((obj, np.nonzero(affected)[0]))
            count += int((z > 0).sum())
        set_zone_bones(group, spec, carriers, getattr(scene, f"ap_phys_{zone}_reach"))
        for obj, verts in touched:
            rebuild_weights(obj, verts)
    return count


def remove_zone(zone):
    meshes = shaped_meshes()
    for obj in meshes:
        weight_backup(obj)
    for side in ZONES[zone][1]:
        group = bone_name(zone, side)
        for obj in meshes:
            old = read_attr(obj, f"apjw_{group}")
            if old is not None:
                obj.data.attributes.remove(obj.data.attributes[f"apjw_{group}"])
            drop_zone_groups(obj, group)
            if old is not None:
                rebuild_weights(obj, np.nonzero(old > 0)[0])
        set_zone_bones(group, None, [])


def migrate_zones():
    """Rebuild zones made by older versions of the add-on with anchored jiggle bones."""
    scene = bpy.context.scene
    for zone in legacy_zones():
        if getattr(scene, f"ap_jz_{zone}"):
            apply_zone(zone)
        else:
            remove_zone(zone)


def _amount_update(self, context):
    for zone in ZONES:
        if getattr(self, f"ap_jz_{zone}"):
            apply_zone(zone)


SKIRT_MASK = "AP_view_skirt"
SKIRT_MODIFIER = "AP hide skirt"


def removable_bone(name, keyword):
    low = name.lower()
    return keyword in low and not (keyword == "tail" and "hair" in low)  # not ponytails


def _hide_skirt_update(self, context):
    """Hide skirt/tail in Blender (a Mask modifier). "Hide skirt" is for viewing only;
    "Remove ... in game" also removes them in the game (the same vertices: 30% or more on
    skirt/tail bones)."""
    hidden = [
        k
        for k, on in (
            ("skirt", self.ap_hide_skirt or self.ap_remove_skirt),
            ("tail", self.ap_remove_tail),
        )
        if on
    ]
    for obj in shaped_meshes():
        modifier = obj.modifiers.get(SKIRT_MODIFIER)
        group = obj.vertex_groups.get(SKIRT_MASK)
        if group is not None:
            obj.vertex_groups.remove(group)
        if hidden:
            names, idx, wts = weight_backup(obj)
            hit = np.array([any(removable_bone(n, k) for k in hidden) for n in names])
            share = (wts * hit[idx]).sum(axis=1)
            group = obj.vertex_groups.new(name=SKIRT_MASK)
            group.add([int(i) for i in np.nonzero(share >= 0.3)[0]], 1.0, "REPLACE")
            if modifier is None:
                modifier = obj.modifiers.new(SKIRT_MODIFIER, "MASK")
                modifier.invert_vertex_group = True
            modifier.vertex_group = SKIRT_MASK
        if modifier is not None:
            modifier.show_viewport = modifier.show_render = bool(hidden)


# =========================================================================== motion preview
def physics_params(scene, part):
    return {key: getattr(scene, f"ap_phys_{part}_{key}") for key in PHYSICS}


def game_physics(scene, part, keys=None):
    """mod.json settings of a part (Blender-only settings such as reach left out)."""
    return {
        PHYSICS[k][3]: getattr(scene, f"ap_phys_{part}_{k}")
        for k in (keys or PHYSICS)
        if PHYSICS[k][3]
    }


def spring_feel(spring, damping):
    """What the spring settings look like: shakes per second and time to settle."""
    keep = 1.0 - min(damping, 0.999)
    if keep >= 0.999999:
        settle = "never settles"
    else:
        seconds = math.log(0.1) / (GAME_STEPS * math.log(math.sqrt(keep)))
        settle = f"settles in {seconds:.2f} s"
    c = (2.0 - damping - spring) / (2.0 * math.sqrt(keep))
    if c >= 1.0:
        return f"no bounce (one soft sway), {settle}"
    return f"about {math.acos(c) * GAME_STEPS / (2 * math.pi):.0f} shakes per second, {settle}"


GAME_STEPS = 90.0  # MagicaCloth2 simulation steps per second (the game's setting)


def simulate(base, fps, p, axis=None):
    """The game's BoneSpring steps for one jiggle point following `base` (F x 3, metres,
    sampled at `fps`), always at the game's 90 steps per second, so slow motion shows the
    same movement. Per step: speed *= 1 - damping; (1 - sway) of the body's own movement
    moves the point rigidly; it is pulled back by `spring`; it stays within `travel` of
    rest, and within travel * limit along `axis` (F x 3, the zone's limited direction).
    Returns the offsets the game shows at each frame: `strength` of the simulated ones."""
    frames = len(base)
    steps = int(math.ceil((frames - 1) / fps * GAME_STEPS)) + 1
    ft = np.minimum(np.arange(steps) * fps / GAME_STEPS, frames - 1)
    f0 = np.floor(ft).astype(int)
    f1 = np.minimum(f0 + 1, frames - 1)
    a = (ft - f0)[:, None]
    b_steps = base[f0] * (1 - a) + base[f1] * a
    along_max = p["travel"] * p.get("limit", 1.0)
    ax = None
    if axis is not None and along_max < p["travel"]:
        ax = axis[f0] * (1 - a) + axis[f1] * a
        ax /= np.linalg.norm(ax, axis=1, keepdims=True)
    pull, keep, carry = p["spring"], 1 - min(p["damping"], 0.999), 1 - p["sway"]
    grav = np.array([0.0, 0.0, -p["gravity"]]) / GAME_STEPS**2
    travel = p["travel"]
    pos = b_steps[0].copy()
    prev = pos.copy()
    last = pos.copy()
    sim = np.zeros_like(b_steps)
    for k in range(steps):
        b = b_steps[k]
        move = (b - last) * carry
        last = b
        pos += move
        prev += move
        vel = (pos - prev) * keep
        prev = pos.copy()
        pos = pos + vel + grav
        pos += (b - pos) * pull
        off = pos - b
        if ax is not None:
            along = float(off @ ax[k])
            if abs(along) > along_max:
                off = off - ax[k] * (along - math.copysign(along_max, along))
        dist = np.linalg.norm(off)
        if dist > travel:
            off = off / dist * travel
        pos = b + off
        sim[k] = off
    st = np.arange(frames) / fps * GAME_STEPS
    k0 = np.minimum(np.floor(st).astype(int), steps - 1)
    k1 = np.minimum(k0 + 1, steps - 1)
    w = (st - k0)[:, None]
    return (sim[k0] * (1 - w) + sim[k1] * w) * p["strength"]


def rest_matrices(arm):
    return {b.name: np.array(b.matrix_local) for b in arm.data.bones}


def _rotation_between(source, target):
    """Smallest 3x3 rotation taking one direction to another."""
    a, b = unit(np.asarray(source, dtype=float)), unit(np.asarray(target, dtype=float))
    v = np.cross(a, b)
    c = float(np.clip(a @ b, -1.0, 1.0))
    s = np.linalg.norm(v)
    if s < 1e-8:
        if c > 0:
            return np.eye(3)
        helper = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
        v = unit(np.cross(a, helper))
        return -np.eye(3) + 2.0 * np.outer(v, v)
    k = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3) + k + k @ k * ((1.0 - c) / (s * s))


def normalize_initial_orientation(world, rest, index):
    """Repair clips whose first whole-body pose is exported on a different up axis.

    Some body-01 clips begin nearly horizontal even though their skeleton rest pose is
    upright. A single world correction around the moving hips preserves every local bone
    animation while bringing that clip back to the target skeleton's rest orientation.
    """
    hips, head = index.get("Hips"), index.get("Head")
    if hips is None or head is None:
        return world
    rest_axis = rest[head, :3, 3] - rest[hips, :3, 3]
    first_axis = world[0, head, :3, 3] - world[0, hips, :3, 3]
    if unit(rest_axis) @ unit(first_axis) >= 0.5:  # normal animation lean: leave it intact
        return world
    turn = _rotation_between(first_axis, rest_axis)
    fixed = world.copy()
    pivots = fixed[:, hips, :3, 3].copy()
    fixed[:, :, :3, 3] = (
        np.einsum("ij,fbj->fbi", turn, fixed[:, :, :3, 3] - pivots[:, None, :])
        + pivots[:, None, :]
    )
    fixed[:, :, :3, :3] = np.einsum("ij,fbjk->fbik", turn, fixed[:, :, :3, :3])
    return fixed


def normalize_target_orientation(poses, rest):
    """Last-resort global alignment after retargeting, in the target skeleton's basis."""
    if "Hips" not in poses or "Head" not in poses:
        return poses
    rest_axis = rest["Head"][:3, 3] - rest["Hips"][:3, 3]
    first_axis = poses["Head"][0, :3, 3] - poses["Hips"][0, :3, 3]
    if unit(rest_axis) @ unit(first_axis) >= 0.5:
        return poses
    turn = _rotation_between(first_axis, rest_axis)
    pivots = poses["Hips"][:, :3, 3].copy()
    for name, mats in list(poses.items()):
        fixed = mats.copy()
        fixed[:, :3, 3] = (
            np.einsum("ij,fj->fi", turn, fixed[:, :3, 3] - pivots) + pivots
        )
        fixed[:, :3, :3] = np.einsum("ij,fjk->fik", turn, fixed[:, :3, :3])
        poses[name] = fixed
    return poses


def motion_poses(arm, motion, loops):
    """Retarget source local animation deltas onto this armature's rest pose.

    Applying source world-space deltas directly assumes every body has the same rest-axis
    basis. Body 01 disproves that assumption. Local deltas preserve each target body's
    own hips/spine orientation and recursively rebuild a coherent world pose.
    """
    rest = rest_matrices(arm)
    names = [str(n) for n in motion["names"]]
    index = {n: i for i, n in enumerate(names)}
    source_world = np.einsum(
        "ij,fbjk,kl->fbil",
        C,
        np.tile(motion["world"], (loops, 1, 1, 1)),
        C_INV,
    )
    source_rest = np.einsum("ij,bjk,kl->bil", C, motion["rest_world"], C_INV)
    source_world = normalize_initial_orientation(source_world, source_rest, index)
    frames = len(source_world)
    poses = {}
    order = []

    def visit(bone):
        order.append(bone)
        for child in bone.children:
            visit(child)

    for bone in arm.data.bones:
        if bone.parent is None:
            visit(bone)
    for bone in order:
        i = index.get(bone.name)
        if i is not None:
            parent_name = bone.parent.name if bone.parent else ""
            pi = index.get(parent_name)
            if pi is None:
                source_rest_local = source_rest[i]
                source_anim_local = source_world[:, i]
                target_rest_local = rest[bone.name]
                target_parent_pose = None
            else:
                source_rest_local = np.linalg.inv(source_rest[pi]) @ source_rest[i]
                source_anim_local = np.linalg.inv(source_world[:, pi]) @ source_world[:, i]
                target_rest_local = np.linalg.inv(rest[parent_name]) @ rest[bone.name]
                target_parent_pose = poses[parent_name]
            delta = np.linalg.inv(source_rest_local) @ source_anim_local
            target_local = target_rest_local @ delta
            poses[bone.name] = (
                target_local if target_parent_pose is None else target_parent_pose @ target_local
            )
        elif bone.parent is not None and bone.parent.name in poses:
            rel = np.linalg.inv(rest[bone.parent.name]) @ rest[bone.name]
            poses[bone.name] = poses[bone.parent.name] @ rel
        else:
            poses[bone.name] = np.tile(rest[bone.name], (frames, 1, 1))
    return normalize_target_orientation(poses, rest), frames, order


def validate_poses(poses, rest):
    """Reject a broken retarget instead of writing a sideways/detached preview action."""
    if not poses or any(not np.isfinite(mats).all() for mats in poses.values()):
        raise ValueError("Motion contains invalid transforms")
    if "Hips" not in poses or "Head" not in poses:
        return
    rest_axis = rest["Head"][:3, 3] - rest["Hips"][:3, 3]
    rest_height = np.linalg.norm(rest_axis)
    if rest_height < 1e-5:
        return
    axis = poses["Head"][:, :3, 3] - poses["Hips"][:, :3, 3]
    distance = np.linalg.norm(axis, axis=1)
    upright = axis @ unit(rest_axis) / np.maximum(distance, 1e-9)
    if distance.min() < 0.55 * rest_height or distance.max() > 1.55 * rest_height:
        raise ValueError("Motion separates the head from the body")
    # A jump/evade may intentionally turn later; the first frame is the retarget sanity
    # check that catches the body-01 sideways-at-open failure.
    if upright[0] < 0.2:
        raise ValueError("Motion retarget starts away from this body's rest orientation")


TEST_MOTIONS = {
    "BOUNCE": ("Test: gentle bounce", "Soft up-down bob, like walking in place"),
    "SWAY": ("Test: hip sway", "Hips sway side to side (good for thighs and butt)"),
    "LAND": ("Test: jump down and land", "Short fall, landing, then standing still to settle"),
    "STOP": ("Test: run and stop", "Runs forward and stops suddenly"),
    "HOP": ("Test: hop", "Fast hops with hard landings"),
    "SHAKE": ("Test: twist", "Quick left-right twist"),
}


def test_motion(arm, kind, fps):
    """Procedural whole-body test motions (armature space, Z up, front -Y)."""
    rest = rest_matrices(arm)
    seconds = 4.0
    frames = int(fps * seconds)
    t = np.arange(frames) / fps
    offsets = np.tile(np.eye(4), (frames, 1, 1))
    hips = rest.get("Hips", np.eye(4))[:3, 3]

    def about(axis, ang):  # rotation about the hips, per frame
        c, s = np.cos(ang), np.sin(ang)
        rot = np.tile(np.eye(4), (frames, 1, 1))
        i, j = {"z": (0, 1), "y": (2, 0)}[axis]
        rot[:, i, i], rot[:, i, j], rot[:, j, i], rot[:, j, j] = c, -s, s, c
        pivot, back = np.eye(4), np.eye(4)
        pivot[:3, 3], back[:3, 3] = hips, -hips
        return pivot @ rot @ back

    if kind == "HOP":
        offsets[:, 2, 3] = 0.09 * np.abs(np.sin(np.pi * 1.6 * t))
    elif kind == "SHAKE":
        offsets = about("z", np.radians(14) * np.sin(2 * np.pi * 1.3 * t))
        offsets[:, 2, 3] += 0.03 * np.abs(np.sin(2 * np.pi * 2.6 * t))
    elif kind == "BOUNCE":
        offsets[:, 2, 3] = 0.03 * (1 - np.cos(2 * np.pi * 1.5 * t)) / 2
    elif kind == "SWAY":
        offsets = about("y", np.radians(4) * np.sin(2 * np.pi * 0.9 * t))
        offsets[:, 0, 3] += 0.045 * np.sin(2 * np.pi * 0.9 * t)
    elif kind == "LAND":
        g, h = 9.81, 0.35
        t_land = math.sqrt(2 * h / g)
        z = np.where(t < t_land, h - 0.5 * g * t**2, 0.0)
        after = np.clip(t - t_land, 0, None)
        z -= 0.06 * np.sin(np.pi * np.clip(after / 0.35, 0, 1)) * (t >= t_land)  # knees give
        offsets[:, 2, 3] = z
    elif kind == "STOP":
        v, t_stop, brake = 2.5, 1.4, 0.12
        ramp = np.clip(t / 0.5, 0, 1)
        speed = v * ramp * ramp * (3 - 2 * ramp) * np.clip((t_stop + brake - t) / brake, 0, 1)
        offsets[:, 1, 3] = -np.cumsum(speed) / fps  # forward is -Y
    poses = {name: offsets @ m for name, m in rest.items()}
    order = []

    def visit(bone):
        order.append(bone)
        for child in bone.children:
            visit(child)

    for bone in arm.data.bones:
        if bone.parent is None:
            visit(bone)
    return poses, frames, order


def jiggle_bones(arm, scene):
    """(bone, physics part) for the chest and every active zone's jiggle bones."""
    out = [(n, "chest") for n in ("LeftInnerBreast", "RightInnerBreast") if n in arm.data.bones]
    for zone, (_, sides, _) in ZONES.items():
        if getattr(scene, f"ap_jz_{zone}"):
            for s in sides:
                out += [(b.name, zone) for b in zone_bones(arm, bone_name(zone, s))]
    return out


def _quats(rot):
    """(F x 3 x 3) rotation matrices -> (F x 4) unit quaternions (w, x, y, z), sign-continuous.
    Shepperd's method: robust for any angle (bones pointing down are ~180 degrees turned)."""
    m = rot
    tr = m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2]
    q = np.empty((len(m), 4))
    cases = (
        tr > 0,
        (m[:, 0, 0] >= m[:, 1, 1]) & (m[:, 0, 0] >= m[:, 2, 2]),
        m[:, 1, 1] >= m[:, 2, 2],
    )
    done = np.zeros(len(m), dtype=bool)
    for c, pick in enumerate(cases + (np.ones(len(m), dtype=bool),)):
        sel = pick & ~done
        done |= sel
        if not sel.any():
            continue
        r = m[sel]
        if c == 0:
            s = np.sqrt(1 + tr[sel]) * 2
            vals = (
                0.25 * s,
                (r[:, 2, 1] - r[:, 1, 2]) / s,
                (r[:, 0, 2] - r[:, 2, 0]) / s,
                (r[:, 1, 0] - r[:, 0, 1]) / s,
            )
        elif c == 1:
            s = np.sqrt(np.maximum(1 + r[:, 0, 0] - r[:, 1, 1] - r[:, 2, 2], 1e-12)) * 2
            vals = (
                (r[:, 2, 1] - r[:, 1, 2]) / s,
                0.25 * s,
                (r[:, 0, 1] + r[:, 1, 0]) / s,
                (r[:, 0, 2] + r[:, 2, 0]) / s,
            )
        elif c == 2:
            s = np.sqrt(np.maximum(1 + r[:, 1, 1] - r[:, 0, 0] - r[:, 2, 2], 1e-12)) * 2
            vals = (
                (r[:, 0, 2] - r[:, 2, 0]) / s,
                (r[:, 0, 1] + r[:, 1, 0]) / s,
                0.25 * s,
                (r[:, 1, 2] + r[:, 2, 1]) / s,
            )
        else:
            s = np.sqrt(np.maximum(1 + r[:, 2, 2] - r[:, 0, 0] - r[:, 1, 1], 1e-12)) * 2
            vals = (
                (r[:, 1, 0] - r[:, 0, 1]) / s,
                (r[:, 0, 2] + r[:, 2, 0]) / s,
                (r[:, 1, 2] + r[:, 2, 1]) / s,
                0.25 * s,
            )
        q[sel] = np.stack(vals, axis=1)
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    for f in range(1, len(q)):
        if q[f] @ q[f - 1] < 0:
            q[f] = -q[f]
    return q


def _rotations(q):
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    return np.stack(
        [
            np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], 1),
            np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], 1),
            np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], 1),
        ],
        axis=1,
    )


def resample(mats, times):
    """Pose matrices (F x 4 x 4) at fractional frame positions (rotation by normalised
    quaternion blend, translation and scale linearly)."""
    f0 = np.floor(times).astype(int)
    f1 = np.minimum(f0 + 1, len(mats) - 1)
    a = (times - f0)[:, None]
    scale = np.linalg.norm(mats[:, :3, :3], axis=1)  # column lengths
    q = _quats(mats[:, :3, :3] / scale[:, None, :])
    qi = q[f0] * (1 - a) + q[f1] * a
    qi /= np.linalg.norm(qi, axis=1, keepdims=True)
    out = np.tile(np.eye(4), (len(times), 1, 1))
    out[:, :3, :3] = _rotations(qi) * (scale[f0] * (1 - a) + scale[f1] * a)[:, None, :]
    out[:, :3, 3] = mats[f0, :3, 3] * (1 - a) + mats[f1, :3, 3] * a
    return out


def bake_preview(arm, scene, motion_key):
    fps = 30.0
    if motion_key in TEST_MOTIONS:
        poses, frames, order = test_motion(arm, motion_key, fps)
    else:
        motion = _motions[motion_key]
        fps = float(motion["fps"])
        world = motion["world"]
        if np.abs(world[0, :, :3, 3] - world[-1, :, :3, 3]).max() < 0.03:  # a loop
            loops = max(1, int(math.ceil(4.0 * fps / len(world))))
        else:  # a one-off action: play once, then hold the last pose so the jiggle settles
            hold = np.repeat(world[-1:], int(1.5 * fps), axis=0)
            motion = dict(motion, world=np.concatenate([world, hold]))
            loops = 1
        poses, frames, order = motion_poses(arm, motion, loops)
    validate_poses(poses, rest_matrices(arm))
    speed = scene.ap_preview_speed
    if speed < 0.999:  # slow motion: same physics, sampled finer, played at the same fps
        out_frames = int(round((frames - 1) / speed)) + 1
        times = np.minimum(np.arange(out_frames) * speed, frames - 1)
        poses = {name: resample(m, times) for name, m in poses.items()}
        frames = out_frames
    sim_fps = fps / speed if speed < 0.999 else fps
    rest = rest_matrices(arm)
    animated = dict(poses)  # poses before jiggle: children stay relative to these
    for name, part in jiggle_bones(arm, scene):
        params = physics_params(scene, part)
        if part == "chest":
            params["limit"] = 1.0
        axis = None
        parent = arm.data.bones[name].parent
        if parent is not None and parent.name in animated and params["limit"] < 1.0:
            turn = animated[parent.name][:, :3, :3] @ np.linalg.inv(rest[parent.name][:3, :3])
            axis = turn @ np.array(LIMIT_AXES[getattr(scene, f"ap_phys_{part}_axis")][0])
            axis /= np.linalg.norm(axis, axis=1, keepdims=True)
        offsets = simulate(poses[name][:, :3, 3], sim_fps, params, axis)
        poses[name] = poses[name].copy()
        poses[name][:, :3, 3] += offsets
    basis = {}
    for bone in order:
        pose = poses[bone.name]
        if bone.parent is None:
            basis[bone.name] = np.linalg.inv(rest[bone.name]) @ pose
        else:
            rel = np.linalg.inv(rest[bone.name]) @ rest[bone.parent.name]
            basis[bone.name] = rel @ np.linalg.inv(animated[bone.parent.name]) @ pose
    write_action(arm, "AP_preview", basis, frames)
    scene.render.fps = int(round(fps))
    scene.frame_start, scene.frame_end = 1, frames
    scene.frame_set(1)
    return frames


def _channelbag(action, arm):
    if hasattr(action, "layers"):  # Blender 4.4+ layered actions
        slot = action.slots.new(id_type="OBJECT", name=arm.name)
        layer = action.layers.new("Layer")
        strip = layer.strips.new(type="KEYFRAME")
        return strip.channelbag(slot, ensure=True), slot
    return action, None


def write_action(arm, name, basis, frames):
    old = bpy.data.actions.get(name)
    if old:
        bpy.data.actions.remove(old)
    action = bpy.data.actions.new(name)
    bag, slot = _channelbag(action, arm)
    xs = np.arange(1, frames + 1, dtype=np.float64)
    for bone_name_, mats in basis.items():
        pb = arm.pose.bones.get(bone_name_)
        if pb is None:
            continue
        pb.rotation_mode = "QUATERNION"
        locs, quats, scales = [], [], []
        prev = None
        for m in mats:
            loc, rot, sca = Matrix(m.tolist()).decompose()
            q = np.array([rot.w, rot.x, rot.y, rot.z])
            if prev is not None and q.dot(prev) < 0:
                q = -q
            prev = q
            locs.append(loc)
            quats.append(q)
            scales.append(sca)
        channels = (
            ("location", np.array(locs)),
            ("rotation_quaternion", np.array(quats)),
            ("scale", np.array(scales)),
        )
        for prop, values in channels:
            path = f'pose.bones["{bone_name_}"].{prop}'
            for i in range(values.shape[1]):
                fc = bag.fcurves.new(path, index=i)
                fc.keyframe_points.add(frames)
                co = np.empty(frames * 2)
                co[0::2], co[1::2] = xs, values[:, i]
                fc.keyframe_points.foreach_set("co", co)
                fc.keyframe_points.foreach_set("interpolation", [1] * frames)  # LINEAR
                fc.update()
    arm.animation_data_create()
    arm.animation_data.action = action
    if slot is not None:
        arm.animation_data.action_slot = slot


def stop_preview(arm):
    if arm is None:
        return
    if arm.animation_data and arm.animation_data.action:
        if arm.animation_data.action.name != "AP_preview":
            return
        arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    action = bpy.data.actions.get("AP_preview")
    if action:
        bpy.data.actions.remove(action)


def load_motions(directory):
    _motions.clear()
    _motion_items.clear()
    for path in sorted(glob.glob(os.path.join(directory, "**", "*.npz"), recursive=True)):
        data = np.load(path)
        if "world" not in data:
            continue
        key = os.path.splitext(os.path.basename(path))[0]
        _motions[key] = {k: data[k] for k in ("names", "rest_world", "world", "fps")}
    return len(_motions)


GAME_FIRST = ("Walk", "SlowWalk_Loop", "Run", "FastRun", "RunStart", "Idle", "Jump")


def autoload_motions(reload=False):
    """Load the game motions from the panel's motion folder (exported with `apmod motions`)."""
    scene = bpy.context.scene
    if scene is None or not bpy.data.filepath or (_motions and not reload):
        return len(_motions)
    folder = bpy.path.abspath(scene.ap_motion_dir)
    if not os.path.isdir(folder):
        _motions.clear()
        return 0
    return load_motions(folder)


@bpy.app.handlers.persistent
def _on_file_loaded(_dummy=None):
    global _capabilities
    _cache.clear()
    _capabilities = None
    stop_preview(skeleton())
    autoload_motions(reload=True)


def _autoload_soon():
    autoload_motions()
    return None  # once


def _motion_enum(self, context):
    _motion_items.clear()
    ranked = sorted(_motions, key=lambda k: (GAME_FIRST.index(k) if k in GAME_FIRST else 99, k))
    for key in ranked:
        _motion_items.append((key, f"Game: {key}", f"The game's own {key} animation"))
    for key, (label, desc) in TEST_MOTIONS.items():
        _motion_items.append((key, label, desc))
    return _motion_items


# =========================================================================== export
def to_game(points):
    """Blender world (Z up, front -Y) -> game mesh space (Unity: Y up, left-handed)."""
    points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    return np.stack([-points[:, 0], points[:, 2], -points[:, 1]], axis=1).astype(np.float32)


def remember_meshes(scene):
    """Every game mesh this scene has had (so a deleted one can still be removed)."""
    known = {(e["part"], e["mesh"]): e for e in json.loads(scene.get(MESH_REGISTRY, "[]"))}
    for obj in game_meshes():
        known[(obj["ap_part"], obj["ap_mesh_name"])] = {
            "part": obj["ap_part"],
            "mesh": obj["ap_mesh_name"],
            "mesh_cab": obj.get("ap_mesh_cab"),
            "mesh_path_id": str(obj.get("ap_mesh_path_id")),
            "vertex_count": int(obj.get("ap_vertex_count", 0)),
        }
    scene[MESH_REGISTRY] = json.dumps(list(known.values()))
    return list(known.values())


def export_mod(name, out_root):
    scene = bpy.context.scene
    arm = skeleton()
    migrate_zones()
    masks = [
        m
        for o in game_meshes()
        for m in o.modifiers
        if m.name == SKIRT_MODIFIER and m.show_viewport
    ]
    for m in masks:  # hidden skirt: export the real vertices
        m.show_viewport = False
    old_pose = arm.data.pose_position
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    final = os.path.join(out_root, name)
    out = final + ".saving"  # written here first; the old edit stays whole until the end
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    edits, parts = [], set()
    known = remember_meshes(scene)
    present = {(o["ap_part"], o["ap_mesh_name"]) for o in game_meshes()}
    for entry in known:  # game meshes deleted in Blender: remove them in the game too
        if (entry["part"], entry["mesh"]) not in present:
            parts.add(entry["part"])
            edits.append({**entry, "action": "remove"})
    zone_groups = [
        (zone, side, bone_name(zone, side))
        for zone, (_, sides, _) in ZONES.items()
        if getattr(scene, f"ap_jz_{zone}")
        for side in sides
        if zone_bones(arm, bone_name(zone, side))
    ]
    try:
        for obj in game_meshes():
            parts.add(obj["ap_part"])
            entry = {
                "part": obj["ap_part"],
                "mesh": obj["ap_mesh_name"],
                "mesh_cab": obj.get("ap_mesh_cab"),
                "mesh_path_id": str(obj.get("ap_mesh_path_id")),
                "vertex_count": int(obj.get("ap_vertex_count", 0)),
            }
            if not obj.ap_keep:
                edits.append({**entry, "action": "remove"})
                continue
            if ORIG_ATTR not in obj.data.attributes:
                continue
            m = np.array(obj.matrix_world)
            orig = np.empty(len(obj.data.vertices) * 3)
            obj.data.attributes[ORIG_ATTR].data.foreach_get("vector", orig)
            orig = orig.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
            evaluated = obj.evaluated_get(depsgraph)
            new = np.empty(len(evaluated.data.vertices) * 3)
            evaluated.data.vertices.foreach_get("co", new)
            new = new.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
            changed = np.linalg.norm(new - orig, axis=1) > 1e-6
            if changed.any():
                fname = f"{obj['ap_mesh_name']}.npz"
                np.savez_compressed(
                    os.path.join(out, fname), orig=to_game(orig[changed]), new=to_game(new[changed])
                )
                edits.append(
                    {**entry, "action": "shape", "file": fname, "changed": int(changed.sum())}
                )
            columns, names = [], []
            for _, _, group in zone_groups:
                z = read_attr(obj, f"apjw_{group}")
                if z is not None:
                    columns.append(z)
                    names.append(group)
            weights = np.stack(columns, axis=1) if columns else np.zeros((0, 0))
            used = weights.max(axis=1) > 0 if columns else np.zeros(0, dtype=bool)
            if used.any():
                fname = f"{obj['ap_mesh_name']}_jiggle.npz"
                np.savez_compressed(
                    os.path.join(out, fname),
                    orig=to_game(orig[used]),
                    weights=weights[used],
                    groups=np.array(names),
                )
                edits.append({**entry, "action": "skin", "file": fname, "changed": int(used.sum())})
    finally:
        arm.data.pose_position = old_pose
        for m in masks:
            m.show_viewport = True
    jiggle = []
    for zone, side, group in zone_groups:
        for bone in zone_bones(arm, group):
            head = arm.matrix_world @ bone.head_local
            jiggle.append(
                {
                    "zone": zone,
                    "side": side,
                    "group": group,
                    "bone": bone.name,
                    "parent": bone.parent.name,
                    "head": to_game(np.array(head))[0].tolist(),
                    "amount": getattr(scene, f"ap_ja_{zone}"),
                }
            )
    capabilities = model_capabilities()
    physics = {}
    chest = {k: getattr(scene, f"ap_phys_chest_{k}") for k in CHEST_KEYS}
    if capabilities["native_chest"] and any(
        abs(v - GAME_CHEST[k]) > 1e-6 for k, v in chest.items()
    ):
        physics["chest"] = game_physics(scene, "chest", CHEST_KEYS)
    for zone in ZONES:
        if any(z == zone for z, _, _ in zone_groups):
            physics[zone] = game_physics(scene, zone)
            physics[zone]["limitAxis"] = getattr(scene, f"ap_phys_{zone}_axis").lower()
    manifest = {
        "format": 4,
        "name": name,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "source_blend": bpy.data.filepath,
        "parts": sorted(parts),
        # meshes still in the scene per part: the builder removes the others (deleted here)
        "present_meshes": {
            part: sorted(o["ap_mesh_name"] for o in game_meshes() if o["ap_part"] == part)
            for part in sorted(parts)
        },
        "sliders": {k: getattr(scene, f"ap_{k}") for k in SLIDERS},
        "edits": edits,
        "jiggle": jiggle,
        "physics": physics,
    }
    if capabilities["skirt"] and abs(scene.ap_skirt_length - 1.0) > 1e-6:
        manifest["skirt_length"] = scene.ap_skirt_length
    for keyword in ("skirt", "tail"):
        if capabilities[keyword] and getattr(scene, f"ap_remove_{keyword}"):
            manifest[f"remove_{keyword}"] = True
    with open(os.path.join(out, "mod.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    old = final + ".old"
    if os.path.isdir(old):
        shutil.rmtree(old)
    if os.path.isdir(final):
        os.replace(final, old)
    os.replace(out, final)
    shutil.rmtree(old, ignore_errors=True)
    return final, manifest


# =========================================================================== presets
def preset_folder(scene):
    """Where presets live: the panel's folder, else <workspace>/presets next to the
    character library, else a presets folder beside this .blend."""
    if scene.ap_preset_dir:
        return bpy.path.abspath(scene.ap_preset_dir)
    here = bpy.path.abspath("//") or os.getcwd()
    parts = os.path.normpath(here).split(os.sep)
    if "workspace" in parts:
        return os.sep.join(parts[: parts.index("workspace") + 1] + ["presets"])
    return os.path.join(here, "presets")


def preset_data(scene):
    """Everything a preset carries: shape sliders, jiggle zones, physics per part."""
    return {
        "format": 1,
        "sliders": {k: getattr(scene, f"ap_{k}") for k in SLIDERS},
        "zones": {
            z: {"on": getattr(scene, f"ap_jz_{z}"), "amount": getattr(scene, f"ap_ja_{z}")}
            for z in ZONES
        },
        "physics": {
            p: {
                **{k: getattr(scene, f"ap_phys_{p}_{k}") for k in PHYSICS},
                "axis": getattr(scene, f"ap_phys_{p}_axis"),
            }
            for p in PHYSICS_PARTS
        },
    }


def apply_preset_data(scene, data):
    """Set every value of a preset on this character and rebuild shape and zones."""
    for key, value in data.get("sliders", {}).items():
        if key in SLIDERS:
            setattr(scene, f"ap_{key}", value)
    for part, values in data.get("physics", {}).items():
        if part not in PHYSICS_PARTS:
            continue
        for key, value in values.items():
            if key == "axis" and value in LIMIT_AXES:
                setattr(scene, f"ap_phys_{part}_axis", value)
            elif key in PHYSICS:
                setattr(scene, f"ap_phys_{part}_{key}", value)
    zones = data.get("zones", {})
    for zone in ZONES:  # switch zones first, so amount changes rebuild only active ones
        want = bool(zones.get(zone, {}).get("on", False))
        if not want and getattr(scene, f"ap_jz_{zone}"):
            remove_zone(zone)
            setattr(scene, f"ap_jz_{zone}", False)
    for zone in ZONES:
        cfg = zones.get(zone, {})
        if "amount" in cfg:
            setattr(scene, f"ap_ja_{zone}", cfg["amount"])
        if cfg.get("on"):
            setattr(scene, f"ap_jz_{zone}", True)
            apply_zone(zone)
    recompute()


def save_preset(scene, name):
    folder = preset_folder(scene)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{bpy.path.clean_name(name)}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(preset_data(scene), fh, indent=2)
    return path


def load_preset(scene, path):
    with open(path, encoding="utf-8") as fh:
        apply_preset_data(scene, json.load(fh))


_preset_items: list = []


def _preset_enum(self, context):
    _preset_items.clear()
    folder = preset_folder(context.scene) if context and context.scene else ""
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        name = os.path.splitext(os.path.basename(path))[0]
        _preset_items.append((path, name, path))
    if not _preset_items:
        _preset_items.append(("", "(no presets yet)", "Save one first"))
    return _preset_items


# =========================================================================== operators
class AP_OT_preset_save(bpy.types.Operator):
    bl_idname = "ap.preset_save"
    bl_label = "Save preset"
    bl_description = "Save the body sliders, skirt length, jiggle zones and physics as a preset"

    def execute(self, context):
        name = context.scene.ap_preset_name.strip()
        if not name:
            self.report({"ERROR"}, "Type a preset name first")
            return {"CANCELLED"}
        path = save_preset(context.scene, name)
        self.report({"INFO"}, f"Saved preset {path}")
        return {"FINISHED"}


class AP_OT_preset_apply(bpy.types.Operator):
    bl_idname = "ap.preset_apply"
    bl_label = "Apply preset"
    bl_description = "Set this character to the chosen preset (shape, skirt, jiggle, physics)"

    def execute(self, context):
        scene = context.scene
        path = scene.ap_preset
        if not path or not os.path.exists(path):
            self.report({"ERROR"}, "Choose a preset first")
            return {"CANCELLED"}
        if not scene.ap_ready:
            bpy.ops.ap.setup_shaping()
        migrate_zones()
        load_preset(scene, path)
        self.report({"INFO"}, f"Applied preset {os.path.basename(path)}")
        return {"FINISHED"}


class AP_OT_setup(bpy.types.Operator):
    bl_idname = "ap.setup_shaping"
    bl_label = "Start shaping"
    bl_description = "Prepare the character for the body sliders"

    def execute(self, context):
        global _capabilities
        if skeleton() is None or not shaped_meshes():
            self.report({"ERROR"}, "Open an exported character first")
            return {"CANCELLED"}
        for obj in list(bpy.data.objects):  # remove bubbles from version 0.1
            if "ap_region" in obj:
                bpy.data.objects.remove(obj, do_unlink=True)
        for obj in shaped_meshes():
            ensure_keys(obj)
        _cache.clear()
        _capabilities = None
        remember_meshes(context.scene)
        migrate_zones()
        context.scene.ap_ready = True
        recompute()
        if not model_capabilities()["native_chest"] and context.scene.ap_phys_part == "chest":
            context.scene.ap_phys_part = "butt"
        return {"FINISHED"}


class AP_OT_reset(bpy.types.Operator):
    bl_idname = "ap.reset_sliders"
    bl_label = "Reset shape"
    bl_description = "Set every shape slider back to the original body"

    def execute(self, context):
        for key, spec in SLIDERS.items():
            setattr(context.scene, f"ap_{key}", spec[1])
        recompute()
        return {"FINISHED"}


class AP_OT_jiggle_toggle(bpy.types.Operator):
    bl_idname = "ap.jiggle_toggle"
    bl_label = "Toggle jiggle zone"
    bl_description = "Add or remove a jiggle bone (with automatic weights) for this zone"
    zone: bpy.props.StringProperty()

    def execute(self, context):
        scene = context.scene
        remember_meshes(scene)
        migrate_zones()
        prop = f"ap_jz_{self.zone}"
        if getattr(scene, prop):
            remove_zone(self.zone)
            setattr(scene, prop, False)
            self.report({"INFO"}, f"Removed {ZONES[self.zone][0]} jiggle")
        else:
            setattr(scene, prop, True)
            count = apply_zone(self.zone)
            self.report({"INFO"}, f"{ZONES[self.zone][0]} jiggle: {count} vertices weighted")
        return {"FINISHED"}


class AP_OT_physics_default(bpy.types.Operator):
    bl_idname = "ap.physics_default"
    bl_label = "Default"
    bl_description = "Default settings for this part (for the chest: the game's own)"

    def execute(self, context):
        part = context.scene.ap_phys_part
        for key, value in PART_DEFAULTS[part].items():
            setattr(context.scene, f"ap_phys_{part}_{key}", value)
        setattr(context.scene, f"ap_phys_{part}_axis", PART_AXIS[part])
        return {"FINISHED"}


class AP_OT_physics_strong(bpy.types.Operator):
    bl_idname = "ap.physics_strong"
    bl_label = "Strong test"
    bl_description = "Very visible jiggle for this part, to check in the game that it moves"

    def execute(self, context):
        part = context.scene.ap_phys_part
        for key, value in STRONG_TEST.items():
            setattr(context.scene, f"ap_phys_{part}_{key}", value)
        return {"FINISHED"}


class AP_OT_load_motions(bpy.types.Operator):
    bl_idname = "ap.load_motions"
    bl_label = "Load game motions"
    bl_description = "Load motion files exported with `apmod motions` (folder of .npz files)"

    def execute(self, context):
        folder = bpy.path.abspath(context.scene.ap_motion_dir)
        count = load_motions(folder)
        self.report({"INFO"}, f"Loaded {count} motions from {folder}")
        return {"FINISHED"}


class AP_OT_preview(bpy.types.Operator):
    bl_idname = "ap.preview_motion"
    bl_label = "Preview"
    bl_description = "Simulate the jiggle on the chosen motion and play it"

    def execute(self, context):
        scene = context.scene
        autoload_motions()
        migrate_zones()
        key = scene.ap_motion
        if key not in TEST_MOTIONS and key not in _motions:
            self.report({"ERROR"}, "Load game motions first")
            return {"CANCELLED"}
        arm = skeleton()
        try:
            frames = bake_preview(arm, scene, key)
        except (ValueError, np.linalg.LinAlgError) as exc:
            stop_preview(arm)
            self.report({"ERROR"}, f"Motion cannot be previewed safely: {exc}")
            return {"CANCELLED"}
        if not bpy.app.background and context.screen and not context.screen.is_animation_playing:
            bpy.ops.screen.animation_play()
        self.report({"INFO"}, f"Previewing {frames} frames")
        return {"FINISHED"}


class AP_OT_stop(bpy.types.Operator):
    bl_idname = "ap.stop_preview"
    bl_label = "Stop"
    bl_description = "Stop the preview and return to the rest pose"

    def execute(self, context):
        if not bpy.app.background and context.screen and context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        stop_preview(skeleton())
        context.scene.frame_set(1)
        return {"FINISHED"}


class AP_OT_export(bpy.types.Operator):
    bl_idname = "ap.export_mod"
    bl_label = "Export mod"
    bl_description = "Write shape changes, removed parts and jiggle zones as a mod folder"

    def execute(self, context):
        scene = context.scene
        root = bpy.path.abspath(scene.ap_mod_dir)
        name = bpy.path.clean_name(scene.ap_mod_name) or "my_mod"
        out, manifest = export_mod(name, root)
        counts = {a: sum(e["action"] == a for e in manifest["edits"]) for a in ("shape", "remove")}
        self.report(
            {"INFO"},
            f"Exported {counts['shape']} reshaped, {counts['remove']} removed meshes and "
            f"{len(manifest['jiggle'])} jiggle bones to {out}",
        )
        return {"FINISHED"}


class AP_PT_panel(bpy.types.Panel):
    bl_label = "AP Mod Tools"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AP Mod"

    def draw(self, context):
        scene = context.scene
        layout = self.layout
        if not game_meshes():
            layout.label(text="Open an exported character .blend")
            return
        if not scene.ap_ready:
            layout.operator("ap.setup_shaping", icon="PLAY")
            return
        capabilities = model_capabilities()
        box = layout.box()
        box.label(text="Presets", icon="PRESET")
        row = box.row(align=True)
        row.prop(scene, "ap_preset", text="")
        row.operator("ap.preset_apply", text="Apply", icon="CHECKMARK")
        row = box.row(align=True)
        row.prop(scene, "ap_preset_name", text="")
        row.operator("ap.preset_save", text="Save", icon="FILE_TICK")
        for group in GROUPS:
            box = layout.box()
            box.label(text=group, icon="MOD_SMOOTH")
            if group == "Chest" and not capabilities["chest_shape"]:
                box.label(text="Chest shaping is unavailable for this outfit", icon="INFO")
                continue
            for key, spec in SLIDERS.items():
                if spec[4] == group and (group != "Clothes" or capabilities["skirt"]):
                    box.prop(scene, f"ap_{key}", text=spec[0], slider=True)
            if group == "Clothes":
                if capabilities["skirt"]:
                    box.prop(scene, "ap_hide_skirt", text="Hide skirt (Blender only)")
                    box.prop(scene, "ap_remove_skirt", text="Remove skirt in game")
                else:
                    box.label(text="This outfit has no skirt controls", icon="INFO")
                if capabilities["tail"]:
                    box.prop(scene, "ap_remove_tail", text="Remove tail in game")
                if not capabilities["clothes"]:
                    box.label(text="No removable skirt or tail was found", icon="INFO")
        layout.operator("ap.reset_sliders", icon="LOOP_BACK")

        box = layout.box()
        box.label(text="Jiggle zones", icon="FORCE_HARMONIC")
        if capabilities["native_chest"]:
            box.label(text="Chest physics: built into the game", icon="CHECKMARK")
        else:
            box.label(text="This outfit has no native chest physics", icon="INFO")
        for zone, (label, _, _) in ZONES.items():
            on = getattr(scene, f"ap_jz_{zone}")
            row = box.row(align=True)
            op = row.operator(
                "ap.jiggle_toggle",
                text=label,
                icon="CHECKBOX_HLT" if on else "CHECKBOX_DEHLT",
                depress=on,
            )
            op.zone = zone
            sub = row.row(align=True)
            sub.enabled = on
            sub.prop(scene, f"ap_ja_{zone}", text="Amount", slider=True)
        sub = box.box()
        sub.label(text="Physics (each part has its own)")
        sub.row().prop(scene, "ap_phys_part", expand=True)
        part = scene.ap_phys_part
        supported_physics = part != "chest" or capabilities["native_chest"]
        controls = sub.column()
        controls.enabled = supported_physics
        for key, spec in PHYSICS.items():
            if part == "chest" and key in ("limit", "reach"):
                continue
            if key == "bounce" and part != "thighs":
                continue
            if key == "limit":
                controls.prop(scene, f"ap_phys_{part}_axis", text="Limit")
                controls.prop(scene, f"ap_phys_{part}_limit", text="Allowed", slider=True)
                continue
            controls.prop(scene, f"ap_phys_{part}_{key}", text=spec[0], slider=True)
        if part == "chest" and not supported_physics:
            sub.label(text="Chest physics is unavailable on this rig", icon="INFO")
        elif part == "chest":
            sub.label(text="Chest settings also move the ears", icon="INFO")
        elif not getattr(scene, f"ap_jz_{part}"):
            sub.label(text=f"{part.capitalize()} jiggle is off", icon="INFO")
        if supported_physics:
            feel = spring_feel(
                getattr(scene, f"ap_phys_{part}_spring"),
                getattr(scene, f"ap_phys_{part}_damping"),
            )
            sub.label(text=feel, icon="FORCE_HARMONIC")
        row = sub.row(align=True)
        row.enabled = supported_physics
        row.operator("ap.physics_default", icon="LOOP_BACK")
        row.operator("ap.physics_strong", icon="FORCE_HARMONIC")

        box = layout.box()
        box.label(text="Motion preview", icon="PLAY")
        row = box.row(align=True)
        row.prop(scene, "ap_motion_dir", text="")
        row.operator("ap.load_motions", text="Load", icon="IMPORT")
        if not _motions:
            box.label(text="No game motions loaded: run `apmod motions <id>`", icon="INFO")
        box.prop(scene, "ap_motion", text="")
        box.prop(scene, "ap_preview_speed", slider=True)
        row = box.row(align=True)
        row.operator("ap.preview_motion", icon="PLAY")
        row.operator("ap.stop_preview", icon="PAUSE")

        box = layout.box()
        box.label(text="Parts (untick to remove)", icon="OUTLINER_OB_MESH")
        for obj in sorted(game_meshes(), key=lambda o: o.name):
            box.prop(obj, "ap_keep", text=obj["ap_mesh_name"])
        box = layout.box()
        box.label(text="Export", icon="EXPORT")
        box.prop(scene, "ap_mod_name", text="Name")
        box.prop(scene, "ap_mod_dir", text="Folder")
        box.operator("ap.export_mod", icon="CHECKMARK")


CLASSES = (
    AP_OT_preset_save,
    AP_OT_preset_apply,
    AP_OT_setup,
    AP_OT_reset,
    AP_OT_jiggle_toggle,
    AP_OT_physics_default,
    AP_OT_physics_strong,
    AP_OT_load_motions,
    AP_OT_preview,
    AP_OT_stop,
    AP_OT_export,
    AP_PT_panel,
)


def register():
    S = bpy.types.Scene
    for key, (label, default, lo, hi, _, desc) in SLIDERS.items():
        setattr(
            S,
            f"ap_{key}",
            bpy.props.FloatProperty(
                name=label, description=desc, default=default, min=lo, max=hi, update=_slider_update
            ),
        )
    for zone, (label, _, _) in ZONES.items():
        setattr(S, f"ap_jz_{zone}", bpy.props.BoolProperty(default=False))
        setattr(
            S,
            f"ap_ja_{zone}",
            bpy.props.FloatProperty(
                name=f"{label} amount",
                description="How much of the flesh follows the jiggle bone",
                default=0.7,
                min=0.1,
                max=1.0,
                update=_amount_update,
            ),
        )
    for part in PHYSICS_PARTS:
        for key, (label, lo, hi, _, desc) in PHYSICS.items():
            setattr(
                S,
                f"ap_phys_{part}_{key}",
                bpy.props.FloatProperty(
                    name=label,
                    description=desc,
                    default=PART_DEFAULTS[part][key],
                    min=lo,
                    max=hi,
                    update=_reach_update if key in ("reach", "bounce") else None,
                ),
            )
    axes = [(key, label, desc) for key, (_, label, desc) in LIMIT_AXES.items()]
    for part in PHYSICS_PARTS:
        setattr(
            S,
            f"ap_phys_{part}_axis",
            bpy.props.EnumProperty(name="Limit", items=axes, default=PART_AXIS[part]),
        )
    S.ap_preset = bpy.props.EnumProperty(name="Preset", items=_preset_enum)
    S.ap_preset_name = bpy.props.StringProperty(name="Preset name", default="my_preset")
    S.ap_preset_dir = bpy.props.StringProperty(
        name="Preset folder",
        description="Empty: <workspace>/presets next to the character library",
        default="",
        subtype="DIR_PATH",
    )
    S.ap_remove_skirt = bpy.props.BoolProperty(
        name="Remove skirt in game",
        description="Take the skirt off this outfit in the game (decorative skirts)",
        default=False,
        update=_hide_skirt_update,
    )
    S.ap_remove_tail = bpy.props.BoolProperty(
        name="Remove tail in game",
        description="Take the tail off in the game, also when it is part of the outfit mesh",
        default=False,
        update=_hide_skirt_update,
    )
    S.ap_hide_skirt = bpy.props.BoolProperty(
        name="Hide skirt",
        description="Hide the skirt in Blender to see the body move (not exported)",
        default=False,
        update=_hide_skirt_update,
    )
    S.ap_phys_part = bpy.props.EnumProperty(
        name="Part",
        items=[(p, p.capitalize(), f"Physics settings for the {p}") for p in PHYSICS_PARTS],
    )
    S.ap_preview_speed = bpy.props.FloatProperty(
        name="Speed",
        description="Preview playback speed. The physics is computed at game speed and shown "
        "in slow motion",
        default=1.0,
        min=0.1,
        max=1.0,
    )
    S.ap_ready = bpy.props.BoolProperty(default=False)
    S.ap_mod_name = bpy.props.StringProperty(default="my_mod")
    S.ap_mod_dir = bpy.props.StringProperty(default="//../mods", subtype="DIR_PATH")
    S.ap_motion_dir = bpy.props.StringProperty(default="//motions", subtype="DIR_PATH")
    S.ap_motion = bpy.props.EnumProperty(name="Motion", items=_motion_enum)
    bpy.types.Object.ap_keep = bpy.props.BoolProperty(default=True, update=_keep_update)
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.app.handlers.load_post.append(_on_file_loaded)
    bpy.app.timers.register(_autoload_soon, first_interval=0.5)  # file already open


def unregister():
    if _on_file_loaded in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_file_loaded)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    S = bpy.types.Scene
    for key in SLIDERS:
        delattr(S, f"ap_{key}")
    for zone in ZONES:
        delattr(S, f"ap_jz_{zone}")
        delattr(S, f"ap_ja_{zone}")
    for part in PHYSICS_PARTS:
        for key in PHYSICS:
            delattr(S, f"ap_phys_{part}_{key}")
        delattr(S, f"ap_phys_{part}_axis")
    delattr(S, "ap_hide_skirt")
    delattr(S, "ap_remove_skirt")
    delattr(S, "ap_remove_tail")
    for prop in ("ap_preset", "ap_preset_name", "ap_preset_dir"):
        delattr(S, prop)
    for prop in (
        "ap_phys_part",
        "ap_preview_speed",
        "ap_ready",
        "ap_mod_name",
        "ap_mod_dir",
        "ap_motion_dir",
        "ap_motion",
    ):
        delattr(S, prop)
    del bpy.types.Object.ap_keep
