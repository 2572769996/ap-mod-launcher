# AP Mod Launcher

Edit the playable characters of **Azur Promilia (JP)** in a simplified Blender and play
in English. Your edits are patched into the game files when you press **Start**, and the
original files are restored when the game closes. Nothing is loaded into the running game,
unless you choose the Azur EN Patch as your English translation.

## Download

Download the [latest release](https://github.com/ph1-st/ap-mod-launcher/releases/latest)
for Windows 10/11. Extract it to a writable folder and run `AP Mod Launcher.exe`.
Python, a portable Blender, the editor, and both English translations are included.
Characters are built from your installed game; no game models are distributed.

From 0.9.22 on, the launcher updates itself. When a new release is out, a banner at the top
shows **Update**. Press it to download only the changed program files, check every file and
restart. The launcher's check asks GitHub for the latest release and sends nothing about
you. You can switch the check off under Settings > Launcher updates.

To update 0.9.21 or older, extract the new release to a temporary folder. Then drag the
existing launcher folder onto `Update existing install.bat`.

Either way, only changed program files are replaced. Everything under `workspace` is
preserved: prepared characters, edits, mods, presets, backgrounds and settings.

## What it does

- **Character editor**: natural body sliders, capability-aware skirt/tail controls,
  jiggle physics, safe previews of the game's animations, and reusable presets. Bodies
  01-03 use a geometry-based chest rig when the game model has no breast bones.
- **English translation**, two to choose from:
  - **Launcher translation**: community translations by acedus and phist_ for game text,
    menus, buttons, and start-up messages, patched into the game files. Packaged data is
    preferred, with automatic fallback to an older `workspace/english` installation.
  - **[Azur EN Patch by kowa-lski](https://gitlab.com/kowa-lski/azur-en-patch)**: a more
    complete translation that runs inside the game; the game files stay original. The
    launcher starts the game as administrator, as the official launcher does (Windows
    asks once per start). It then loads the patch's DLL into the game (DLL injection, as
    XXMI mods are loaded). It takes new releases only from kowa-lski's signed release
    channel, checked against kowa-lski's key. Anti-cheat software may detect a DLL loaded
    into the game; use it at your own risk.
- **Character Transparency**: one global switch keeps every character visible when the
  camera looks up, including characters not available in the editor.
- **Performance overlay** (off by default): FPS, CPU/GPU load, and temperature in a
  separate window. Anti-cheat software may detect overlays; use it at your own risk.

## How to use it

1. On first start, choose `AzurPromiliaJP.exe`. The launcher reads the game files and
   prepares editable characters. This initial setup takes about 15 minutes once.
2. Pick an alphabetically sorted character and outfit, press **Edit**, change the sliders,
   name the edit, and press **Save**.
3. Enable the edits and options you want, then press **Start**. Keep the launcher open so
   it can restore the original files when the game closes.

Launcher-only updates do not rescan the game or rebuild the character library. A scan is
required only after the installed game data changes.

## Game updates

Always update the game with the official launcher while it is not running through AP Mod
Launcher. On the next start, changed game data is indexed and affected characters are
rebuilt. Existing edits and presets stay in the workspace.

## Safety and scope

The launcher changes files only while the game is closed. It creates patched copies,
keeps the originals, and restores them after play. It does not change gameplay systems or
modify entitlements. Its only code in the game is the Azur EN Patch, and only when the
player chooses it as the English translation. The publisher has not approved these tools;
use them at your own discretion.

## Building from source

Requirements: Windows, [uv](https://docs.astral.sh/uv/), and Blender 5.3.

```powershell
uv sync --extra dev
uv run pytest
powershell -ExecutionPolicy Bypass -File launcher\build.ps1
uv run python tools\build_release.py
```

The public source checkout includes the English translation payload required by the
launcher. Development details are in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Licence and credits

The mod tools are [MIT](LICENSE). The launcher window (`launcher/`) is adapted from
[kowa-lski's Azur Promilia English patch launcher](https://gitlab.com/kowa-lski/azur-en-patch)
and is GNU AGPL v3 ([launcher/LICENSE](launcher/LICENSE)). Launcher translation by acedus
(acedy) and phist_ (ph1st). The Azur EN Patch is kowa-lski's work (GNU AGPL v3); releases
include it unmodified with its licence and source, and it is loaded with 3dmloader from
[XXMI](https://github.com/SpectrumQT/XXMI-Libs-Package) (GNU GPL v3). Blender is
distributed under the GPL. Azur Promilia and its content belong to their respective owners.
