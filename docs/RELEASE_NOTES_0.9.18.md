## AP Mod Launcher 0.9.18

This release fixes the English translation staying unavailable after a game update.

- **English is available again once a game update finishes.** If the launcher looked at the
  game while an update was still downloading, it could keep showing "Translation data in
  english does not match this game version" until the next game update, even with the game
  up to date. It now looks again as soon as the game's files change. Installs stuck this way
  recover by themselves after updating to 0.9.18.
- If the launcher really can't find the game's text, the note under English now says so:
  "The game's text file was not found. Let a game update finish or undo other English
  patches."

All changes from 0.9.17 remain included.
