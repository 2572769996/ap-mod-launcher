import csv
import io
import struct
from pathlib import Path

import pytest

from ap_modding.english import (
    available,
    format_codes,
    load_translation,
    number_templates,
    replace_object,
    resolve,
    startup_english,
    text_asset_bytes,
    translate,
)


def _translation_data(folder: Path) -> None:
    folder.mkdir(parents=True)
    for name in (
        "strings.translatable.jsonl",
        "ui_text.json",
        "startup_text.json",
        "client-1.0.2.json",
    ):
        (folder / name).write_text("{}", encoding="utf-8")


def test_translation_resolver_prefers_packaged_data_and_falls_back_to_legacy(tmp_path: Path):
    program, legacy = tmp_path / "english", tmp_path / "workspace" / "english"
    _translation_data(legacy)
    status = resolve(program=program, legacy=legacy)
    assert status.enabled and status.path == legacy and status.source == "legacy"
    _translation_data(program)
    status = resolve(program=program, legacy=legacy)
    assert status.enabled and status.path == program and status.source == "program"


def test_incomplete_translation_data_is_reported(tmp_path: Path):
    program = tmp_path / "english"
    program.mkdir()
    (program / "strings.translatable.jsonl").write_text("", encoding="utf-8")
    assert not available(program)
    status = resolve(program=program, legacy=tmp_path / "legacy")
    assert not status.enabled and "incomplete" in status.reason


def test_a_line_with_new_numbers_reuses_the_translation_of_the_same_line():
    table = {
        "攻撃力が20上昇する（300秒間）。".encode(): b"ATK +20 for 300 s.",
        "防御力が5上昇".encode(): b"Increases DEF by 5",  # one English per template only:
        "防御力が6上昇".encode(): b"DEF +6",
        "会心率が3%、会心ダメージが6%".encode(): b"CRIT DMG 6%, CRIT Rate 3%",  # reordered
    }
    templates = number_templates(table)
    en, reused = translate("攻撃力が35上昇する（350秒間）。".encode(), table, templates)
    assert (en, reused) == (b"ATK +35 for 350 s.", True)
    assert translate("防御力が7上昇".encode(), table, templates) == (None, False)
    assert translate("会心率が4%、会心ダメージが8%".encode(), table, templates) == (None, False)
    assert translate("攻撃力が20上昇する（300秒間）。".encode(), table, templates)[1] is False


def test_spaces_the_game_puts_around_a_line_are_kept():
    table = {"金".encode(): b"Gold"}
    assert translate("金 ".encode(), table, {}) == (b"Gold ", False)
    assert translate(b"  ", table, {}) == (None, False)


def test_dialogue_translations_survive_split_lines_and_changed_whitespace(tmp_path: Path):
    jp = "first Japanese line\nsecond Japanese line"
    en = "First English line.\nSecond English line."
    (tmp_path / "strings.translatable.jsonl").write_text(
        '{"jp": "first Japanese line\\nsecond Japanese line", '
        '"en": "First English line.\\nSecond English line."}\n',
        encoding="utf-8",
    )
    table = load_translation(tmp_path)

    assert translate(jp.encode(), table, {}) == (en.encode(), False)
    assert translate(b"second Japanese line", table, {}) == (b"Second English line.", False)
    assert translate(b"first Japanese line\r\n  second Japanese line", table, {}) == (
        b"First English line. Second English line.",
        False,
    )
    assert translate(b"  first Japanese line\r\n  second Japanese line  ", table, {}) == (
        b"  First English line. Second English line.  ",
        False,
    )


def test_a_split_line_alias_is_not_used_when_its_translation_is_ambiguous(tmp_path: Path):
    (tmp_path / "strings.translatable.jsonl").write_text(
        '{"jp":"same\\none","en":"Same A.\\nOne."}\n'
        '{"jp":"same\\ntwo","en":"Same B.\\nTwo."}\n',
        encoding="utf-8",
    )
    table = load_translation(tmp_path)

    assert translate(b"same", table, {}) == (None, False)


def test_start_up_messages_change_only_the_japanese_column():
    text = (
        "﻿key,chs,cht,en,jp,kr\n"
        "alert_title,提醒,提醒,Alert,警告,경고\n"
        'retry,重试,重試,,再試行,"다시 시도"\n'
        "needs_space,空间,空間,,容量が{0}必要,{0}\n"
        "wrong_code,x,x,,{0}をダウンロード,x\n"
        "untranslated,x,x,,そのまま,x\n"
    )
    english = {"retry": 'Retry, "now"', "needs_space": "{0} of space needed", "wrong_code": "Get"}
    new, count = startup_english(text, english)
    assert count == 3
    old_rows = list(csv.reader(io.StringIO(text)))
    new_rows = list(csv.reader(io.StringIO(new)))
    jp = old_rows[0].index("jp")
    assert [r[jp] for r in new_rows[1:]] == [
        "Alert",  # the game's own English first
        'Retry, "now"',
        "{0} of space needed",
        "{0}をダウンロード",  # the English lost the {0} the game fills in: kept Japanese
        "そのまま",
    ]
    for old, row in zip(old_rows, new_rows, strict=True):
        assert old[:jp] + old[jp + 1 :] == row[:jp] + row[jp + 1 :]
    assert new.startswith("﻿") and '"다시 시도"' in new  # untouched fields stay verbatim


def _serialized(objects: dict[int, bytes]) -> tuple[bytes, dict[int, tuple[int, int]]]:
    """A minimal Unity serialized file (format 22) holding the given objects."""
    meta = bytearray(b"2022.3.62f3\0" + bytes(4))
    data_offset = 48 + len(meta) + 4 + 20 * len(objects) + 4
    data_offset += -data_offset % 16
    layout, body = {}, bytearray()
    for path_id, obj in objects.items():
        body += bytes(-len(body) % 8)
        layout[path_id] = (data_offset + len(body), len(obj))
        body += obj
    meta += struct.pack("<i", len(objects))
    for path_id, (start, size) in layout.items():
        meta += struct.pack("<qqIi", path_id, start - data_offset, size, 49)
    meta += bytes(data_offset - 48 - len(meta))
    size = data_offset + len(body)
    header = (
        bytes(8)
        + struct.pack(">II", 22, 0)
        + bytes(4)
        + struct.pack(">IQQQ", len(meta), size, data_offset, 0)
    )
    return header + bytes(meta) + bytes(body), layout


def test_one_object_of_a_serialized_file_is_replaced_and_nothing_else():
    text = text_asset_bytes(b"builtInLangString", "警告,確定,キャンセル".encode())
    data, layout = _serialized({1: b"A" * 24, 2: text, 3: b"C" * 16})
    start, size = layout[2]
    shorter = text_asset_bytes(b"builtInLangString", b"Alert")
    out = replace_object(data, 2, start, size, shorter)
    assert len(out) == len(data)
    assert out[start : start + len(shorter)] == shorter
    assert out[start + len(shorter) : start + size] == bytes(size - len(shorter))
    other = [layout[1], layout[3]]
    assert all(out[a : a + n] == data[a : a + n] for a, n in other)
    longer = text_asset_bytes(b"builtInLangString", b"x" * 200)
    out = replace_object(data, 2, start, size, longer)
    new_start = -(-len(data) // 8) * 8
    assert out[new_start:] == longer and out[: len(data)].count(text) == 1
    assert struct.unpack_from(">Q", out, 24)[0] == len(out)
    entry = struct.pack("<qqI", 2, new_start - struct.unpack_from(">Q", data, 32)[0], len(longer))
    assert entry in out[48:]
    with pytest.raises(ValueError):
        replace_object(data, 9, start, size, shorter)  # no such object


def test_format_codes_are_what_the_game_fills_in():
    assert format_codes("ダウンロード（{0}）%s<color=#EF903D>20%</color>") == ["%s", "{0}"]
