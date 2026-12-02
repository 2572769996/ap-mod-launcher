import json
from pathlib import Path

from ap_modding.indexer import indexed_packs, reconcile_index


def _record(pack: str, offset: int, size: int, signature=None) -> dict:
    rec = {"src": "cache", "pack": f"{pack}.r", "offset": offset, "size": size}
    if signature is not None:
        rec["pack_size"], rec["pack_crc"] = signature
    return rec


def test_index_migrates_matching_legacy_layout_and_drops_changed_or_retired_packs(
    tmp_path: Path,
):
    index = tmp_path / "index.jsonl"
    old = [
        _record("legacy", 0, 10),
        _record("legacy", 10, 20),
        _record("changed", 0, 30, (30, 111)),
        _record("retired", 0, 40, (40, 444)),
    ]
    index.write_text("".join(json.dumps(rec) + "\n" for rec in old), encoding="utf-8")
    current = {
        "legacy": ((30, 123), frozenset({(0, 10), (10, 20)})),
        # Same layout but a new manifest CRC must still force a rescan.
        "changed": ((30, 222), frozenset({(0, 30)})),
    }

    assert reconcile_index(index, current) == {"legacy"}
    state = indexed_packs(index)
    assert set(state) == {"legacy"}
    assert state["legacy"]["signatures"] == {(30, 123)}
    assert not state["legacy"]["legacy"]


def test_current_signed_index_is_left_untouched(tmp_path: Path):
    index = tmp_path / "index.jsonl"
    line = json.dumps(_record("current", 0, 12, (12, 987))) + "\n"
    index.write_text(line, encoding="utf-8")
    current = {"current": ((12, 987), frozenset({(0, 12)}))}

    assert reconcile_index(index, current) == {"current"}
    assert index.read_text(encoding="utf-8") == line


def _write(index: Path, records: list[dict]) -> None:
    index.write_text("".join(json.dumps(rec) + "\n" for rec in records), encoding="utf-8")


def test_a_pack_is_read_again_once_its_file_changes(tmp_path: Path):
    # an update can replace a pack under the same name, and the game can download the new
    # one after the index was made (it was read from the old 10-byte file)
    index = tmp_path / "index.jsonl"
    _write(
        index,
        [
            {**_record("same", 0, 12, (12, 1)), "file_size": 12},
            {**_record("redone", 0, 12, (12, 2)), "file_size": 10},
        ],
    )
    current = {
        "same": ((12, 1), frozenset({(0, 12)})),
        "redone": ((12, 2), frozenset({(0, 12)})),
    }
    assert reconcile_index(index, current, {"same": 12, "redone": 12}) == {"same"}
    assert set(indexed_packs(index)) == {"same"}


def test_records_without_file_size_count_only_for_files_of_the_listed_size(tmp_path: Path):
    index = tmp_path / "index.jsonl"
    _write(index, [_record("fits", 0, 12, (12, 1)), _record("old_file", 0, 12, (12, 2))])
    current = {
        "fits": ((12, 1), frozenset({(0, 12)})),
        "old_file": ((12, 2), frozenset({(0, 12)})),
    }
    assert reconcile_index(index, current, {"fits": 12, "old_file": 9}) == {"fits"}
    state = indexed_packs(index)
    assert set(state) == {"fits"} and state["fits"]["file_sizes"] == {12}  # size added
