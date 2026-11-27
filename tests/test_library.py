from __future__ import annotations

from ap_modding.library import Entry


def test_entry_folder_and_file_names() -> None:
    named = Entry(id="108001", name="Terara", body="04", skins=["04_cloth_014"])
    assert named.folder == "Terara (108001)" and named.slug() == "terara"
    player = Entry(id="199001", name="Player (female)", body="06", skins=["06_cloth_004"])
    assert player.slug() == "player_female"
    unnamed = Entry(id="101003", name="101003", body="04", skins=["04_cloth_046"])
    assert unnamed.folder == "101003" and unnamed.slug() == "101003"
