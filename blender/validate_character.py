"""Headless regression checks for one prepared character without saving it.

Run with Blender:
  blender --background CHARACTER.blend --python blender/validate_character.py -- ap_mod_tools.py

Every control the capability UI exposes must move vertices, chest controls may only move
outfit meshes, hair, ears and tails never move, ornaments move as one, the chest shrinks
towards its wall without caving in, a shorter skirt never rises at its top, the thighs
have no anchored spot and both change alike, every typed limit gives a finite shape, and
every bundled game motion must produce a coherent pose.
"""

import importlib.util
import os
import sys
import traceback

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1 :]
spec = importlib.util.spec_from_file_location("ap_mod_tools_validate", args[0])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.register()
scene = bpy.context.scene
arm = mod.skeleton()
failures = []


def reset():
    for key, slider in mod.SLIDERS.items():
        setattr(scene, f"ap_{key}", slider[1])
    mod.recompute()


def snapshot():
    out = {}
    for obj in mod.shaped_meshes():
        keys = obj.data.shape_keys.key_blocks
        out[obj.name] = np.array([point.co[:] for point in keys[mod.REGION_KEY].data])
    return out


def world(obj, co):
    """Shape key positions (the mesh's own space) in world space, like the add-on's frames."""
    m = np.array(obj.matrix_world)
    return co @ m[:3, :3].T + m[:3, 3]


def reference_limb_poses(motion, rest):
    """Known-good world-delta mapping used before the 0.9.10 local-axis regression."""
    names = [str(name) for name in motion["names"]]
    index = {name: i for i, name in enumerate(names)}
    out = {}
    for name in ("Hips", "Head", "LeftHand", "RightHand", "LeftFoot", "RightFoot"):
        i = index.get(name)
        if i is None or name not in rest:
            continue
        source_rest = mod.C @ motion["rest_world"][i] @ mod.C_INV
        source_anim = np.einsum("ij,fjk,kl->fil", mod.C, motion["world"][:, i], mod.C_INV)
        out[name] = source_anim @ np.linalg.inv(source_rest) @ rest[name]
    return mod.normalize_target_orientation(out, rest)


try:
    mod.stop_preview(arm)
    scene.frame_set(1)
    if not scene.ap_ready:
        bpy.ops.ap.setup_shaping()
    capabilities = mod.model_capabilities(refresh=True)
    print("AP capabilities " + repr(capabilities))
    for key, slider in mod.SLIDERS.items():
        group = slider[4]
        if not mod.slider_shown(key, capabilities):  # not offered for this outfit
            continue
        reset()
        if key in ("chest_shape", "chest_soft", "chest_round"):  # these show above size 1
            scene.ap_chest_size = 1.3
        if key == "butt_upper":
            scene.ap_butt_size = 1.3
        if key.startswith("belly_") and key not in ("belly_fold",):
            scene.ap_belly = 1.3
        if key == "belly_fold_height":
            scene.ap_belly_fold = 0.6
        mod.recompute()
        before = snapshot()
        value = slider[3] if abs(slider[3] - slider[1]) > 1e-6 else slider[2]
        setattr(scene, f"ap_{key}", value)
        mod.recompute()
        changed = {}
        for obj in mod.shaped_meshes():
            after = snapshot()[obj.name]
            moved = np.linalg.norm(after - before[obj.name], axis=1) > 1e-6
            changed[obj.name] = int(moved.sum())
        total = sum(changed.values())
        if total < 10:
            failures.append(f"{key}: only {total} vertices moved")
        after_all = snapshot()
        free_moved = sum(
            int(
                (
                    (np.linalg.norm(after_all[obj.name] - before[obj.name], axis=1) > 1e-6)
                    & (mod.free_share(obj) > 0.99)
                ).sum()
            )
            for obj in mod.shaped_meshes()
        )
        if free_moved:
            failures.append(f"{key}: moved {free_moved} hair, ear or tail vertices")
        if group == "Chest":
            escaped = sum(
                count
                for obj in mod.shaped_meshes()
                if "_cloth_" not in obj.get("ap_part", "")
                for count in (changed[obj.name],)
            )
            if escaped:
                failures.append(f"{key}: moved {escaped} head/hair/accessory vertices")
        print(f"AP slider {key}: {total} vertices")
    reset()
    if capabilities["chest_shape"]:  # Depth and Roundness also shape a smaller breast
        for key, value in (("chest_shape", 2.0), ("chest_round", 1.0)):
            reset()
            scene.ap_chest_size = 0.5
            mod.recompute()
            before = snapshot()
            setattr(scene, f"ap_{key}", value)
            mod.recompute()
            after = snapshot()
            moved = sum(
                int((np.linalg.norm(after[name] - points, axis=1) > 1e-4).sum())
                for name, points in before.items()
            )
            if moved < 10:
                failures.append(f"{key} at chest size 0.5: only {moved} vertices moved")
            print(f"AP {key} at chest size 0.5: {moved} vertices")
    reset()
    if capabilities["chest_shape"]:  # chest Size: 2.2 at most, unless Larger sizes is on
        scene.ap_chest_size = 3.0
        if abs(scene.ap_chest_size - mod.CHEST_MAX) > 1e-6:
            failures.append(f"chest_size: {scene.ap_chest_size} above 2.2 without Larger sizes")
        mod.recompute()
        before = snapshot()
        scene.ap_chest_large = True
        scene.ap_chest_size_large = 3.0
        mod.recompute()
        moved = sum(
            int((np.linalg.norm(snapshot()[name] - points, axis=1) > 1e-6).sum())
            for name, points in before.items()
        )
        if abs(scene.ap_chest_size - 3.0) > 1e-6 or moved < 10:
            failures.append(
                f"chest Larger sizes: size {scene.ap_chest_size}, {moved} vertices moved"
            )
        print(f"AP chest Larger sizes: {moved} vertices")
        scene.ap_chest_large = False
        reset()
        # below 1 the breast shrinks towards the chest wall: its points slide along the wall
        # towards the breast's middle and come closer to it. No point ends further above the
        # wall than it was, or below the wall, and nothing outside the outfit moves
        before = snapshot()
        walls = mod.chest_walls(mod.shaped_meshes(), mod.body_frames())
        for size in (0.5, mod.LIMITS["chest_size"][0]):
            scene.ap_chest_size = size
            mod.recompute()
            after = snapshot()
            moved = sum(
                int((np.linalg.norm(after[name] - points, axis=1) > 1e-6).sum())
                for name, points in before.items()
            )
            escaped = sum(
                int((np.linalg.norm(after[obj.name] - before[obj.name], axis=1) > 1e-6).sum())
                for obj in mod.shaped_meshes()
                if "_cloth_" not in obj.get("ap_part", "")
            )
            out, caved = 0, 0
            for side, w in walls.items():
                m = w["m"]
                for obj in mod.shaped_meshes():
                    held = mod.free_share(obj) > 0.5
                    pieces = mod.mesh_data(obj).get("pieces")
                    for sel, _anchor in pieces["ornaments"].values() if pieces else ():
                        held[sel] = True
                    p0 = world(obj, before[obj.name])
                    left = mod.smoothstep(-0.01, 0.01, p0[:, 0])  # as shrink_to_wall
                    share = left if side == "L" else 1 - left
                    h0, x0, y0 = m.coords(p0)
                    h1, x1, y1 = m.coords(world(obj, after[obj.name]))
                    over0 = h0 - mod._bilinear(w["wall"], w["cell"], w["span"], x0, y0)
                    over1 = h1 - mod._bilinear(w["wall"], w["cell"], w["span"], x1, y1)
                    # points that shrink towards this side's wall alone (the 1 cm band in
                    # the middle goes towards both walls, each along its own direction)
                    region = mod._bilinear(w["region"], w["cell"], w["span"], x0, y0) > 0.15
                    region &= share > 0.99
                    # 6 mm: the wall is sampled on an 8 mm grid, and a point sliding 1 cm along
                    # it reads a few mm of that; keep_layers lifts each layer of a stack up to
                    # 1 mm over the one under it (Chiyo's overlay: 5 mm). Caving in or bulging
                    # out is centimetres
                    out += int(((over1 - over0 > 0.006) & region & ~held).sum())
                    caved += int(((over1 < np.minimum(over0, 0.0) - 0.006) & region & ~held).sum())
            finite = all(np.isfinite(points).all() for points in after.values())
            if abs(scene.ap_chest_size - size) > 1e-6 or moved < 10 or escaped or out or caved:
                failures.append(
                    f"chest size {size}: size {scene.ap_chest_size}, {moved} vertices moved, "
                    f"{escaped} outside the outfit, {out} moved out, {caved} below the chest "
                    f"wall, finite {finite}"
                )
            if not finite:
                failures.append(f"chest size {size}: not finite")
            print(f"AP chest size {size}: {moved} vertices")
        reset()
    # ornaments move as one (chest growth and flattening, a big butt)
    for case in ({"chest_size": 0.0}, {"chest_size": 2.2}, {"butt_size": 2.5}):
        reset()
        for name, value in case.items():
            setattr(scene, f"ap_{name}", value)
        mod.recompute()
        after = snapshot()
        for obj in mod.shaped_meshes():
            pieces = mod.mesh_data(obj).get("pieces")
            base = mod.mesh_data(obj)["base"]
            for root, (sel, _anchor) in pieces["ornaments"].items() if pieces else ():
                d = world(obj, after[obj.name][sel]) - base[sel]
                if np.abs(d - d.mean(axis=0)).max() > 1e-5:
                    failures.append(f"{case}: ornament {root} on {obj.name} changed shape")
    reset()
    # a shorter skirt shortens from where the skirt begins: its top never rises. The top is
    # the whole skirt's (what hangs on its chains, their first bones included), over every
    # mesh and over the chains that share vertices (layers of one skirt): a layer that
    # starts lower (an underskirt) moves up under the top as the skirt below the top
    # shortens
    if capabilities["skirt_length"]:
        pivots = mod.skirt_pivots(arm)
        before = snapshot()
        scene.ap_skirt_length = mod.SLIDERS["skirt_length"][2]
        mod.recompute()
        after = snapshot()
        names_by_root = mod.skirt_chains(arm)
        roots = sorted(names_by_root)
        group = {root: root for root in roots}

        def find(root):
            while group[root] != root:
                root = group[root]
            return root

        shares = {}
        for obj in mod.shaped_meshes():
            names, idx, wts = mod.weight_backup(obj)
            for root in roots:
                on = np.array([n in names_by_root[root] for n in names] + [False])
                shares[obj.name, root] = (wts * on[np.minimum(idx, len(names))]).sum(axis=1)
            for a in roots:  # chains sharing vertices are layers of one skirt
                for b in roots:
                    if a < b and ((shares[obj.name, a] > 0.1) & (shares[obj.name, b] > 0.1)).any():
                        group[find(b)] = find(a)
        tops = {}
        for obj in mod.shaped_meshes():
            z0 = np.array(obj.matrix_world)[2, :3]
            for root in roots:
                sel = shares[obj.name, root] >= 0.5
                if sel.any():
                    top0, top1 = tops.get(find(root), (-np.inf, -np.inf))
                    tops[find(root)] = (
                        max(top0, float((before[obj.name][sel] @ z0).max())),
                        max(top1, float((after[obj.name][sel] @ z0).max())),
                    )
        # the bones only move: a vertex at the skirt's top hanging partly on a moving bone
        # rises a little with it (Metsa's waist hangs 38% on a bone reaching from the waist
        # into the skirt): < 2 cm at the shortest length
        risen = sum(top1 > top0 + 0.02 for top0, top1 in tops.values())
        if risen:
            failures.append(f"skirt length minimum: the top of {risen} skirts rose")
        print(f"AP skirt length minimum: {len(pivots)} chains")
        reset()
    # the thighs: no anchored spot, and both legs change alike. A spot that stays while the
    # skin around it moves was the "anchorage point" of 0.9.20 (Han's, the player's crotch
    # at Thighs 0.7). Growing, the inner thighs press against each other and may not pass:
    # what ends within 2.5 cm of the centre plane is where they meet. The game's meshes and
    # skin weights are not symmetric (seams, the crotch), so single mirrored vertices differ
    # by a few mm already in 0.9.20; the legs are compared as a whole.
    from mathutils.kdtree import KDTree

    def cover(obj):  # clothes, and small separate pieces such as straps and bands
        data = mod.mesh_data(obj)
        islands = mod._islands(data)
        small = np.zeros(len(islands), dtype=bool)
        for label in np.unique(islands):
            sel = islands == label
            small[sel] = np.ptp(data["base"][sel], axis=0).max() < 0.15
        return data["base"][(mod.body_fraction(obj) <= 0.95) | small]

    covers = np.concatenate(
        [cover(obj) for obj in mod.shaped_meshes() if "_cloth_" in obj.get("ap_part", "")]
    )
    cover_tree = KDTree(len(covers))
    for i, co in enumerate(covers):
        cover_tree.insert(co, i)
    cover_tree.balance()
    for value in (0.7, 1.6):
        reset()
        before = snapshot()
        scene.ap_thighs = value
        mod.recompute()
        after = snapshot()
        anchored, pairs = [], []
        for obj in mod.shaped_meshes():
            left, right, _total = mod.leg_sides(obj)
            base = mod.mesh_data(obj)["base"]
            skin = mod.body_fraction(obj) > 0.95
            if skin.any():  # bare skin: clothes and straps carry the skin under them along
                skin &= np.array([cover_tree.find(co)[2] > 0.02 for co in base])
            thigh = skin & ((left > 0.9) | (right > 0.9))
            if not thigh.any():
                continue
            rot = np.array(obj.matrix_world)[:3, :3]
            moved = (after[obj.name] - before[obj.name]) @ rot.T
            size = np.linalg.norm(moved, axis=1)
            edges = np.empty(len(obj.data.edges) * 2, dtype=np.int64)
            obj.data.edges.foreach_get("vertices", edges)
            edges = edges.reshape(-1, 2)
            around = np.zeros_like(moved)
            count = np.zeros(len(base))
            for a, b in ((0, 1), (1, 0)):
                np.add.at(around, edges[:, a], moved[edges[:, b]])
                np.add.at(count, edges[:, a], 1)
            near = np.linalg.norm(around / np.maximum(count, 1)[:, None], axis=1)
            check = thigh & (count > 0)
            if value > 1:  # growing, the inner thighs press against each other there
                check &= np.abs(base[:, 0] + moved[:, 0]) >= 0.025
            for v in np.nonzero(check & (near > 0.005) & (size < 0.5 * near))[0]:
                anchored.append(f"{obj.name} v{v} at {np.round(base[v], 3).tolist()}")
            # the legs compared on the same skin: mirrored pairs (an outfit can cover one
            # leg more than the other)
            lv = np.nonzero(thigh & (left > 0.9))[0]
            rv = np.nonzero(thigh & (right > 0.9))[0]
            if len(lv) and len(rv):
                tree = KDTree(len(rv))
                for i, v in enumerate(rv):
                    tree.insert(base[v] * [-1, 1, 1], i)
                tree.balance()
                for v in lv:
                    _co, i, dist = tree.find(base[v])
                    if dist < 0.001:
                        pairs.append((size[v], size[rv[i]]))
        if anchored:
            failures.append(f"thighs {value}: {len(anchored)} anchored, " + "; ".join(anchored[:3]))
        mean_l = float(np.mean([a for a, _b in pairs])) if pairs else 0.0
        mean_r = float(np.mean([b for _a, b in pairs])) if pairs else 0.0
        if abs(mean_l - mean_r) > 0.15 * max(mean_l, mean_r, 0.001):
            failures.append(
                f"thighs {value}: the legs change differently ({mean_l * 1000:.1f} and "
                f"{mean_r * 1000:.1f} mm on average over {len(pairs)} mirrored pairs)"
            )
        print(
            f"AP thighs {value}: {len(anchored)} anchored, legs {mean_l * 1000:.1f}/"
            f"{mean_r * 1000:.1f} mm over {len(pairs)} pairs"
        )
    reset()
    # every typed limit gives a finite shape
    for key, (lo, hi) in mod.LIMITS.items():
        if key == "chest_size" or (key.startswith("chest") and not capabilities["chest_shape"]):
            continue
        for value in (lo, hi):
            reset()
            setattr(scene, f"ap_{key}", value)
            mod.recompute()
            if not all(np.isfinite(points).all() for points in snapshot().values()):
                failures.append(f"{key} = {value}: not finite")
    print(f"AP typed limits: {len(mod.LIMITS)} sliders")
    reset()

    motion_dir = os.path.join(os.path.dirname(bpy.data.filepath), "motions")
    count = mod.load_motions(motion_dir) if os.path.isdir(motion_dir) else 0
    rest = mod.rest_matrices(arm)
    for key, motion in mod._motions.items():
        try:
            poses, _frames, _order = mod.motion_poses(arm, motion, 1)
            mod.validate_poses(poses, rest)
            expected = reference_limb_poses(motion, rest)
            for name, matrices in expected.items():
                error = float(np.max(np.abs(poses[name] - matrices)))
                if error > 1e-5:
                    failures.append(
                        f"motion {key}: {name} uses the wrong animation axis ({error:.3g})"
                    )
        except Exception as exc:
            failures.append(f"motion {key}: {exc}")
    print(f"AP motions: {count} coherent")
except Exception:
    failures.append(traceback.format_exc())
finally:
    mod.stop_preview(arm)
    reset()

for failure in failures:
    print("AP FAILED " + failure.replace("\n", " | "))
if failures:
    raise SystemExit(1)
print("AP validation passed")
