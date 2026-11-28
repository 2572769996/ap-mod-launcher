# AP Mod Launcher

Edit the playable characters of **Azur Promilia (JP)** in a simplified Blender and play
with the community English translation. Your edits are patched into the game files when you
press **Start**, and the original files are put back when the game closes. Nothing is loaded
into the running game.

**[Watch the demo (2 minutes)](https://github.com/ph1-st/ap-mod-launcher/releases/download/v0.9.7/AP-Mod-Launcher-demo.mp4)**:
first start, editing a character and the result in the game.

## Download

**[The latest release](https://github.com/ph1-st/ap-mod-launcher/releases/latest)**:
Windows 10/11. Extract the zip to a folder you can write to (not Program Files) and start
`AP Mod Launcher.exe`. Everything it needs is inside: Python, the editor (a portable
Blender) and the English translation. No game files are included: the characters are
built from your own installed game.

## What it does

- **Character editor**: body sliders, skirt length, skirt and tail removal, jiggle
  physics with the game's own animations as a preview, and presets to reuse a look.
  Right mouse drag rotates, left mouse drag pans, the wheel zooms.
- **English translation**: the community translation by acedus and phist_ of the game
  text, the menus and buttons and the start-up messages, applied as a file patch. Lines a
  game update adds stay Japanese until they are translated.
- **Character Transparency** switch: all characters stay visible when the camera looks up
  at them, including characters that are not available in the editor yet.
- **Performance overlay** (off by default): FPS, CPU and GPU load and temperature in a
  corner of the game window. Anti-cheat software (ACE) might detect it: see below.

## How to use it

1. **First start**: choose `AzurPromiliaJP.exe` in your game folder. The launcher reads the
   game files and builds every editable character for the editor. That takes about 15
   minutes, once; the launcher shows how far it is.
2. **Edit**: pick a character and outfit, press **Edit**, change the sliders, type a name
   and press **Save**. The edit appears in the launcher's list.
3. **Play**: switch on the edits you want, choose English and the switches, and press
   **Start**. Keep the launcher open (minimised is fine) while you play: when the game
   closes it puts the original files back.

Only the characters listed under "Edit a character" can be edited. Editing works on the
adult-sized body models the game builds its characters on: what decides is the size of a
character's body model, not the figure. Character Transparency applies to every character.

## Game updates

Always update the game with the official launcher, while the game is not running from
here. After an update this launcher catches up by itself the next time it opens: it reads
the new game files and rebuilds the characters that changed. Your edits are applied to the
new models.

## What it does and doesn't do

The launcher changes game files only while the game is closed: before Start it writes your
edits into copies of the files it changes (the originals are kept), and after the game
closes it puts the originals back. It doesn't inject or load anything into the game, doesn't
read or write its memory and doesn't touch its anti-cheat. The performance overlay is a
separate see-through window drawn on top of the game; it reads Windows' own counters. It is
**off by default**: cheat overlays are windows on top of the game too, so anti-cheat
software (ACE) might detect it. Turn it on at your own risk.
Use it at your own discretion: the publisher has not approved modding tools.

**FPS in the overlay** needs Windows' permission to read frame timings, the same one the
Xbox Game Bar asks for. The launcher's settings have a button for it (Windows asks for
admin approval once; sign out and back in afterwards). **CPU temperature** comes from the
temperature sensor Windows reports (ACPI); on some PCs that sensor is the motherboard's or
there is none.

## Building from source

Windows, [uv](https://docs.astral.sh/uv/), Blender 5.3:

```
uv sync --extra dev
uv run pytest                                           # the tests
powershell -ExecutionPolicy Bypass -File launcher\build.ps1   # AP Mod Launcher.exe
uv run python tools\build_release.py --version 0.9.9    # the release zip in dist\
```

`AP Mod Launcher.bat` builds and starts the launcher from a source checkout. How the tools
work and the command-line tools: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Licence and credits

The mod tools are [MIT](LICENSE). The launcher window (`launcher/`) is adapted from
[kowa-lski's Azur Promilia English patch launcher](https://gitlab.com/kowa-lski/azur-en-patch)
and is under the GNU AGPL v3 ([launcher/LICENSE](launcher/LICENSE)); only its design is
shared. English translation by acedus (acedy) and phist_ (ph1st). The editor is
[Blender](https://www.blender.org). The release's THIRD-PARTY.txt lists every licence.
Azur Promilia and its content belong to their respective owners.
