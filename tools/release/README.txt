AP Mod Launcher - Azur Promilia (Japanese PC client)
====================================================

Edit the body shape, jiggle, skirt and outfit of the playable characters and play
in English. Your edits are patched into the game files when you press Start and the
original files are put back when the game closes. Nothing is loaded into the running
game, unless you choose the Azur EN Patch as your English translation (see ENGLISH).


FIRST START
1. Update the game with the official launcher.
2. Extract this zip to a folder you can write to (for example D:\AP-Mod-Launcher,
   not Program Files).
3. Run "AP Mod Launcher.exe". Windows may warn that the app is unknown:
   choose "More info" > "Run anyway".
4. Choose AzurPromiliaJP.exe in your AZUPRO_JP game folder.
5. The first start gets everything ready once: it reads the game files and builds every
   character for the editor (about 15 minutes; the backgrounds appear right away and the
   launcher shows how far it is).


UPDATING THE LAUNCHER
The launcher updates itself. When a new version is out, a banner at the top of the
launcher says so. Press Update. The launcher then:
- downloads only the program files that changed and checks every one;
- closes, puts the files in place and starts again, usually within a minute.
If anything goes wrong, nothing is changed. The workspace folder is never touched: it
holds your prepared characters, edits, mods, presets, backgrounds and settings. A
game-file scan or character rebuild only happens when the game itself changed.
Settings > Launcher updates shows your version. There you can switch off the check at
start, or press Check now. The check asks GitHub (github.com/ph1-st/ap-mod-launcher) for
the latest release and sends nothing about you.

To update by hand instead (for example from 0.9.21 or older, which cannot update
themselves):
1. Extract the new release to a temporary folder and close AP Mod Launcher.
2. Drag your existing AP Mod Launcher folder onto "Update existing install.bat" in the
   new folder.
3. Only changed program files are replaced; the workspace folder is preserved.


EDIT A CHARACTER
1. Choose a character and outfit under "Edit a character" and press Edit.
2. The editor opens:
     right mouse drag = rotate, left mouse drag = pan, mouse wheel = zoom
     sliders on the right: Body, Clothes, Jiggle, Test animation (Space plays it)
     Presets: save a look and apply it to other characters
3. Type a name at the top and press Save (or Ctrl+S). Close the editor when done.
   The pencil next to an edit in the launcher opens it again.


PLAY
1. Switch your edits on under "Your edits" (one edit per outfit).
2. English translation, Remove skirts, Remove tails and Character Transparency apply to
   the whole session (for the two English translations see ENGLISH below).
   Character Transparency off: all characters no longer turn see-through
   when the camera looks up at them, including characters that are not available in the
   editor yet. The first Start with it off takes a few minutes longer; later Starts are
   quick until you change your choices.
3. Press Start. Keep the launcher open (minimised is fine) while you play: when the game
   closes it puts the original files back.


ENGLISH
Switch "English translation" on and choose one of the two translations under it:
- Launcher translation: the community translation of acedus and phist_, patched into the
  game files like your edits. It covers the game text, the menus and buttons and the
  start-up messages; lines a game update adds stay Japanese until they are translated.
- Azur EN Patch by kowa-lski (https://gitlab.com/kowa-lski/azur-en-patch): a separate,
  more complete translation that runs inside the game. When you press Start, the
  launcher starts the game and loads the patch's DLL into it (DLL injection, the way XXMI
  mods are loaded); the game files stay original. The game runs as administrator (the
  official launcher starts it that way too), so with the patch Windows asks once per
  Start whether AP Mod Launcher may make changes: choose Yes. The launcher then starts
  the game as administrator and loads the patch. F9 switches between English and
  Japanese while you play. The patch checks that it fits the game version and leaves
  the game Japanese if it does not; kowa-lski publishes signed releases that follow game
  updates. The launcher brings the newest release with it and looks for a newer one when
  you choose the patch (Settings > Azur EN Patch > Check for update); every release is
  checked against kowa-lski's signature before it is used. The patch writes its log to
  azur-en-patch.log in the game folder.
  WARNING: the game's anti-cheat (ACE) could detect a DLL loaded into the game. The
  launcher asks before you use it the first time. Use it at your own risk.


GAME UPDATES - IMPORTANT
Always update or repair the game with the official launcher, and only while the game is
not running from here. The update checks every game file; patched files could fail that
check or be downloaded again. If the launcher was closed while you played, open it once
before updating: it puts the original files back first.
After an update the launcher catches up by itself the next time it opens (or when you
press Start): it reads the new game files and builds new and changed characters again,
usually in a minute or two. Your edits are applied to the new models. The launcher's
English translation is made for one game version; after an update it is skipped until a
new translation is available. The Azur EN Patch checks the game version itself.
If the launcher says the game has not finished updating, the game still has to download
some of its files. It does that the next time it starts:
1. Switch off your edits and the English translation.
2. Press Start, or start the game from the official launcher.
3. Wait at the title screen until the download is done, then close the game.
4. Switch your edits and the translation on again and press Start.


PERFORMANCE OVERLAY
The Performance overlay switch (under your edits) shows FPS, CPU and GPU load and
temperature in the top left corner of the game window while the game is in front. It is a
separate see-through window on top of the game and reads Windows' own counters.
WARNING: the overlay is off by default. Nothing is loaded into the game, but anti-cheat
software (ACE) might detect a window drawn on top of the game (cheat overlays work that
way too). Turn it on at your own risk.
- FPS needs Windows' permission to read frame timings (the same one the Xbox Game Bar
  asks for). Press "Allow FPS" in Settings: Windows asks for admin approval once; sign
  out of Windows and back in afterwards.
- CPU temperature comes from the sensor Windows reports. On some PCs that is the
  motherboard's sensor, or there is none (then it shows -).


GOOD TO KNOW
- The characters listed under "Edit a character" are the ones that can be edited. Editing
  works on the adult-sized body models the game builds its characters on: what decides is
  the size of a character's body model, not the figure. Character Transparency applies to
  every character.
- Your edits, presets and the characters built from your game live in the workspace folder.
  Keep that folder when you move to a new version of this launcher.
- Settings (gear icon): game folder, folders, launcher log, backgrounds,
  "Restore original game files".
- Use at your own risk: the publisher has not approved modding tools.
- New versions and the source code: https://github.com/ph1-st/ap-mod-launcher


CREDITS
Launcher translation: acedus (acedy) and phist_ (ph1st). Azur EN Patch: kowa-lski
(GNU AGPLv3, included unmodified with its source in the english-dll folder; loaded with
3dmloader from XXMI by SpectrumQT, GNU GPLv3). Launcher window design adapted from
kowa-lski's azur-en-patch launcher. Editor: Blender (blender.org).
See THIRD-PARTY.txt for licences.
