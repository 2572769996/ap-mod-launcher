# Azur Promilia English Patch (curated)

The community English translation of the Japanese client of Azur Promilia, as the AP Mod
Launcher applies it. It is the curated English patch (the "ap-english-patcher"): every
line uses acedus's translation of the exact game text and takes phist_'s translation where
it matches and passes the checks. Names and terms follow the official English spelling
where one exists.

## Credits

- **acedus** (acedy): the asset replacer approach that makes the game natively English,
  his English translations and the menu and button texts.
- **phist_** (ph1st): his English translations, the start-up messages and the GTHud HUD
  translation tool (MIT license).

This patch is only a curated combination of their work. All credit for the translations
goes to them.

## Files

- `strings.translatable.jsonl`: the curated patch (game text: dialogue, quests, items,
  skills, ...), matched by the Japanese text.
- `strings.extra.jsonl`: phist_'s lines that the curated patch does not have (it only kept
  lines that were in acedus's file).
- `ui_text.json`: menu and button labels by key (acedus's UI pack).
- `startup_text.json`: phist_'s English for the start-up messages the game itself has no
  English for.
- `client-1.0.2.json`: the game version the patch was made for.

Lines that a game update adds stay Japanese until they are translated. `tools/update_english.py`
rebuilds these files from their sources.
