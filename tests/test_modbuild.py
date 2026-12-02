from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from ap_modding.modbuild import (
    ModBuilder,
    VertexLayout,
    crc_signed,
    local_spring_template,
    rotate_between,
    set_spring_fields,
    transfer,
    vertical_axis,
)


def test_vertex_layout_streams_are_16_byte_aligned() -> None:
    channels = [{"stream": 0, "offset": 0, "format": 0, "dimension": 3}]  # position
    channels += [{"stream": 0, "offset": 0, "format": 0, "dimension": 0}] * 11
    channels += [
        {"stream": 1, "offset": 0, "format": 0, "dimension": 4},  # weights
        {"stream": 1, "offset": 16, "format": 10, "dimension": 4},  # indices
    ]
    layout = VertexLayout({"m_VertexCount": 3, "m_Channels": channels})
    assert layout.stride == {0: 12, 1: 32}
    assert layout.stream_offset == {0: 0, 1: 48}  # 3 * 12 = 36 -> aligned to 48
    buf = bytearray(layout.total)
    pos = layout.view(buf, 0)
    pos[:] = [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
    idx = layout.view(buf, 13)
    idx[:] = 7
    assert np.frombuffer(bytes(buf[:36]), dtype=np.float32).tolist() == list(range(1, 10))
    assert idx.dtype == np.uint32 and int(idx.sum()) == 7 * 12


def test_transfer_prefers_exact_matches_and_blends_between() -> None:
    src = np.array([[0.0, 0, 0], [1.0, 0, 0]])
    val = np.array([[0.0], [10.0]])
    out = transfer(src, val, np.array([[0.0, 0, 0], [1.0, 0, 0], [0.5, 0, 0]]), k=2)
    assert abs(out[0, 0]) < 1e-6 and abs(out[1, 0] - 10.0) < 1e-6
    assert abs(out[2, 0] - 5.0) < 1e-6


def test_rotate_between_maps_a_to_b() -> None:
    a = np.array([[0.0, 0, 1], [1.0, 0, 0]])
    b = np.array([[0.0, 1, 0], [1.0, 0, 0]])
    out = rotate_between(a.copy(), a, b)
    assert np.allclose(out, b, atol=1e-9)


def test_bone_name_hash_is_signed_crc32() -> None:
    assert crc_signed("Hips") == -556726767
    assert crc_signed("LeftInnerBreast") == 463112334


def _csd() -> dict:
    return {
        "springConstraint": {"springPower": 0.04, "limitDistance": 0.1, "normalLimitRatio": 1.0},
        "damping": {"value": 0.3, "useCurve": 0},
        "gravity": 0.0,
        "blendWeight": 0.2,
        "inertiaConstraint": {
            "localInertia": 0.1,
            "worldInertia": 1.0,
            "movementSpeedLimit": {"value": 1.0, "use": 1},
            "localMovementSpeedLimit": {"value": 1.0, "use": 1},
        },
    }


def test_spring_fields_follow_paths_and_clamp() -> None:
    csd = _csd()
    set_spring_fields(
        csd,
        {
            "blendWeight": 1.0,
            "damping": 0.05,
            "normalLimitRatio": 0.3,
            "springPower": 9.0,
            "localMovementSpeedLimit": 3.0,
        },
    )
    assert csd["blendWeight"] == 1.0
    assert csd["damping"] == {"value": 0.05, "useCurve": 0}
    assert csd["springConstraint"]["normalLimitRatio"] == pytest.approx(0.3)
    assert csd["springConstraint"]["springPower"] == 0.5  # clamped to the allowed range
    assert csd["inertiaConstraint"]["localMovementSpeedLimit"] == {"value": 3.0, "use": 1}
    with pytest.raises(ValueError):
        set_spring_fields(csd, {"wobble": 1.0})


def test_foreign_spring_template_uses_local_bundle_references() -> None:
    local = {
        "m_GameObject": {"m_FileID": 0, "m_PathID": 0},
        "m_Enabled": 1,
        "m_Script": {"m_FileID": 2, "m_PathID": 17},
        "magicClothType": 1,
        "clothType": 1,
        "clothSerializeData": {"clothType": 1},
    }
    spring = {
        "m_GameObject": {"m_FileID": 3, "m_PathID": 99},
        "m_Enabled": 0,
        "m_Script": {"m_FileID": 4, "m_PathID": 23},
        "magicClothType": 1,
        "clothType": 10,
        "clothSerializeData": {"clothType": 10, "springConstraint": {"useSpring": 1}},
    }
    result = local_spring_template(local, spring)
    assert result["m_Script"] == local["m_Script"]
    assert result["m_GameObject"] == local["m_GameObject"]
    assert result["m_Enabled"] == 1
    assert result["clothType"] == result["clothSerializeData"]["clothType"] == 10
    assert result["clothSerializeData"]["springConstraint"] == {"useSpring": 1}
    assert spring["m_Script"] == {"m_FileID": 4, "m_PathID": 23}  # not mutated


def test_vertical_axis_picks_the_local_axis_closest_to_up() -> None:
    hips = np.array([[0.0, 0, -1], [-1.0, 0, 0], [0.0, 1, 0]])  # local X points down
    assert vertical_axis(hips) == 0
    assert vertical_axis(np.eye(3)) == 1


def _builder(mod: dict) -> ModBuilder:
    builder = ModBuilder.__new__(ModBuilder)
    builder.mod = mod
    return builder


def test_format_2_physics_is_one_shared_block() -> None:
    flat = {"springPower": 0.04, "damping": 0.0, "blendWeight": 1.0}
    settings, shared = _builder({"physics": flat}).physics_settings()
    assert shared and settings["chest"] == flat and settings["thighs"] == flat


def test_format_3_physics_is_per_part() -> None:
    phys = {"butt": {"damping": 0.08}, "thighs": {"normalLimitRatio": 0.3}}
    settings, shared = _builder({"format": 3, "physics": phys}).physics_settings()
    assert not shared and settings == phys
    with pytest.raises(ValueError):
        _builder({"physics": {"tail": {"damping": 0.1}}}).physics_settings()


def test_every_named_part_must_be_a_supported_body_type() -> None:
    supported = "Assets/ResourcesAssets/Character/Part/ast_1_03_cloth_005_lod0.asset"
    other = "Assets/ResourcesAssets/Character/Part/ast_1_99_cloth_001_lod0.asset"
    _builder({"parts": [supported], "edits": [{"part": supported}]}).validate()
    for mod in (
        {"parts": [other], "edits": []},
        {"parts": [supported], "edits": [{"part": other, "mesh": "m", "action": "remove"}]},
        {"parts": [supported], "edits": [], "present_meshes": {other: []}},
    ):
        with pytest.raises(ValueError):
            _builder(mod).validate()


def test_carrier_split_keeps_original_skinning_when_nothing_jiggles() -> None:
    from ap_modding.modbuild import carrier_split

    names = ["Hips", "LeftUpLegAdjust", "LeftClothSkirtC03", "LeftUpLegTwist"]
    weights = np.array([[0.5, 0.3, 0.2, 0.0], [0.6, 0.0, 0.4, 0.0], [0.0, 0.0, 1.0, 0.0]])
    slots = np.array([[1, 0, 2, 0], [3, 0, 2, 0], [2, 0, 0, 0]])
    jiggle = [("AP_Butt_L", "LeftUpLegAdjust", 4), ("AP_Butt_L", "LeftUpLegTwist", 5)]
    z = np.array([[0.5], [1.0], [1.0]])
    w, s, touched = carrier_split(weights, slots, names, jiggle, z, ["AP_Butt_L"])
    assert touched == 2  # the third vertex is all skirt: no carrier, untouched
    row0 = {int(i): float(v) for i, v in zip(s[0], w[0], strict=True) if v > 0}
    assert row0 == pytest.approx({1: 0.25, 4: 0.25, 0: 0.3, 2: 0.2})  # adjust split in half
    row1 = {int(i): float(v) for i, v in zip(s[1], w[1], strict=True) if v > 0}
    assert row1 == pytest.approx({5: 0.6, 2: 0.4})  # twist fully handed to its jiggle other
    assert np.allclose(w.sum(axis=1), 1.0)


def test_carrier_split_scales_overlapping_zones_on_one_carrier() -> None:
    from ap_modding.modbuild import carrier_split

    names = ["LeftUpLegAdjust"]
    weights = np.array([[1.0, 0, 0, 0]])
    slots = np.zeros((1, 4), dtype=np.int64)
    jiggle = [("AP_Butt_L", "LeftUpLegAdjust", 1), ("AP_Thighs_L", "LeftUpLegAdjust", 2)]
    z = np.array([[0.8, 0.8]])
    w, s, _ = carrier_split(weights, slots, names, jiggle, z, ["AP_Butt_L", "AP_Thighs_L"])
    row = {int(i): float(v) for i, v in zip(s[0], w[0], strict=True) if v > 0}
    assert row == pytest.approx({1: 0.5, 2: 0.5})


def test_skirt_bones_scale_below_the_first_skirt_bone() -> None:
    def bone(name, parent):
        return {"boneName": name, "boneHash": crc_signed(name), "parentHash": crc_signed(parent)}

    bones = [
        bone("Hips", ""),
        bone("LeftClothSkirtA01", "Hips"),
        bone("LeftClothSkirtA02", "LeftClothSkirtA01"),
        bone("LeftClothSkirtA03", "LeftClothSkirtA02"),
    ]
    skirt, scaled = ModBuilder.skirt_bones(bones)
    assert skirt == {crc_signed(f"LeftClothSkirtA0{i}") for i in (1, 2, 3)}
    assert scaled == {crc_signed("LeftClothSkirtA02"), crc_signed("LeftClothSkirtA03")}


def test_skirt_length_keeps_original_bind_pose_so_the_mesh_visibly_moves() -> None:
    """Regenerating inverse binds after scaling makes new_world @ new_bind == identity."""

    def bone(name, parent, y):
        return {
            "boneName": name,
            "boneHash": crc_signed(name),
            "parentHash": crc_signed(parent),
            "localPosition": {"x": 0.0, "y": y, "z": 0.0},
            "localEulerAngles": {"x": 0.0, "y": 0.0, "z": 0.0},
            "localScale": {"x": 1.0, "y": 1.0, "z": 1.0},
        }

    bones = [
        bone("Hips", "", 0.0),
        bone("LeftClothSkirtA01", "Hips", 1.0),
        bone("LeftClothSkirtA02", "LeftClothSkirtA01", 1.0),
        bone("LeftClothSkirtA03", "LeftClothSkirtA02", 1.0),
    ]
    tip = crc_signed("LeftClothSkirtA03")
    before = ModBuilder.bone_world(bones)
    original_bind = np.linalg.inv(before[tip])
    vertex = before[tip] @ np.array([0.0, 0.0, 0.0, 1.0])
    _, scaled = ModBuilder.skirt_bones(bones)
    for entry in bones:
        if entry["boneHash"] in scaled:
            entry["localPosition"] = {
                axis: value * 0.5 for axis, value in entry["localPosition"].items()
            }
    after = ModBuilder.bone_world(bones)
    visible = after[tip] @ original_bind @ vertex
    cancelled = after[tip] @ np.linalg.inv(after[tip]) @ vertex
    assert visible[1] == pytest.approx(2.0)
    assert cancelled[1] == pytest.approx(3.0)  # the old implementation's no-op


def test_apply_skirt_length_moves_the_rest_chain_without_touching_mesh_binds() -> None:
    """The asset pass must only change part/physics rest data, never mesh bind poses."""

    def bone(name, parent, y):
        return {
            "boneName": name,
            "boneHash": crc_signed(name),
            "parentHash": crc_signed(parent),
            "localPosition": {"x": 0.0, "y": y, "z": 0.0},
            "localEulerAngles": {"x": 0.0, "y": 0.0, "z": 0.0},
            "localScale": {"x": 1.0, "y": 1.0, "z": 1.0},
        }

    bones = [
        bone("Hips", "", 0.0),
        bone("LeftClothSkirtA01", "Hips", 1.0),
        bone("LeftClothSkirtA02", "LeftClothSkirtA01", 1.0),
        bone("LeftClothSkirtA03", "LeftClothSkirtA02", 1.0),
    ]
    part_path = "Assets/ResourcesAssets/Character/Part/ast_1_03_cloth_005_lod0.asset"
    part = object()
    builder = ModBuilder.__new__(ModBuilder)
    builder.mod = {"parts": [part_path]}
    builder.report = SimpleNamespace(notes=[])

    def part_object(path):
        if path == part_path:
            return part
        raise KeyError(path)

    physics_calls = []
    builder.part_object = part_object
    builder.tree = lambda obj: {"meshDatas": [{"bones": bones}]}
    builder.scale_cloth_chains = lambda *args: physics_calls.append(args)

    # Deliberately do not provide builder.loader: the corrected pass never resolves or
    # rewrites a mesh. The former bind-pose implementation would fail this test here.
    builder.apply_skirt_length(0.5)

    by_name = {entry["boneName"]: entry for entry in bones}
    assert by_name["LeftClothSkirtA01"]["localPosition"]["y"] == 1.0
    assert by_name["LeftClothSkirtA02"]["localPosition"]["y"] == 0.5
    assert by_name["LeftClothSkirtA03"]["localPosition"]["y"] == 0.5
    assert len(physics_calls) == 1
    assert builder.report.notes == ["skirt length x0.50: 2 skirt bones moved"]


def _skirt_bone(name, parent, y):
    return {
        "boneName": name,
        "boneHash": crc_signed(name),
        "parentHash": crc_signed(parent),
        "localPosition": {"x": 0.0, "y": y, "z": 0.0},
        "localEulerAngles": {"x": 0.0, "y": 0.0, "z": 0.0},
        "localScale": {"x": 1.0, "y": 1.0, "z": 1.0},
    }


def test_apply_skirt_length_uses_the_editors_factors_for_bones_and_physics() -> None:
    """A chain is scaled from where the skirt begins: the editor's per-bone factors."""
    bones = [
        _skirt_bone("Hips", "", 0.0),
        _skirt_bone("LeftClothSkirtA01", "Hips", 1.0),
        _skirt_bone("LeftClothSkirtA02", "LeftClothSkirtA01", 1.0),
        _skirt_bone("LeftClothSkirtA03", "LeftClothSkirtA02", 1.0),
    ]
    part_path = "Assets/ResourcesAssets/Character/Part/ast_1_04_cloth_014_lod0.asset"
    builder = ModBuilder.__new__(ModBuilder)
    builder.mod = {
        "parts": [part_path],
        "skirt_factors": {"LeftClothSkirtA02": 0.82, "LeftClothSkirtA03": 0.4},
    }
    builder.report = SimpleNamespace(notes=[])
    builder.part_object = lambda path: object() if path == part_path else {}[path]
    builder.tree = lambda obj: {"meshDatas": [{"bones": bones}]}
    calls = []
    builder.scale_cloth_chains = lambda *args: calls.append(args)

    builder.apply_skirt_length(0.4)

    by_name = {entry["boneName"]: entry["localPosition"]["y"] for entry in bones}
    assert by_name == {
        "Hips": 0.0,
        "LeftClothSkirtA01": 1.0,
        "LeftClothSkirtA02": 0.82,
        "LeftClothSkirtA03": 0.4,
    }
    factor = calls[0][1]  # the cloth physics' rest data is scaled by the same factors
    assert factor == {crc_signed("LeftClothSkirtA02"): 0.82, crc_signed("LeftClothSkirtA03"): 0.4}


def test_validate_takes_short_skirts_and_rejects_lengths_and_factors_out_of_range() -> None:
    builder = ModBuilder.__new__(ModBuilder)
    part = "Assets/ResourcesAssets/Character/Part/ast_1_04_cloth_014_lod0.asset"
    builder.mod = {"parts": [part], "edits": [], "skirt_length": 0.1}
    builder.validate()
    builder.mod["skirt_length"] = 0.05
    with pytest.raises(ValueError, match="skirt_length"):
        builder.validate()
    builder.mod.update(skirt_length=0.5, skirt_factors={"LeftClothSkirtA02": 3.0})
    with pytest.raises(ValueError, match="skirt_factors"):
        builder.validate()


def test_remove_bone_triangles_collapses_only_the_listed_pieces() -> None:
    """A cloak's triangles go, the ears in the same mesh stay (remove_pieces)."""
    import zlib

    channels = [{"stream": 0, "offset": 0, "format": 0, "dimension": 3}]
    channels += [{"stream": 0, "offset": 0, "format": 0, "dimension": 0}] * 11
    channels += [
        {"stream": 1, "offset": 0, "format": 0, "dimension": 4},
        {"stream": 1, "offset": 16, "format": 10, "dimension": 4},
    ]
    vertex_data = {"m_VertexCount": 6, "m_Channels": channels}
    layout = VertexLayout(vertex_data)
    buf = bytearray(layout.total)
    weights, indices = layout.view(buf, 12), layout.view(buf, 13)
    weights[:] = 0.0
    weights[:, 0] = 1.0
    indices[:] = 0
    indices[3:, 0] = 1  # vertices 0-2 on the cloak bone, 3-5 on the ear bone
    vertex_data["m_DataSize"] = bytes(buf)
    bones = [
        _skirt_bone("Head", "", 0.0),
        _skirt_bone("MidClothCloakE03", "Head", 0.0),
        _skirt_bone("LeftHairEarA02", "Head", 0.0),
    ]
    paths = ["Head/MidClothCloakE03", "Head/LeftHairEarA02"]
    tree = {
        "m_VertexData": vertex_data,
        "m_BoneNameHashes": [zlib.crc32(p.encode()) for p in paths],
        "m_IndexFormat": 0,
        "m_IndexBuffer": np.array([0, 1, 2, 3, 4, 5], dtype=np.uint16).tobytes(),
        "m_SubMeshes": [{"topology": 0, "firstByte": 0, "indexCount": 6, "baseVertex": 0}],
    }
    builder = ModBuilder.__new__(ModBuilder)

    count = builder.remove_bone_triangles(tree, bones, {"MidClothCloakE03"}.__contains__)

    assert count == 1
    left = np.frombuffer(tree["m_IndexBuffer"], dtype=np.uint16).reshape(-1, 3)
    assert len(set(left[0].tolist())) == 1  # the cloak's triangle draws nothing
    assert left[1].tolist() == [3, 4, 5]  # the ears' triangle stays


def test_camera_fade_is_disabled_globally_without_disabling_collision() -> None:
    from ap_modding.modbuild import disable_camera_fade

    settings = {
        "m_Enabled": 1,
        "applyCollision": 1,
        "void_distance": 0.85,
        "hide_distance": 0.3,
        "void_start_angle": -48.0,
        "void_max_angle": -58.0,
        "void_npc_distance": 2.0,
        "void_npc_radius": 3.5,
        "void_npc_angle": -50.0,
        "voidNpcRadius": 4.0,
        "void_start_angle_mount": -58.0,
        "void_max_angle_mount": -70.0,
    }
    assert disable_camera_fade(settings)
    assert settings["m_Enabled"] == 1 and settings["applyCollision"] == 1
    assert settings["void_distance"] < 0 and settings["hide_distance"] < 0
    assert settings["void_npc_distance"] < 0
    assert settings["void_npc_radius"] == 0
    assert settings["voidNpcRadius"] == 4.0  # keep the scan range so existing fades are cleared
    assert settings["void_start_angle"] <= -180
    assert settings["void_start_angle_mount"] <= -180
    assert not disable_camera_fade({"m_Enabled": 1})
