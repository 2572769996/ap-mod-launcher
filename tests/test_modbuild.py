from __future__ import annotations

import numpy as np
import pytest

from ap_modding.modbuild import (
    ModBuilder,
    VertexLayout,
    crc_signed,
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
    supported = "Assets/ResourcesAssets/Character/Part/ast_1_04_cloth_014_lod0.asset"
    other = "Assets/ResourcesAssets/Character/Part/ast_1_02_cloth_001_lod0.asset"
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


def test_lock_fade_switches_off_only_the_fade():
    from ap_modding.modbuild import lock_fade

    material = {
        "m_Name": "mat_04_cloth_014_lod0",
        "m_ValidKeywords": ["_FADE_ON", "_MATCAP_ON"],
        "m_InvalidKeywords": ["_FADE_ON_MASK", "_TOGGLE"],
        "m_SavedProperties": {"m_Floats": [("_FadeAlpha", 1.0), ("_IsLockFadeEnable", 0.0)]},
    }
    lock_fade(material)
    assert material["m_ValidKeywords"] == ["_MATCAP_ON"]
    assert material["m_InvalidKeywords"] == ["_TOGGLE"]
    floats = dict(material["m_SavedProperties"]["m_Floats"])
    assert floats == {"_FadeAlpha": 1.0, "_IsLockFadeEnable": 1.0}
    bare = {"m_SavedProperties": {"m_Floats": []}, "m_ShaderKeywords": "_FADE_ON _X"}
    lock_fade(bare)
    assert bare["m_ShaderKeywords"] == "_X"
    assert dict(bare["m_SavedProperties"]["m_Floats"]) == {"_IsLockFadeEnable": 1.0}


def _prop(name, attributes=(), default=0.0):
    return {
        "m_Name": name,
        "m_Description": name,
        "m_Attributes": list(attributes),
        "m_Type": 2,
        "m_Flags": 0,
        "m_DefValue[0]": default,
        "m_DefValue[1]": 0.0,
        "m_DefValue[2]": 0.0,
        "m_DefValue[3]": 0.0,
        "m_DefTexture": {"m_DefaultName": "", "m_TexDim": 1},
    }


def test_fade_switch_is_declared_only_where_the_fade_is_and_the_switch_is_not():
    from ap_modding.modbuild import FADE_SWITCH, add_fade_switch, fade_switch_entry

    def shader(*names):
        return {"m_ParsedForm": {"m_PropInfo": {"m_Props": [_prop(n) for n in names]}}}

    hair = shader("_BaseMap", "_FADE", "_FadeAlpha")
    template = _prop(FADE_SWITCH, ["SubToggle(Fade)"], default=1.0)
    assert add_fade_switch(hair, template)
    added = hair["m_ParsedForm"]["m_PropInfo"]["m_Props"][-1]
    assert added["m_Name"] == FADE_SWITCH and added["m_Attributes"] == ["SubToggle(Fade)"]
    assert added["m_DefValue[0]"] == 0.0  # off unless a material sets it: others keep fading
    assert not add_fade_switch(hair, template)  # already there
    assert fade_switch_entry(shader("_BaseMap")) is None  # a shader without the fade
    derived = fade_switch_entry(shader("_FADE"))  # no template: built from _FADE
    assert derived["m_Name"] == FADE_SWITCH and derived["m_Type"] == 2


def test_shader_bytes_get_the_property_appended_in_place():
    import struct

    from ap_modding.modbuild import (
        FADE_SWITCH,
        _write_str,
        prop_bytes,
        shader_props_span,
        shader_with_prop,
    )

    props = [_prop("_BaseMap"), _prop("_FADE", ["Toggle(_FADE_ON)"]), _prop("_Cutoff")]
    head = _write_str("")  # m_Name
    tail = b"\x07\x00\x00\x00rest of the shader"
    raw = head + struct.pack("<i", len(props)) + b"".join(prop_bytes(p) for p in props) + tail
    count_at, end, names = shader_props_span(raw)
    assert (count_at, names) == (len(head), ["_BaseMap", "_FADE", "_Cutoff"])
    assert raw[end:] == tail
    switch = _prop(FADE_SWITCH, ["SubToggle(Fade)"])
    switch["m_Description"] = "锁定FadeOn控制"  # multi-byte text: padded by its byte length
    patched = shader_with_prop(raw, names, switch)
    expected = (
        head + struct.pack("<i", 4) + b"".join(prop_bytes(p) for p in [*props, switch]) + tail
    )
    assert patched == expected
    assert shader_props_span(patched)[2] == [*names, FADE_SWITCH]
    assert shader_with_prop(raw, ["_Other"], switch) is None  # unexpected layout: refuse
