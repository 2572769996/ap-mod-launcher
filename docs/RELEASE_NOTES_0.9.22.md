## AP Mod Launcher 0.9.22

This release fixes an error after game updates, and the launcher now updates itself.

**Download `AP-Mod-Launcher-0.9.22.zip`.** The `-update.zip` and `-release.json` files are
for the launcher's built-in updater and do not work on their own.

### Fixed: "manifest layout does not match the file"

- After some game updates, pressing Start failed with "pack ...: manifest layout does not
  match the file". The game's update had listed new versions of some game files, but the
  game only downloads those files the next time it starts. The launcher used the old files
  and could not fit the edits into them.
- The launcher now notices game files that the game has not downloaded yet and tells you
  what to do:
  1. Switch off your edits and the English translation.
  2. Press **Start**, or start the game from the official launcher.
  3. Wait at the title screen until the download is done, then close the game.
  4. Switch your edits and the translation on again and press **Start**.
- Once the game has downloaded the files, the launcher reads them again by itself. Before
  this fix it could keep what it had read from the old files.
- To track this, the first start after updating to 0.9.22 rebuilds the launcher's list of
  game files once. This takes about a minute; your characters are not built again.

### The launcher updates itself

- When a new version is out, a banner at the top of the launcher says so. Press
  **Update**. The launcher downloads only the files that changed and checks every one.
  It then closes, puts the files in place and starts again, usually within a minute.
- If anything goes wrong, nothing is changed. Your workspace folder (edits, characters and
  settings) is never touched.
- **Settings > Launcher updates** shows your version. It also lets you switch off the
  check at start and has a **Check now** button. The check asks GitHub for the latest
  release and sends nothing about you.
- You need to install 0.9.22 by hand one last time, because 0.9.21 cannot update itself:
  1. Extract 0.9.22 to a temporary folder.
  2. Drag your launcher folder onto `Update existing install.bat`.

  From 0.9.22 on, updates come through the launcher.

All changes from 0.9.17 to 0.9.21 remain included.
